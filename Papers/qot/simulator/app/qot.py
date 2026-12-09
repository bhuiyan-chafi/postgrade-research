import json
import logging
import math
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from gnpy.core.utils import dbm2watt
from gnpy.tools.json_io import load_equipments_and_configs, network_from_json
from gnpy.tools.worker_utils import (
    add_missing_elements_in_network,
    design_network
)
from gnpy.topology.request import (
    PathRequest,
    compute_constrained_path,
    propagate_and_optimize_mode,
)

from . import db
from .enums import terminal_types, multiplexer_types, span_target_length, default_edfa_variety, default_fiber_variety, fiber_loss_coef, min_slot_granularity, band
logger = logging.getLogger("qot.py")
logging.getLogger("gnpy.topology.request").setLevel(logging.WARNING)

QOT_CACHE: Dict[Tuple[Tuple[str, ...], float, str], Dict[str, Any]] = {}
DEVICE_TYPE_CACHE: Dict[str, Tuple[str, str]] = {}


def reset_device_type_cache() -> None:
    DEVICE_TYPE_CACHE.clear()


def calculate_mode_spacing(
    mode: Dict[str, Any],
    min_commercial_spacing: float = 50e9
) -> float:
    baud_rate = float(mode.get("baud_rate", 0e9))
    roll_off = float(mode.get("roll_off", 0))
    # in GHz
    min_spacing = float(mode.get("min_spacing", min_commercial_spacing))
    signal_bw = baud_rate * (1.0 + roll_off)
    m_slots = math.ceil(signal_bw / min_slot_granularity)
    # channel bandwidth in flex-grid
    flex_grid_width = m_slots * min_slot_granularity
    return flex_grid_width


def get_eqpt_config_path() -> Path:
    candidates = [
        Path(__file__).resolve().parent.parent / "eqpt_config.json",
        Path("/app/eqpt_config.json"),
    ]
    for p in candidates:
        if p.exists():
            return p
    raise ImportError("Equipment configurations not found, aborting...")


def adapt_devices_with_gnpy(device_name: str) -> Tuple[str, str]:
    if device_name in DEVICE_TYPE_CACHE:
        return DEVICE_TYPE_CACHE[device_name]
    # conneting to db for fetching device types
    with db.get_db_cursor() as cur:
        cur.execute(
            "SELECT type, model FROM devices WHERE name = %s LIMIT 1;", (device_name,))
        row = cur.fetchone()
    if not row:
        raise ValueError(f"Device '{device_name}' not found in database.")
    device_type = row["type"].lower()
    type_variety = row["model"]
    # logger.info(
    #     f"Detected device-type: [{device_type}] and model: [{type_variety}]")
    if device_type in terminal_types:
        res = ("Transceiver", type_variety)
        DEVICE_TYPE_CACHE[device_name] = res
        return res
    elif device_type in multiplexer_types:
        res = ("Roadm", type_variety)
        DEVICE_TYPE_CACHE[device_name] = res
        return res
    raise ValueError(
        "Device type and variety could not be deteceted, aborting...")


def translate_path_to_gnpy_topology(
    selected_path: Dict[str, Any]
) -> Dict[str, Any]:
    elements_dict: Dict[str, Dict[str, Any]] = {}
    connections: List[Dict[str, str]] = []

    hops = selected_path.get("hops", [])
    node_path = selected_path.get("node_path", [])
    # 1. Register all nodes encountered in node_path
    for node_name in node_path:
        device_type, type_variety = adapt_devices_with_gnpy(node_name)
        elements_dict[node_name] = {
            "uid": node_name,
            "type": device_type,
            "type_variety": type_variety
        }

    # break the single links into fiber spans and select the edfa
    for hop_idx, hop in enumerate(hops, start=1):
        u = hop["src_device"]
        v = hop["dst_device"]
        length = float(hop.get("length", 0.0))

        # client links that needs no edfa
        if length <= 0.0:
            # logger.info(
            #     f"client link hop: [{hop_idx}] {u} -> {v}")
            connections.append({"from_node": u, "to_node": v})
            continue

        # line links that requires SPANs and EDFAs
        n_spans = max(1, math.ceil(length/span_target_length))

        current_node = u
        for s_idx in range(1, n_spans + 1):
            fiber_uid = f"Fiber_{u}_{v}_span{s_idx}"
            elements_dict[fiber_uid] = {
                "uid": fiber_uid,
                "type": "Fiber",
                "type_variety": default_fiber_variety,
                "params": {
                    "type_variety": default_fiber_variety,
                    "length": span_target_length,
                    "loss_coef": fiber_loss_coef,
                    "length_units": "km"
                },
            }
            # node to span (fiber) connection
            connections.append(
                {"from_node": current_node, "to_node": fiber_uid})
            current_node = fiber_uid

            # add fiber
            if s_idx < n_spans:
                edfa_uid = f"Edfa_{u}_{v}_span{s_idx}"
                chosen_edfa_variety = default_edfa_variety
                elements_dict[edfa_uid] = {
                    "uid": edfa_uid,
                    "type": "Edfa",
                    "type_variety": chosen_edfa_variety
                }
                # Connect Fiber -> EDFA
                connections.append(
                    {"from_node": current_node, "to_node": edfa_uid})
                current_node = edfa_uid

        # Connect last span element to destination ROADM v
        connections.append({"from_node": current_node, "to_node": v})

    gnpy_topology = {
        "network_name": f"Topology_{selected_path.get('path_id', 1)}_{'_'.join(node_path)}",
        "elements": list(elements_dict.values()),
        "connections": connections,
    }
    # logging the translated topology
    # logger.info("Translated GNPy topology:\n%s",
    #             json.dumps(gnpy_topology, indent=2))

    return gnpy_topology


def quality_of_transmission(
    selected_path: Dict[str, Any],
    bit_rate: float = 0e9
) -> Dict[str, Any]:
    node_path = selected_path.get("node_path", [])
    source = node_path[0]
    destination = node_path[-1]
    _, trx_model = adapt_devices_with_gnpy(source)
    cache_key = (tuple(node_path), float(bit_rate), trx_model)
    if cache_key in QOT_CACHE:
        return deepcopy(QOT_CACHE[cache_key])

    logger.info(
        f"Evaluating QoT for [{' -> '.join(node_path)}] for {bit_rate/1e9}Gbps")
    eqpt_path = get_eqpt_config_path()

    # adapt topology with GNPy format
    gnpy_topology = translate_path_to_gnpy_topology(selected_path)

    try:
        # Load equipment profiles
        equipment = load_equipments_and_configs(eqpt_path, [], [])
        sim_equipment = deepcopy(equipment)
        # if the source is a trasnceiver then fetch the operational modes by matching the type_variety
        trx_type = next(
            el["type_variety"] for el in gnpy_topology["elements"] if el["uid"] == source
        )

        modes = sim_equipment["Transceiver"][trx_type].mode
        if bit_rate:
            modes = [m for m in modes if float(
                m.get("bit_rate", 0)) <= bit_rate]

        # candidate modes: highest bit_rate first, then most spectrally efficient (lowest baud_rate)
        active_modes = sorted(
            modes,
            key = lambda m: (-float(m.get("bit_rate", 0)),
                           float(m.get("baud_rate", 0)), float(m.get("OSNR", 0))),
        )
        sim_equipment["Transceiver"][trx_type].mode = active_modes

        # Build network and insert missing elements (EDFA boosters and preamplifiers)
        # this is from GNPy default
        network = network_from_json(deepcopy(gnpy_topology), sim_equipment)
        add_missing_elements_in_network(network, sim_equipment)

        # Build reference request for optical network gain design using SI baseline spacing (50 GHz)
        # this is built from eqpt_config.json -> "SI" block
        si_default = sim_equipment["SI"]["default"]
        ref_spacing = float(si_default.spacing)
        f_min = float(si_default.f_min)
        f_max = float(si_default.f_max)
        power_watts = dbm2watt(si_default.power_dbm)
        tx_power_watts = dbm2watt(
            si_default.tx_power_dbm if si_default.tx_power_dbm is not None else si_default.power_dbm
        )
        ref_nb_channel = max(
            1, int(math.floor((f_max - f_min) / ref_spacing)))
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
            "tx_power": tx_power_watts,
            "nb_channel": ref_nb_channel,
            "f_min": f_min,
            "f_max": f_max,
        }
        ref_req = PathRequest(**ref_params)
        # the physical network, GNPy default
        design_network(ref_req, network, sim_equipment,
                       set_connector_losses = True, verbose = False)

        # Evaluate candidate modes with dynamic WDM comb spacing = max(50 GHz, M * 12.5 GHz, min_spacing)
        primary_result: Optional[Dict[str, Any]] = None
        last_result: Optional[Dict[str, Any]] = None
        evaluated_modes: List[Dict[str, Any]] = []
        sys_margin = sim_equipment["SI"]["default"].sys_margins

        for cand_mode in active_modes:
            cand_spacing = calculate_mode_spacing(
                cand_mode,
                min_commercial_spacing = ref_spacing
            )
            cand_equipment = deepcopy(sim_equipment)
            cand_equipment["Transceiver"][trx_type].mode = [cand_mode]

            srv_params = {
                "request_id": f"srv_{source}_{destination}_{int(bit_rate / 1e9)}G",
                "source": source,
                "destination": destination,
                "trx_type": trx_type,
                "trx_mode": None,
                "format": None,
                "nodes_list": [destination],
                "loose_list": ["STRICT"],
                "spacing": cand_spacing,
                "baud_rate": None,
                "bit_rate": float(cand_mode.get("bit_rate", bit_rate)),
                "path_bandwidth": float(cand_mode.get("bit_rate", bit_rate)),
                "roll_off": float(cand_mode.get("roll_off", si_default.roll_off)),
                "tx_osnr": float(cand_mode.get("tx_osnr", si_default.tx_osnr)),
                "equalization_offset_db": float(cand_mode.get("equalization_offset_db", 0.0)),
                "penalties": cand_mode.get("penalties", {}),
                "power": power_watts,
                "tx_power": tx_power_watts,
                "f_min": f_min,
                "f_max": f_max,
                "effective_freq_slot": None,
            }
            cand_req = PathRequest(**srv_params)
            path = compute_constrained_path(network, cand_req)
            opt_res = propagate_and_optimize_mode(
                path, cand_req, cand_equipment)

            if isinstance(opt_res, (tuple, list)) and len(opt_res) >= 2:
                cand_path, cand_mode_info = opt_res[0], opt_res[1]
            elif isinstance(opt_res, (tuple, list)) and len(opt_res) == 1:
                cand_path, cand_mode_info = opt_res[0], None
            else:
                cand_path, cand_mode_info = opt_res, None

            if not cand_path or not cand_mode_info:
                if primary_result is None:
                    required_gsnr = round(
                        float(cand_mode.get("OSNR", 0.0)) + float(sys_margin), 2)
                    logger.info(
                        "mode : %s, computed_gsnr : %s, required_gsnr : %s",
                        cand_mode.get("format", "unknown"),
                        None,
                        required_gsnr,
                    )
                continue

            selected_format = cand_mode_info.get("format", "unknown")
            selected_bitrate = float(cand_mode_info.get("bit_rate", bit_rate))
            selected_baud_rate = float(cand_mode_info.get(
                "baud_rate", si_default.baud_rate))
            selected_roll_off = float(cand_mode_info.get(
                "roll_off", si_default.roll_off))
            selected_min_osnr = float(cand_mode_info.get("OSNR", 11.0))
            required_transceivers = max(
                1, math.ceil(bit_rate / selected_bitrate)) if selected_bitrate > 0 else 1
            signal_bw = selected_baud_rate * (1.0 + selected_roll_off)
            m_slots = max(1, int(math.ceil(signal_bw / min_slot_granularity)))
            effective_spacing_ghz = (m_slots * min_slot_granularity) / 1e9

            dst_node = cand_path[-1]
            snr_01nm = getattr(dst_node, "snr_01nm", None)
            snr_array = snr_01nm if snr_01nm is not None else getattr(
                dst_node, "snr", [0.0])
            osnr_01nm = getattr(dst_node, "osnr_ase_01nm", None)
            osnr_array = osnr_01nm if osnr_01nm is not None else [0.0]
            propagated_nch = len(snr_array) if hasattr(snr_array, "__len__") else 1

            final_gsnr_01nm = float(min(snr_array))
            final_osnr_01nm = float(min(osnr_array))
            chromatic_dispersion = float(
                dst_node.chromatic_dispersion[-1]) if hasattr(dst_node, "chromatic_dispersion") else 0.0
            pmd = float(dst_node.pmd[-1]) if hasattr(dst_node, "pmd") else 0.0
            latency = float(
                dst_node.latency[-1]) if hasattr(dst_node, "latency") else 0.0

            required_threshold = selected_min_osnr + sys_margin
            snr_margin = final_gsnr_01nm - required_threshold
            is_feasible = (final_gsnr_01nm >= required_threshold) and not getattr(
                cand_req, "blocking_reason", None)
            path_trace = [
                f"{el.__class__.__name__}({getattr(el, 'uid', '')})" for el in cand_path]

            mode_result: Dict[str, Any] = {
                "is_feasible": is_feasible,
                "source": source,
                "destination": destination,
                "requested_bit_rate_gbps": round(bit_rate / 1e9, 2),
                "selected_mode": {
                    "format": selected_format,
                    "achieved_bit_rate_hz": selected_bitrate,
                    "achieved_bit_rate_gbps": round(selected_bitrate / 1e9, 2),
                    "baud_rate_gbaud": round(selected_baud_rate / 1e9, 2),
                    "signal_bandwidth_ghz": round(signal_bw / 1e9, 2),
                    "min_required_osnr_db": round(selected_min_osnr, 2),
                    "system_margin_db": round(sys_margin, 2),
                    "required_gsnr_threshold_db": round(required_threshold, 2)
                },
                "spectrum_allocation": {
                    "optical_band": band.upper(),
                    "slot_granularity_ghz": round(min_slot_granularity / 1e9, 2),
                    "m_slots": m_slots,
                    "total_channel_width_ghz": round(effective_spacing_ghz, 2),
                    "propagation_spacing_ghz": round(cand_spacing / 1e9, 2),
                    "propagated_channels": propagated_nch,
                },
                "metrics": {
                    "final_gsnr_01nm_db": round(final_gsnr_01nm, 2),
                    "final_osnr_ase_01nm_db": round(final_osnr_01nm, 2),
                    "snr_margin_db": round(snr_margin, 2),
                    "required_transceivers": required_transceivers,
                    "chromatic_dispersion_ps_per_nm": round(chromatic_dispersion, 2),
                    "pmd_ps": round(pmd, 2),
                    "latency_ms": round(latency, 3),
                },
                "path_elements_count": len(cand_path),
                "path_sequence": path_trace,
            }
            evaluated_modes.append(mode_result)

            if primary_result is None:
                if is_feasible:
                    primary_result = deepcopy(mode_result)
                else:
                    last_result = deepcopy(mode_result)
                    logger.info(
                        "mode : %s, computed_gsnr : %s, required_gsnr : %s",
                        cand_mode.get("format", "unknown"),
                        round(final_gsnr_01nm, 2),
                        round(required_threshold, 2),
                    )

        result = primary_result if primary_result is not None else last_result
        if result is None:
            infeasible_res = {
                "is_feasible": False,
                "error": "No feasible transceiver mode satisfies transmission requirements.",
                "evaluated_modes": [],
            }
            QOT_CACHE[cache_key] = deepcopy(infeasible_res)
            return infeasible_res

        logger.info(f"Computed bandwidth: {result['selected_mode']['signal_bandwidth_ghz']}GHz")
        logger.info(f"Required flex-grid slots: {result['spectrum_allocation']['m_slots']}")
        logger.info(f"Final effective bandwidth: {result['spectrum_allocation']['total_channel_width_ghz']}")
        logger.info(f"Transmission Feasibility: {result['is_feasible']}")
        logger.info(
            "Selected Mode: %s (%.1f Gbaud, Achieved: %.1f Gbps)",
            result["selected_mode"]["format"],
            result["selected_mode"]["baud_rate_gbaud"],
            result["selected_mode"]["achieved_bit_rate_gbps"],
        )
        logger.info(
            "Required Flex-Grid Slots: M = %d slots (%.1f GHz width)",
            result["spectrum_allocation"]["m_slots"],
            result["spectrum_allocation"]["total_channel_width_ghz"],
        )
        logger.info(
            "Results: GSNR = %.2f dB (Required: %.2f dB, Margin: %+.2f dB), OSNR (without NLI) = %.2f dB, Required Transceivers = %d",
            result["metrics"]["final_gsnr_01nm_db"],
            result["selected_mode"]["required_gsnr_threshold_db"],
            result["metrics"]["snr_margin_db"],
            result["metrics"]["final_osnr_ase_01nm_db"],
            result["metrics"]["required_transceivers"],
        )
        logger.info(
            "Fiber Impairments: CD = %.1f ps/nm, PMD = %.2f ps, Latency = %.3f ms",
            result["metrics"]["chromatic_dispersion_ps_per_nm"],
            result["metrics"]["pmd_ps"],
            result["metrics"]["latency_ms"],
        )
        result["evaluated_modes"] = evaluated_modes
        QOT_CACHE[cache_key] = deepcopy(result)
        return result

    except Exception as exc:
        logger.error("QoT evaluation failed: %s", exc, exc_info=True)
        return {
            "is_feasible": False,
            "error": str(exc),
        }
