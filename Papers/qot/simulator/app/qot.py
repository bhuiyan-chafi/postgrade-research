import json
import logging
import math
from copy import deepcopy
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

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
from .enums import multiplexer_types, span_target_length, default_edfa_variety, default_fiber_variety, fiber_loss_coef, f_min, min_slot_granularity, band
logger = logging.getLogger("qot.py")
logging.getLogger("gnpy.topology.request").setLevel(logging.WARNING)

DEVICE_TYPE_CACHE: Dict[str, Tuple[str, str]] = {}
_EQUIPMENT_CACHE: Optional[Dict[str, Any]] = None


def reset_device_type_cache() -> None:
    global _EQUIPMENT_CACHE
    DEVICE_TYPE_CACHE.clear()
    _EQUIPMENT_CACHE = None


def _get_terminal_device() -> str:
    from sim_orchestrator.parameters import terminal_device
    return str(terminal_device)


def _load_equipment(eqpt_path: Path) -> Dict[str, Any]:
    global _EQUIPMENT_CACHE
    if _EQUIPMENT_CACHE is None:
        _EQUIPMENT_CACHE = load_equipments_and_configs(eqpt_path, [], [])
    return deepcopy(_EQUIPMENT_CACHE)


def calculate_mode_spacing(
    mode: Dict[str, Any],
    min_commercial_spacing: float = 50e9
) -> float:
    baud_rate = float(mode.get("baud_rate", 0e9))
    roll_off = float(mode.get("roll_off", 0))
    # in GHz
    min_spacing = float(mode.get("min_spacing", min_commercial_spacing))
    signal_bw = baud_rate * (1.0 + roll_off)
    m_slots = max(
        math.ceil(signal_bw / min_slot_granularity),
        math.ceil(min_spacing / min_slot_granularity),
    )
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
    with db.get_db_cursor() as cur:
        cur.execute(
            "SELECT type, model FROM devices WHERE name = %s LIMIT 1;", (device_name,))
        row = cur.fetchone()
    if not row:
        raise ValueError(f"Device '{device_name}' not found in database.")
    device_type = row["type"].lower()
    type_variety = row["model"]
    if device_type in multiplexer_types:
        res = ("Roadm", type_variety)
        DEVICE_TYPE_CACHE[device_name] = res
        return res
    raise ValueError(
        "Device type and variety could not be deteceted, aborting...")


def translate_path_to_gnpy_topology(
    selected_path: Dict[str, Any],
    trx_type: str,
) -> Tuple[Dict[str, Any], str, str]:
    elements_dict: Dict[str, Dict[str, Any]] = {}
    connections: List[Dict[str, str]] = []

    hops = selected_path.get("hops", [])
    node_path = selected_path.get("node_path", [])
    src_trx_uid = f"trx_{node_path[0]}"
    dst_trx_uid = f"trx_{node_path[-1]}"

    elements_dict[src_trx_uid] = {
        "uid": src_trx_uid,
        "type": "Transceiver",
        "type_variety": trx_type,
    }
    for node_name in node_path:
        device_type, type_variety = adapt_devices_with_gnpy(node_name)
        elements_dict[node_name] = {
            "uid": node_name,
            "type": device_type,
            "type_variety": type_variety,
        }
    elements_dict[dst_trx_uid] = {
        "uid": dst_trx_uid,
        "type": "Transceiver",
        "type_variety": trx_type,
    }

    connections.append({"from_node": src_trx_uid, "to_node": node_path[0]})

    # break the single links into fiber spans and select the edfa
    for hop_idx, hop in enumerate(hops, start=1):
        u = hop["src_device"]
        v = hop["dst_device"]
        length = float(hop.get("length", 0.0))

        if length <= 0.0:
            connections.append({"from_node": u, "to_node": v})
            continue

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
            connections.append(
                {"from_node": current_node, "to_node": fiber_uid})
            current_node = fiber_uid

            if s_idx < n_spans:
                edfa_uid = f"Edfa_{u}_{v}_span{s_idx}"
                elements_dict[edfa_uid] = {
                    "uid": edfa_uid,
                    "type": "Edfa",
                    "type_variety": default_edfa_variety,
                }
                connections.append(
                    {"from_node": current_node, "to_node": edfa_uid})
                current_node = edfa_uid

        connections.append({"from_node": current_node, "to_node": v})

    connections.append({"from_node": node_path[-1], "to_node": dst_trx_uid})

    gnpy_topology = {
        "network_name": f"Topology_{selected_path.get('path_id', 1)}_{'_'.join(node_path)}",
        "elements": list(elements_dict.values()),
        "connections": connections,
    }
    return gnpy_topology, src_trx_uid, dst_trx_uid


def _path_topology_signature(
    path_dict: Dict[str, Any],
) -> Tuple[Tuple[str, str, float], ...]:
    return tuple(
        (
            str(h["src_device"]),
            str(h["dst_device"]),
            float(h.get("length", 0.0)),
        )
        for h in path_dict.get("hops", [])
    )


def _build_designed_gnpy_network(
    path_dict: Dict[str, Any],
    sim_equipment: Dict[str, Any],
    trx_type: str,
    ref_spacing: float,
    si_f_min: float,
    si_f_max: float,
    power_watts: float,
    tx_power_watts: float,
) -> Tuple[Any, str, str]:
    gnpy_topology, src_trx_uid, dst_trx_uid = translate_path_to_gnpy_topology(
        path_dict, trx_type
    )
    network = network_from_json(deepcopy(gnpy_topology), sim_equipment)
    add_missing_elements_in_network(network, sim_equipment)

    ref_nb_channel = max(
        1, int(math.floor((si_f_max - si_f_min) / ref_spacing))
    )
    ref_params = {
        "request_id": f"ref_{src_trx_uid}_{dst_trx_uid}_p{path_dict.get('path_id', 1)}",
        "source": src_trx_uid,
        "destination": dst_trx_uid,
        "trx_type": trx_type,
        "trx_mode": "",
        "format": "",
        "nodes_list": [dst_trx_uid],
        "loose_list": ["STRICT"],
        "spacing": ref_spacing,
        "power": power_watts,
        "tx_power": tx_power_watts,
        "nb_channel": ref_nb_channel,
        "f_min": si_f_min,
        "f_max": si_f_max,
    }
    ref_req = PathRequest(**ref_params)
    design_network(
        ref_req,
        network,
        sim_equipment,
        set_connector_losses=True,
        verbose=False,
    )
    return network, src_trx_uid, dst_trx_uid


def quality_of_transmission(
    selected_path: Dict[str, Any],
    bit_rate: float = 0e9,
    final_bitmap: Optional[str] = None,
    path_resolver: Optional[Callable[[int, int], Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    node_path = selected_path.get("node_path", [])
    source = node_path[0]
    destination = node_path[-1]

    logger.info(
        f"Evaluating QoT for [{' -> '.join(node_path)}] for {bit_rate/1e9}Gbps")
    eqpt_path = get_eqpt_config_path()

    try:
        sim_equipment = _load_equipment(eqpt_path)
        trx_type = _get_terminal_device()
        if trx_type not in sim_equipment["Transceiver"]:
            raise ValueError(f"Transceiver model '{trx_type}' not found in eqpt_config.json.")

        modes = sim_equipment["Transceiver"][trx_type].mode
        if bit_rate:
            modes = [m for m in modes if float(
                m.get("bit_rate", 0)) <= bit_rate]

        # candidate modes: highest bit_rate first, then most spectrally efficient (lowest baud_rate)
        active_modes = sorted(
            modes,
            key=lambda m: (-float(m.get("bit_rate", 0)),
                           float(m.get("baud_rate", 0)), float(m.get("OSNR", 0))),
        )
        sim_equipment["Transceiver"][trx_type].mode = active_modes

        # Reference parameters from eqpt_config.json -> "SI" block
        si_default = sim_equipment["SI"]["default"]
        ref_spacing = float(si_default.spacing)
        si_f_min = float(si_default.f_min)
        si_f_max = float(si_default.f_max)
        power_watts = dbm2watt(si_default.power_dbm)
        tx_power_watts = dbm2watt(
            si_default.tx_power_dbm if si_default.tx_power_dbm is not None else si_default.power_dbm
        )

        # Cache designed GNPy networks within this QoT evaluation by hop signature
        designed_networks: Dict[Tuple[Tuple[str, str, float], ...], Tuple[Any, str, str]] = {}

        def _get_base_network(path_dict: Dict[str, Any]) -> Tuple[Any, str, str]:
            sig = _path_topology_signature(path_dict)
            if sig not in designed_networks:
                designed_networks[sig] = _build_designed_gnpy_network(
                    path_dict=path_dict,
                    sim_equipment=sim_equipment,
                    trx_type=trx_type,
                    ref_spacing=ref_spacing,
                    si_f_min=si_f_min,
                    si_f_max=si_f_max,
                    power_watts=power_watts,
                    tx_power_watts=tx_power_watts,
                )
            return designed_networks[sig]

        # Evaluate candidate modes with dynamic WDM comb spacing = max(50 GHz, M * 12.5 GHz, min_spacing)
        primary_result: Optional[Dict[str, Any]] = None
        last_result: Optional[Dict[str, Any]] = None
        evaluated_modes: List[Dict[str, Any]] = []
        sys_margin = sim_equipment["SI"]["default"].sys_margins
        skipped_for_spectrum = 0
        skipped_for_path = 0

        for cand_mode in active_modes:
            cand_spacing = calculate_mode_spacing(
                cand_mode,
                min_commercial_spacing=ref_spacing
            )
            cand_m_slots = max(
                1, int(round(cand_spacing / min_slot_granularity)))
            cand_format = cand_mode.get("format", "unknown")
            cand_bit_rate = float(cand_mode.get("bit_rate", bit_rate))
            cand_baud_rate = float(cand_mode.get(
                "baud_rate", si_default.baud_rate))
            cand_roll_off = float(cand_mode.get(
                "roll_off", si_default.roll_off))
            cand_tx_osnr = float(cand_mode.get("tx_osnr", si_default.tx_osnr))
            cand_min_osnr = float(cand_mode.get("OSNR", 0.0))
            cand_required_transceivers = (
                max(1, math.ceil(bit_rate / cand_bit_rate))
                if cand_bit_rate > 0
                else 1
            )

            allocations: List[Dict[str, Any]] = []
            if path_resolver is not None:
                res = path_resolver(cand_required_transceivers, cand_m_slots)
                if not res.get("ok"):
                    if res.get("blocking_reason") == "spectrum":
                        skipped_for_spectrum += 1
                    else:
                        skipped_for_path += 1
                    logger.info(
                        "Skipping candidate mode [%s] (k=%d, m_slots=%d): %s",
                        cand_format,
                        cand_required_transceivers,
                        cand_m_slots,
                        res.get("error", "Unavailable"),
                    )
                    continue
                allocations = res["allocations"]
            else:
                starting_index: Optional[int] = None
                starting_freq_hz: Optional[float] = None
                central_freq_hz: Optional[float] = None
                starting_freq_thz: Optional[float] = None
                central_freq_thz: Optional[float] = None
                if final_bitmap is not None:
                    starting_index = final_bitmap.find("1" * cand_m_slots)
                    if starting_index == -1:
                        skipped_for_spectrum += 1
                        logger.info(
                            "Skipping candidate mode [%s]: no %d contiguous slots available in final_bitmap.",
                            cand_format,
                            cand_m_slots,
                        )
                        continue
                    starting_freq_hz = f_min + starting_index * min_slot_granularity
                    central_freq_hz = (
                        f_min + (starting_index + cand_m_slots /
                                 2.0) * min_slot_granularity
                    )
                    starting_freq_thz = round(starting_freq_hz / 1e12, 4)
                    central_freq_thz = round(central_freq_hz / 1e12, 4)
                allocations = [{
                    "path_index": 1,
                    "path": selected_path,
                    "starting_index": starting_index,
                    "starting_frequency_hz": starting_freq_hz,
                    "central_frequency_hz": central_freq_hz,
                    "starting_frequency_thz": starting_freq_thz,
                    "central_frequency_thz": central_freq_thz,
                }]

            cand_equipment = deepcopy(sim_equipment)
            cand_equipment["Transceiver"][trx_type].mode = [cand_mode]

            paths_qot: List[Dict[str, Any]] = []
            selected_format = cand_format
            selected_bitrate = cand_bit_rate
            selected_baud_rate = cand_baud_rate
            selected_roll_off = cand_roll_off
            selected_min_osnr = cand_min_osnr
            propagated_nch = 1

            prop_cache: Dict[Tuple[Tuple[str, str, float], ...], Optional[Dict[str, Any]]] = {}

            for alloc in allocations:
                alloc_path = alloc["path"]
                sig = _path_topology_signature(alloc_path)
                if sig not in prop_cache:
                    base_network, src_trx_uid, dst_trx_uid = _get_base_network(alloc_path)
                    path_network = deepcopy(base_network)

                    srv_params = {
                        "request_id": f"srv_{source}_{destination}_{int(bit_rate / 1e9)}G_p{alloc['path_index']}",
                        "source": src_trx_uid,
                        "destination": dst_trx_uid,
                        "trx_type": trx_type,
                        "trx_mode": None,
                        "format": None,
                        "nodes_list": [dst_trx_uid],
                        "loose_list": ["STRICT"],
                        "spacing": cand_spacing,
                        "baud_rate": None,
                        "bit_rate": cand_bit_rate,
                        "path_bandwidth": cand_bit_rate,
                        "roll_off": cand_roll_off,
                        "tx_osnr": cand_tx_osnr,
                        "equalization_offset_db": float(cand_mode.get("equalization_offset_db", 0.0)),
                        "penalties": cand_mode.get("penalties", {}),
                        "power": power_watts,
                        "tx_power": tx_power_watts,
                        "f_min": si_f_min,
                        "f_max": si_f_max,
                        "effective_freq_slot": None,
                    }
                    cand_req = PathRequest(**srv_params)
                    path = compute_constrained_path(path_network, cand_req)
                    opt_res = propagate_and_optimize_mode(
                        path, cand_req, cand_equipment)

                    if isinstance(opt_res, (tuple, list)) and len(opt_res) >= 2:
                        cand_path, cand_mode_info = opt_res[0], opt_res[1]
                    elif isinstance(opt_res, (tuple, list)) and len(opt_res) == 1:
                        cand_path, cand_mode_info = opt_res[0], None
                    else:
                        cand_path, cand_mode_info = opt_res, None

                    if not cand_path or not cand_mode_info:
                        prop_cache[sig] = None
                    else:
                        s_fmt = cand_mode_info.get("format", "unknown")
                        s_br = float(cand_mode_info.get("bit_rate", bit_rate))
                        s_baud = float(cand_mode_info.get("baud_rate", si_default.baud_rate))
                        s_roff = float(cand_mode_info.get("roll_off", si_default.roll_off))
                        s_osnr = float(cand_mode_info.get("OSNR", 11.0))

                        dst_node = cand_path[-1]
                        snr_01nm = getattr(dst_node, "snr_01nm", None)
                        snr_array = snr_01nm if snr_01nm is not None else getattr(
                            dst_node, "snr", [0.0])
                        osnr_01nm = getattr(dst_node, "osnr_ase_01nm", None)
                        osnr_array = osnr_01nm if osnr_01nm is not None else [0.0]
                        nch = len(snr_array) if hasattr(snr_array, "__len__") else 1

                        p_gsnr = float(min(snr_array))
                        p_osnr = float(min(osnr_array))
                        p_cd = float(
                            dst_node.chromatic_dispersion[-1]) if hasattr(dst_node, "chromatic_dispersion") else 0.0
                        p_pmd = float(dst_node.pmd[-1]) if hasattr(dst_node, "pmd") else 0.0
                        p_lat = float(
                            dst_node.latency[-1]) if hasattr(dst_node, "latency") else 0.0
                        req_th = s_osnr + sys_margin
                        p_margin = p_gsnr - req_th
                        p_feas = (p_gsnr >= req_th) and not getattr(cand_req, "blocking_reason", None)
                        p_trace = [
                            f"{el.__class__.__name__}({getattr(el, 'uid', '')})" for el in cand_path
                        ]
                        prop_cache[sig] = {
                            "format": s_fmt,
                            "bit_rate": s_br,
                            "baud_rate": s_baud,
                            "roll_off": s_roff,
                            "min_osnr": s_osnr,
                            "propagated_nch": nch,
                            "path_gsnr_01nm": p_gsnr,
                            "path_osnr_01nm": p_osnr,
                            "path_cd": p_cd,
                            "path_pmd": p_pmd,
                            "path_latency": p_lat,
                            "required_threshold": req_th,
                            "path_margin": p_margin,
                            "path_is_feasible": p_feas,
                            "path_elements_count": len(cand_path),
                            "path_sequence": p_trace,
                        }

                cached_prop = prop_cache[sig]
                if cached_prop is None:
                    if primary_result is None:
                        required_gsnr = round(
                            float(cand_mode.get("OSNR", 0.0)) + float(sys_margin), 2)
                        logger.info(
                            "mode : %s, path : %d/%d, computed_gsnr : %s, required_gsnr : %s",
                            cand_format,
                            alloc["path_index"],
                            len(allocations),
                            None,
                            required_gsnr,
                        )
                    break

                selected_format = cached_prop["format"]
                selected_bitrate = cached_prop["bit_rate"]
                selected_baud_rate = cached_prop["baud_rate"]
                selected_roll_off = cached_prop["roll_off"]
                selected_min_osnr = cached_prop["min_osnr"]
                propagated_nch = cached_prop["propagated_nch"]
                path_gsnr_01nm = cached_prop["path_gsnr_01nm"]
                path_osnr_01nm = cached_prop["path_osnr_01nm"]
                path_cd = cached_prop["path_cd"]
                path_pmd = cached_prop["path_pmd"]
                path_latency = cached_prop["path_latency"]
                required_threshold = cached_prop["required_threshold"]
                path_margin = cached_prop["path_margin"]
                path_is_feasible = cached_prop["path_is_feasible"]

                paths_qot.append({
                    "path_index": alloc["path_index"],
                    "path_id": alloc_path.get("path_id"),
                    "is_feasible": path_is_feasible,
                    "starting_index": alloc["starting_index"],
                    "starting_frequency_thz": alloc["starting_frequency_thz"],
                    "central_frequency_thz": alloc["central_frequency_thz"],
                    "final_gsnr_01nm_db": round(path_gsnr_01nm, 2),
                    "final_osnr_ase_01nm_db": round(path_osnr_01nm, 2),
                    "snr_margin_db": round(path_margin, 2),
                    "chromatic_dispersion_ps_per_nm": round(path_cd, 2),
                    "pmd_ps": round(path_pmd, 2),
                    "latency_ms": round(path_latency, 3),
                    "path_elements_count": cached_prop["path_elements_count"],
                    "path_sequence": cached_prop["path_sequence"],
                })

                logger.info(
                    "Mode [%s] Path[%d/%d]: starting_index=%s, starting_freq=%s THz, central_freq=%s THz, "
                    "GSNR=%.2f dB (Required=%.2f dB, Margin=%+.2f dB), feasible=%s",
                    selected_format,
                    alloc["path_index"],
                    len(allocations),
                    alloc["starting_index"],
                    f"{alloc['starting_frequency_thz']:.4f}" if alloc["starting_frequency_thz"] is not None else "N/A",
                    f"{alloc['central_frequency_thz']:.4f}" if alloc["central_frequency_thz"] is not None else "N/A",
                    path_gsnr_01nm,
                    required_threshold,
                    path_margin,
                    path_is_feasible,
                )

            if len(paths_qot) != len(allocations):
                continue

            required_transceivers = max(
                1, math.ceil(bit_rate / selected_bitrate)) if selected_bitrate > 0 else 1
            signal_bw = selected_baud_rate * (1.0 + selected_roll_off)
            m_slots = cand_m_slots
            effective_spacing_ghz = cand_spacing / 1e9
            required_threshold = selected_min_osnr + sys_margin

            final_gsnr_01nm = min(pr["final_gsnr_01nm_db"] for pr in paths_qot)
            final_osnr_01nm = min(pr["final_osnr_ase_01nm_db"] for pr in paths_qot)
            snr_margin = min(pr["snr_margin_db"] for pr in paths_qot)
            chromatic_dispersion = max(pr["chromatic_dispersion_ps_per_nm"] for pr in paths_qot)
            pmd = max(pr["pmd_ps"] for pr in paths_qot)
            latency = max(pr["latency_ms"] for pr in paths_qot)
            is_feasible = all(pr["is_feasible"] for pr in paths_qot)

            first_pq = paths_qot[0]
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
                    "starting_index": first_pq["starting_index"],
                    "starting_frequency_thz": first_pq["starting_frequency_thz"],
                    "central_frequency_thz": first_pq["central_frequency_thz"],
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
                "paths_qot": paths_qot,
                "path_elements_count": first_pq["path_elements_count"],
                "path_sequence": first_pq["path_sequence"],
                "_resolved_paths": [a["path"] for a in allocations],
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
            if skipped_for_spectrum > 0 and skipped_for_path == 0:
                return {
                    "is_feasible": False,
                    "blocking_reason": "spectrum",
                    "error": "No contiguous spectrum slots available for any candidate transceiver mode.",
                    "evaluated_modes": evaluated_modes,
                }
            if skipped_for_path > 0 and skipped_for_spectrum == 0:
                return {
                    "is_feasible": False,
                    "blocking_reason": "path",
                    "error": "Insufficient parallel paths available for any candidate transceiver mode.",
                    "evaluated_modes": evaluated_modes,
                }
            if skipped_for_spectrum > 0:
                return {
                    "is_feasible": False,
                    "blocking_reason": "spectrum",
                    "error": "No feasible candidate transceiver mode met path and spectrum requirements.",
                    "evaluated_modes": evaluated_modes,
                }
            infeasible_res = {
                "is_feasible": False,
                "blocking_reason": "path",
                "error": "No feasible transceiver mode satisfies transmission requirements.",
                "evaluated_modes": [],
            }
            return infeasible_res

        if not result.get("is_feasible"):
            result.setdefault("blocking_reason", "path")

        logger.info(
            f"Computed bandwidth: {result['selected_mode']['signal_bandwidth_ghz']}GHz")
        logger.info(
            f"Required flex-grid slots: {result['spectrum_allocation']['m_slots']}")
        logger.info(
            f"Final effective bandwidth: {result['spectrum_allocation']['total_channel_width_ghz']}")
        logger.info(f"Transmission Feasibility: {result['is_feasible']}")
        logger.info(
            "Selected Mode: %s (%.1f Gbaud, Achieved: %.1f Gbps)",
            result["selected_mode"]["format"],
            result["selected_mode"]["baud_rate_gbaud"],
            result["selected_mode"]["achieved_bit_rate_gbps"],
        )
        logger.info(
            "Required Flex-Grid Slots: M = %d slots (%.1f GHz width), starting_index=%s, starting_freq=%s THz, central_freq=%s THz",
            result["spectrum_allocation"]["m_slots"],
            result["spectrum_allocation"]["total_channel_width_ghz"],
            result["spectrum_allocation"].get("starting_index"),
            result["spectrum_allocation"].get("starting_frequency_thz"),
            result["spectrum_allocation"].get("central_frequency_thz"),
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
        return result

    except Exception as exc:
        logger.error("QoT evaluation failed: %s", exc, exc_info=True)
        return {
            "is_feasible": False,
            "error": str(exc),
        }
