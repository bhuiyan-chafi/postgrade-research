"""
qot.py
Quality of Transmission (QoT) engine and topology translator for GNPy.

Translates candidate and selected physical paths from the database/NetworkX graph
into valid GNPy physical topologies, expands multi-kilometer line links into
standard fiber spans and in-line EDFAs, and performs physics-based optical path
simulations to assess GSNR, OSNR, dispersion, latency, transceiver mode feasibility,
and ITU-T flex-grid slot requirements.
"""

import json
import logging
import math
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("SimulatorQoT")

# Attempt GNPy imports
try:
    from gnpy.core.utils import dbm2watt
    from gnpy.tools.json_io import load_equipments_and_configs, network_from_json
    from gnpy.tools.worker_utils import (
        add_missing_elements_in_network,
        design_network,
        designed_network,
        transmission_simulation,
    )
    from gnpy.topology.request import (
        PathRequest,
        compute_constrained_path,
        propagate_and_optimize_mode,
    )
    GNPY_AVAILABLE = True
except ImportError as err:
    logger.warning("GNPy modules could not be imported: %s", err)
    GNPY_AVAILABLE = False


# Standard Optical Band Frequency Boundaries (Hz)
BAND_LIMITS = {
    "C": {"f_min": 191.3e12, "f_max": 195.1e12},  # C-band: ~1530 - 1565 nm (191.3 - 195.1 THz)
    "L": {"f_min": 184.4e12, "f_max": 191.3e12},
    "S": {"f_min": 196.1e12, "f_max": 205.3e12},
}

# Known geographical coordinates for location metadata
CITY_COORDINATES = {
    "london": {"latitude": 51.5074, "longitude": -0.1278, "city": "London"},
    "pop-london": {"latitude": 51.5074, "longitude": -0.1278, "city": "London"},
    "paris": {"latitude": 48.8566, "longitude": 2.3522, "city": "Paris"},
    "pop-paris": {"latitude": 48.8566, "longitude": 2.3522, "city": "Paris"},
}

# Human-readable mode descriptors matching vendorA_trx-type1
MODE_DESCRIPTIONS = {
    "mode 1": {"bit_rate_gbps": 100.0, "baud_rate_gbaud": 32.0, "format": "DP-QPSK", "min_osnr_db": 11.0, "m_slots": 3},
    "mode 2": {"bit_rate_gbps": 150.0, "baud_rate_gbaud": 32.0, "format": "DP-8QAM", "min_osnr_db": 15.0, "m_slots": 3},
    "mode 3": {"bit_rate_gbps": 200.0, "baud_rate_gbaud": 32.0, "format": "DP-16QAM", "min_osnr_db": 18.0, "m_slots": 3},
    "mode 4": {"bit_rate_gbps": 200.0, "baud_rate_gbaud": 66.0, "format": "DP-QPSK", "min_osnr_db": 15.0, "m_slots": 7},
    "mode 5": {"bit_rate_gbps": 400.0, "baud_rate_gbaud": 66.0, "format": "DP-16QAM", "min_osnr_db": 18.0, "m_slots": 7},
    "mode 6": {"bit_rate_gbps": 800.0, "baud_rate_gbaud": 96.0, "format": "DP-32QAM", "min_osnr_db": 22.0, "m_slots": 9},
    "mode 7": {"bit_rate_gbps": 300.0, "baud_rate_gbaud": 66.0, "format": "DP-8QAM", "min_osnr_db": 17.0, "m_slots": 7},
    "mode 8": {"bit_rate_gbps": 500.0, "baud_rate_gbaud": 66.0, "format": "DP-32QAM", "min_osnr_db": 21.0, "m_slots": 7},
    "mode 9": {"bit_rate_gbps": 600.0, "baud_rate_gbaud": 66.0, "format": "DP-64QAM", "min_osnr_db": 24.0, "m_slots": 7},
    "mode 10": {"bit_rate_gbps": 300.0, "baud_rate_gbaud": 96.0, "format": "DP-QPSK", "min_osnr_db": 15.0, "m_slots": 9},
    "mode 11": {"bit_rate_gbps": 400.0, "baud_rate_gbaud": 96.0, "format": "DP-8QAM", "min_osnr_db": 16.5, "m_slots": 9},
    "mode 12": {"bit_rate_gbps": 600.0, "baud_rate_gbaud": 96.0, "format": "DP-16QAM", "min_osnr_db": 20.0, "m_slots": 9},
}


def calculate_mode_spacing(
    mode: Dict[str, Any],
    min_commercial_spacing: float = 50e9,
    slot_granularity: float = 12.5e9,
) -> float:
    """Compute dynamic WDM channel spacing for a transceiver operational mode.

    Combines the minimum commercial channel width floor (50 GHz from SI),
    the ITU-T G.694.1 flex-grid width (M * 12.5 GHz), and the mode's min_spacing:
        spacing = max(min_commercial_spacing, M * slot_granularity, min_spacing)
    """
    baud_rate = float(mode.get("baud_rate", 32e9))
    roll_off = float(mode.get("roll_off", 0.15))
    min_spacing = float(mode.get("min_spacing", min_commercial_spacing))
    signal_bw = baud_rate * (1.0 + roll_off)
    m_slots = max(1, int(math.ceil(signal_bw / slot_granularity)))
    flex_grid_width = m_slots * slot_granularity
    return max(min_commercial_spacing, flex_grid_width, min_spacing)


def get_eqpt_config_path() -> Path:
    """Resolve the location of eqpt_config.json across container and local environments."""
    candidates = [
        Path("/app/gnpy/test/eqpt_config.json"),
        Path(__file__).parent.parent / "gnpy" / "test" / "eqpt_config.json",
        Path("/home/chafi/postgrade-research/Papers/qot/simulator/gnpy/test/eqpt_config.json"),
    ]
    for p in candidates:
        if p.exists():
            return p
    return candidates[0]


def resolve_edfa_variety(span_loss: float, user_variety: str = "auto") -> str:
    """Determine the optimal EDFA variety matching the target span loss.

    std_low_gain: gain_min = 8 dB, gain_flatmax = 16 dB (ideal for spans <= 75 km / loss <= 16 dB)
    std_medium_gain: gain_min = 15 dB, gain_flatmax = 26 dB (ideal for spans > 75 km / loss > 16 dB)
    """
    if user_variety and user_variety != "auto":
        return user_variety
    return "std_low_gain" if span_loss <= 16.0 else "std_medium_gain"


def map_device_to_gnpy_type(device_name: str, raw_device_type: str = "") -> Tuple[str, str]:
    """Map a simulator device name and raw type to GNPy physical class and type variety.

    Args:
        device_name: Device identifier (e.g. 'pop-london', 'london').
        raw_device_type: Database type (e.g. 'optical-transponder', 'optical-roadm').

    Returns:
        Tuple[str, str]: (gnpy_class, type_variety), e.g. ('Transceiver', 'vendorA_trx-type1')
    """
    dev_norm = (raw_device_type or "").lower()
    name_norm = (device_name or "").lower()

    if "transponder" in dev_norm or "transceiver" in dev_norm or name_norm.startswith("pop-") or name_norm.startswith("t"):
        return "Transceiver", "vendorA_trx-type1"
    elif "roadm" in dev_norm or name_norm.startswith("r") or "london" in name_norm or "paris" in name_norm:
        return "Roadm", "default"

    # Default fallback
    return "Roadm", "default"


def translate_path_to_gnpy_topology(
    selected_path: Dict[str, Any],
    span_target_length: float = 62.6,
    default_fiber_variety: str = "SSMF",
    default_edfa_variety: str = "auto",
) -> Dict[str, Any]:
    """Translate a selected physical path into a GNPy processable topology.

    Args:
        selected_path: Selected physical path dictionary containing 'node_path', 'hops', etc.
        span_target_length: Target length in km for span division (default 62.6 km).
        default_fiber_variety: Fiber profile name in eqpt_config (default 'SSMF').
        default_edfa_variety: In-line EDFA profile name in eqpt_config (default 'std_medium_gain').

    Returns:
        Dict[str, Any]: GNPy-compatible topology dictionary with 'elements' and 'connections'.
    """
    elements_dict: Dict[str, Dict[str, Any]] = {}
    connections: List[Dict[str, str]] = []

    hops = selected_path.get("hops", [])
    node_path = selected_path.get("node_path", [])

    logger.info("Translating path '%s' to GNPy topology...", " -> ".join(node_path))

    # 1. Register all nodes encountered in node_path
    for node_name in node_path:
        gnpy_type, type_variety = map_device_to_gnpy_type(node_name)
        coords = CITY_COORDINATES.get(node_name.lower(), {"latitude": 0.0, "longitude": 0.0, "city": node_name})

        elements_dict[node_name] = {
            "uid": node_name,
            "type": gnpy_type,
            "type_variety": type_variety,
            "metadata": {
                "location": {
                    "city": coords["city"],
                    "region": "Europe",
                    "latitude": coords["latitude"],
                    "longitude": coords["longitude"],
                }
            },
        }

    # 2. Iterate through constituent hops and expand physical spans
    for hop_idx, hop in enumerate(hops, start=1):
        u = hop["src_device"]
        v = hop["dst_device"]
        length = float(hop.get("length", 0.0))

        # Ensure u and v are registered
        if u not in elements_dict:
            gnpy_type, type_variety = map_device_to_gnpy_type(u)
            elements_dict[u] = {"uid": u, "type": gnpy_type, "type_variety": type_variety}
        if v not in elements_dict:
            gnpy_type, type_variety = map_device_to_gnpy_type(v)
            elements_dict[v] = {"uid": v, "type": gnpy_type, "type_variety": type_variety}

        # Case A: Client Links (length == 0.0 km) -> Direct patch connection
        if length <= 0.0:
            logger.info("  Hop [%d] %s -> %s: Zero-length client link. Connecting directly.", hop_idx, u, v)
            connections.append({"from_node": u, "to_node": v})
            continue

        # Case B: Line Links (length > 0.0 km) -> Expand into Fiber Spans + In-line EDFAs
        n_spans = max(1, int(round(length / span_target_length)))
        span_len = round(length / n_spans, 4)
        # Expected span loss with 0.2 dB/km + 0.5 dB con_in + 0.5 dB con_out
        span_loss = round(span_len * 0.2 + 0.5 + 0.5, 2)

        logger.info(
            "  Hop [%d] %s -> %s (%.2f km): Expanding into %d spans of %.2f km (Span Loss: %.2f dB) with %d in-line EDFAs.",
            hop_idx,
            u,
            v,
            length,
            n_spans,
            span_len,
            span_loss,
            n_spans - 1,
        )

        current_node = u

        for s_idx in range(1, n_spans + 1):
            fiber_uid = f"Fiber_{u}_{v}_span{s_idx}"
            elements_dict[fiber_uid] = {
                "uid": fiber_uid,
                "type": "Fiber",
                "type_variety": default_fiber_variety,
                "params": {
                    "type_variety": default_fiber_variety,
                    "length": span_len,
                    "loss_coef": 0.2,
                    "length_units": "km",
                    "att_in": 0.0,
                    "con_in": 0.5,
                    "con_out": 0.5,
                    "pmd_coef": 1.265e-15,
                },
            }
            # Connect previous node -> Fiber
            connections.append({"from_node": current_node, "to_node": fiber_uid})
            current_node = fiber_uid

            # Add in-line EDFA after fiber (except after the final span before destination ROADM,
            # where GNPy auto-inserts ROADM pre-amplifiers)
            if s_idx < n_spans:
                edfa_uid = f"Edfa_{u}_{v}_span{s_idx}"
                chosen_edfa_variety = resolve_edfa_variety(span_loss, default_edfa_variety)
                elements_dict[edfa_uid] = {
                    "uid": edfa_uid,
                    "type": "Edfa",
                    "type_variety": chosen_edfa_variety,
                    "operational": {
                        "gain_target": span_loss,
                        "tilt_target": 0.0,
                        "out_voa": 0.0,
                    },
                }
                # Connect Fiber -> EDFA
                connections.append({"from_node": current_node, "to_node": edfa_uid})
                current_node = edfa_uid

        # Connect last span element to destination ROADM v
        connections.append({"from_node": current_node, "to_node": v})

    gnpy_topology = {
        "network_name": f"Topology_{selected_path.get('path_id', 1)}_{'_'.join(node_path)}",
        "elements": list(elements_dict.values()),
        "connections": connections,
    }

    logger.info(
        "Topology translation complete: %d physical elements and %d connections generated.",
        len(gnpy_topology["elements"]),
        len(gnpy_topology["connections"]),
    )

    return gnpy_topology


def quality_of_transmission(
    selected_path: Dict[str, Any],
    bit_rate: float = 800e9,
    target_mode: Optional[str] = None,
    power_dbm: float = 0.0,
    band: str = "C",
    slot_granularity: float = 12.5e9,
    span_target_length: float = 62.6,
) -> Dict[str, Any]:
    """Evaluate the physical Quality of Transmission (QoT) of an optical path using GNPy.

    Performs dynamic inverse mode optimization (or forward simulation if target_mode is specified)
    to compute GSNR, OSNR, chromatic dispersion, PMD, latency, and required flex-grid slots M.

    Args:
        selected_path: Selected physical path dictionary.
        bit_rate: Requested transmission bit rate in bps (default: 800e9 = 800 Gbps).
        target_mode: Optional forced mode name (e.g. 'mode 3'). If None, dynamically optimizes.
        power_dbm: Launch optical power in dBm (default: 0.0 dBm = 1 mW).
        band: Optical transmission band ('C', 'L', 'S'). Defaults to 'C'.
        slot_granularity: Flex-grid base slot size in Hz (default: 12.5 GHz).
        span_target_length: Target span length for line links in km (default: 62.6 km).

    Returns:
        Dict[str, Any]: Structured QoT evaluation summary.
    """
    if not GNPY_AVAILABLE:
        logger.error("GNPy is not installed or available in this runtime.")
        return {
            "is_feasible": False,
            "error": "GNPy module is not available in the current environment.",
        }

    eqpt_path = get_eqpt_config_path()
    if not eqpt_path.exists():
        logger.error("eqpt_config.json not found at %s", eqpt_path)
        return {
            "is_feasible": False,
            "error": f"eqpt_config.json not found at {eqpt_path}",
        }

    # 1. Translate path into GNPy topology structure
    gnpy_topology = translate_path_to_gnpy_topology(
        selected_path, span_target_length=span_target_length
    )

    # 2. Identify source and destination transceiver nodes
    node_path = selected_path.get("node_path", [])
    if len(node_path) < 2:
        return {"is_feasible": False, "error": "Path has fewer than 2 nodes."}

    source = node_path[0]
    destination = node_path[-1]

    f_limits = BAND_LIMITS.get(band.upper(), BAND_LIMITS["C"])
    power_watts = dbm2watt(power_dbm)

    try:
        # Load equipment profiles
        equipment = load_equipments_and_configs(eqpt_path, [], [])
        sim_equipment = deepcopy(equipment)

        trx_type = "vendorA_trx-type1"

        # Filter candidate transceiver modes if target_mode or bit_rate is requested
        if trx_type in sim_equipment.get("Transceiver", {}):
            all_modes = sim_equipment["Transceiver"][trx_type].mode
            canonical_modes = [m for m in all_modes if m.get("format", "").lower().startswith("mode")] or all_modes
            if target_mode:
                norm_target = target_mode.lower().strip()
                filtered = [m for m in all_modes if m.get("format", "").lower() == norm_target]
                if not filtered:
                    filtered = [
                        m for m in all_modes
                        if norm_target in m.get("format", "").lower()
                        or norm_target.replace(" ", "") in m.get("format", "").lower().replace(" ", "")
                    ]
                if filtered:
                    sim_equipment["Transceiver"][trx_type].mode = [filtered[0]]
                else:
                    logger.warning("Target mode '%s' not recognized; evaluating across all modes.", target_mode)
                    sim_equipment["Transceiver"][trx_type].mode = canonical_modes
            elif bit_rate:
                cands = [m for m in canonical_modes if m.get("bit_rate", 0) <= bit_rate]
                if cands:
                    sim_equipment["Transceiver"][trx_type].mode = cands
                else:
                    sim_equipment["Transceiver"][trx_type].mode = canonical_modes
            else:
                sim_equipment["Transceiver"][trx_type].mode = canonical_modes

        # Sort candidate modes: highest bit_rate first, then most spectrally efficient (lowest baud_rate)
        active_modes = sorted(
            sim_equipment["Transceiver"][trx_type].mode,
            key=lambda m: (-float(m.get("bit_rate", 0)), float(m.get("baud_rate", 0)), float(m.get("OSNR", 0))),
        )
        sim_equipment["Transceiver"][trx_type].mode = active_modes
        effective_req_bitrate = active_modes[0]["bit_rate"] if target_mode and len(active_modes) == 1 else bit_rate

        # Build network and insert missing elements (EDFA boosters and preamplifiers)
        network = network_from_json(deepcopy(gnpy_topology), sim_equipment)
        add_missing_elements_in_network(network, sim_equipment)

        # Build reference request for optical network gain design using SI baseline spacing (50 GHz)
        si_default = sim_equipment["SI"]["default"]
        ref_spacing = float(getattr(si_default, "spacing", 50e9))
        ref_nb_channel = max(1, int(math.floor((f_limits["f_max"] - f_limits["f_min"]) / ref_spacing)))
        ref_params = {
            "request_id": f"ref_{source}_{destination}",
            "source": source,
            "destination": destination,
            "trx_type": trx_type,
            "trx_mode": "",
            "format": "",
            "nodes_list": [destination],
            "loose_list": ["STRICT"],
            "spacing": ref_spacing,
            "power": power_watts,
            "tx_power": power_watts,
            "nb_channel": ref_nb_channel,
            "f_min": f_limits["f_min"],
            "f_max": f_limits["f_max"],
        }
        ref_req = PathRequest(**ref_params)
        design_network(ref_req, network, sim_equipment, set_connector_losses=True, verbose=False)

        # Evaluate candidate modes with dynamic WDM comb spacing = max(50 GHz, M * 12.5 GHz, min_spacing)
        final_path = None
        selected_mode_info = None
        service_req = None
        used_srv_spacing = ref_spacing

        for cand_mode in active_modes:
            cand_spacing = calculate_mode_spacing(
                cand_mode,
                min_commercial_spacing=ref_spacing,
                slot_granularity=slot_granularity,
            )
            cand_equipment = deepcopy(sim_equipment)
            cand_equipment["Transceiver"][trx_type].mode = [cand_mode]

            srv_params = {
                "request_id": f"srv_{source}_{destination}_{int(effective_req_bitrate / 1e9)}G",
                "source": source,
                "destination": destination,
                "trx_type": trx_type,
                "trx_mode": None,
                "format": None,
                "nodes_list": [destination],
                "loose_list": ["STRICT"],
                "spacing": cand_spacing,
                "baud_rate": None,
                "bit_rate": float(cand_mode.get("bit_rate", effective_req_bitrate)),
                "path_bandwidth": float(cand_mode.get("bit_rate", effective_req_bitrate)),
                "roll_off": float(cand_mode.get("roll_off", 0.15)),
                "tx_osnr": float(cand_mode.get("tx_osnr", 40.0)),
                "equalization_offset_db": float(cand_mode.get("equalization_offset_db", 0.0)),
                "penalties": cand_mode.get("penalties", {}),
                "power": power_watts,
                "tx_power": power_watts,
                "f_min": f_limits["f_min"],
                "f_max": f_limits["f_max"],
                "effective_freq_slot": None,
            }
            cand_req = PathRequest(**srv_params)
            path = compute_constrained_path(network, cand_req)
            opt_res = propagate_and_optimize_mode(path, cand_req, cand_equipment)

            if isinstance(opt_res, (tuple, list)) and len(opt_res) >= 2:
                cand_path, cand_mode_info = opt_res[0], opt_res[1]
            elif isinstance(opt_res, (tuple, list)) and len(opt_res) == 1:
                cand_path, cand_mode_info = opt_res[0], None
            else:
                cand_path, cand_mode_info = opt_res, None

            final_path = cand_path
            selected_mode_info = cand_mode_info
            service_req = cand_req
            used_srv_spacing = cand_spacing

            if cand_path and cand_mode_info and not getattr(cand_req, "blocking_reason", None):
                break

        if not final_path or not selected_mode_info:
            return {
                "is_feasible": False,
                "error": "No feasible transceiver mode satisfies transmission requirements.",
            }

        selected_format = selected_mode_info.get("format", "unknown")
        selected_bitrate = float(selected_mode_info.get("bit_rate", effective_req_bitrate))
        selected_baud_rate = float(selected_mode_info.get("baud_rate", 32e9))
        selected_roll_off = float(selected_mode_info.get("roll_off", 0.15))
        selected_min_osnr = float(selected_mode_info.get("OSNR", 11.0))

        # 3. Calculate spectrum slots M
        signal_bw = selected_baud_rate * (1.0 + selected_roll_off)
        m_slots = max(1, int(math.ceil(signal_bw / slot_granularity)))
        effective_spacing_ghz = (m_slots * slot_granularity) / 1e9

        # 4. Extract physical simulation metrics from destination transceiver node
        dst_node = final_path[-1]
        snr_01nm = getattr(dst_node, "snr_01nm", None)
        snr_array = snr_01nm if snr_01nm is not None else getattr(dst_node, "snr", [0.0])
        osnr_01nm = getattr(dst_node, "osnr_ase_01nm", None)
        osnr_array = osnr_01nm if osnr_01nm is not None else [0.0]
        propagated_nch = len(snr_array) if hasattr(snr_array, "__len__") else 1

        final_gsnr_01nm = float(min(snr_array))
        final_osnr_01nm = float(min(osnr_array))
        chromatic_dispersion = float(dst_node.chromatic_dispersion[-1]) if hasattr(dst_node, "chromatic_dispersion") else 0.0
        pmd = float(dst_node.pmd[-1]) if hasattr(dst_node, "pmd") else 0.0
        latency = float(dst_node.latency[-1]) if hasattr(dst_node, "latency") else 0.0

        sys_margin = sim_equipment["SI"]["default"].sys_margins
        required_threshold = selected_min_osnr + sys_margin
        snr_margin = final_gsnr_01nm - required_threshold
        is_feasible = (final_gsnr_01nm >= required_threshold) and not getattr(service_req, "blocking_reason", None)

        # Trace path elements
        path_trace = [f"{el.__class__.__name__}({getattr(el, 'uid', '')})" for el in final_path]

        result: Dict[str, Any] = {
            "is_feasible": is_feasible,
            "source": source,
            "destination": destination,
            "requested_bit_rate_gbps": round(bit_rate / 1e9, 2),
            "selected_mode": {
                "format": selected_format,
                "modulation": MODE_DESCRIPTIONS.get(selected_format.lower(), {}).get("format", "Coherent"),
                "achieved_bit_rate_gbps": round(selected_bitrate / 1e9, 2),
                "baud_rate_gbaud": round(selected_baud_rate / 1e9, 2),
                "signal_bandwidth_ghz": round(signal_bw / 1e9, 2),
                "min_required_osnr_db": round(selected_min_osnr, 2),
                "system_margin_db": round(sys_margin, 2),
                "required_gsnr_threshold_db": round(required_threshold, 2),
            },
            "spectrum_allocation": {
                "optical_band": band.upper(),
                "slot_granularity_ghz": round(slot_granularity / 1e9, 2),
                "m_slots": m_slots,
                "total_channel_width_ghz": round(effective_spacing_ghz, 2),
                "propagation_spacing_ghz": round(used_srv_spacing / 1e9, 2),
                "propagated_channels": propagated_nch,
            },
            "metrics": {
                "final_gsnr_01nm_db": round(final_gsnr_01nm, 2),
                "final_osnr_ase_01nm_db": round(final_osnr_01nm, 2),
                "snr_margin_db": round(snr_margin, 2),
                "chromatic_dispersion_ps_per_nm": round(chromatic_dispersion, 2),
                "pmd_ps": round(pmd, 2),
                "latency_ms": round(latency, 3),
            },
            "path_elements_count": len(final_path),
            "path_sequence": path_trace,
        }

        logger.info("=" * 75)
        logger.info("                 QUALITY OF TRANSMISSION (QOT) RESULT")
        logger.info("=" * 75)
        logger.info("Demand: %s -> %s (Bitrate: %.1f Gbps)", source, destination, bit_rate / 1e9)
        logger.info("Transmission Feasible: %s", "YES" if is_feasible else "NO")
        logger.info(
            "Selected Mode: %s (%s @ %.1f Gbaud, Achieved: %.1f Gbps)",
            result["selected_mode"]["format"],
            result["selected_mode"]["modulation"],
            result["selected_mode"]["baud_rate_gbaud"],
            result["selected_mode"]["achieved_bit_rate_gbps"],
        )
        logger.info(
            "Required Flex-Grid Slots: M = %d slots (%.1f GHz width)",
            result["spectrum_allocation"]["m_slots"],
            result["spectrum_allocation"]["total_channel_width_ghz"],
        )
        logger.info(
            "Physical Metrics: GSNR = %.2f dB (Threshold: %.2f dB, Margin: %+.2f dB), OSNR = %.2f dB",
            result["metrics"]["final_gsnr_01nm_db"],
            result["selected_mode"]["required_gsnr_threshold_db"],
            result["metrics"]["snr_margin_db"],
            result["metrics"]["final_osnr_ase_01nm_db"],
        )
        logger.info(
            "Fiber Impairments: CD = %.1f ps/nm, PMD = %.2f ps, Latency = %.3f ms",
            result["metrics"]["chromatic_dispersion_ps_per_nm"],
            result["metrics"]["pmd_ps"],
            result["metrics"]["latency_ms"],
        )
        logger.info("Physical Elements Traversed: %d", result["path_elements_count"])
        logger.info("=" * 75)

        return result

    except Exception as exc:
        logger.error("QoT evaluation failed: %s", exc, exc_info=True)
        return {
            "is_feasible": False,
            "error": str(exc),
        }
