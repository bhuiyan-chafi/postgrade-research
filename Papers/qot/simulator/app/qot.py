import logging
import math
import sys
import types
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple, cast
import numpy as np

from gnpy.core.info import Carrier
from gnpy.core.utils import dbm2watt
from gnpy.tools.json_io import load_equipments_and_configs, network_from_json
from gnpy.tools.worker_utils import (
    add_missing_elements_in_network,
    design_network
)
from gnpy.topology.request import (
    PathRequest,
    compute_constrained_path,
    propagate,
)

from . import db
from .enums import (
    TRANSCEIVER_MODE_POWER_W,
    multiplexer_types,
    span_target_length,
    default_edfa_variety,
    default_fiber_variety,
    fiber_loss_coef,
    f_min as grid_f_min,
    f_max as grid_f_max,
    min_slot_granularity,
    band,
)
logger = logging.getLogger("qot.py")
logging.getLogger("gnpy.topology.request").setLevel(logging.WARNING)

DEVICE_TYPE_CACHE: Dict[str, Tuple[str, str]] = {}
_EQUIPMENT_CACHE: Optional[Dict[str, Any]] = None
_QOT_COMB_CACHE: Dict[
    Tuple[str, Tuple[Tuple[str, ...], Tuple[float, ...]], str, int],
    Optional[Dict[str, Any]],
] = {}

_SKIP_SIZE_TYPES = (
    type,
    types.ModuleType,
    types.FunctionType,
    types.MethodType,
    types.BuiltinFunctionType,
    types.BuiltinMethodType,
    types.WrapperDescriptorType,
    types.MethodDescriptorType,
)
_LEAF_SIZE_TYPES = (str, bytes, bytearray, int, float, bool, type(None))


def deep_size_bytes(obj: Any) -> int:
    seen: set[int] = set()
    slots_cache: Dict[type, Tuple[str, ...]] = {}
    stack: List[Any] = [obj]
    total = 0
    while stack:
        cur = stack.pop()
        oid = id(cur)
        if oid in seen:
            continue
        seen.add(oid)
        if isinstance(cur, _SKIP_SIZE_TYPES):
            continue
        try:
            total += sys.getsizeof(cur)
        except TypeError:
            continue
        if isinstance(cur, _LEAF_SIZE_TYPES) or isinstance(cur, (np.ndarray, np.generic)):
            continue
        if isinstance(cur, dict):
            for k, v in cur.items():
                stack.append(k)
                stack.append(v)
        elif isinstance(cur, (list, tuple, set, frozenset)):
            stack.extend(cur)
        else:
            d = getattr(cur, "__dict__", None)
            if isinstance(d, dict):
                stack.append(d)
            cls = type(cur)
            slot_names = slots_cache.get(cls)
            if slot_names is None:
                names: List[str] = []
                for base in cls.__mro__:
                    slots = base.__dict__.get("__slots__")
                    if not slots:
                        continue
                    if isinstance(slots, str):
                        slots = (slots,)
                    for s in slots:
                        if s not in ("__dict__", "__weakref__"):
                            names.append(s)
                slot_names = tuple(names)
                slots_cache[cls] = slot_names
            for s in slot_names:
                try:
                    stack.append(getattr(cur, s))
                except AttributeError:
                    pass
    return total


def log_lazy_cache_stats(erlang: Optional[Any] = None) -> Dict[str, Dict[str, Any]]:
    prefix = f"[Erlang={erlang}] " if erlang is not None else ""
    caches = (
        ("DEVICE_TYPE_CACHE", DEVICE_TYPE_CACHE),
        ("_QOT_COMB_CACHE", _QOT_COMB_CACHE),
    )
    summary: Dict[str, Dict[str, Any]] = {}
    for name, cache_obj in caches:
        size_bytes = deep_size_bytes(cache_obj)
        entries = len(cache_obj)
        logger.info(
            "%sCache %s: %d entries (%d bytes)",
            prefix,
            name,
            entries,
            size_bytes,
        )
        summary[name] = {
            "entries": entries,
            "bytes": size_bytes,
        }
    from . import gmrsa

    gmrsa_summary = gmrsa.get_gmrsa_cache_summary()
    logger.info(
        "%sCache _GMRSA_CACHE: pairs=%d total_pipes=%d active_pipes=%d idle_pipes=%d active_demands=%d pair_stats=%d (%d bytes)",
        prefix,
        gmrsa_summary["pairs"],
        gmrsa_summary["total_pipes"],
        gmrsa_summary["active_pipes"],
        gmrsa_summary["idle_pipes"],
        gmrsa_summary["active_demands"],
        gmrsa_summary["pair_stats_entries"],
        gmrsa_summary["bytes"],
    )
    summary["_GMRSA_CACHE"] = {
        "entries": gmrsa_summary["total_pipes"],
        **gmrsa_summary,
    }
    return summary


def reset_device_type_cache() -> None:
    global _EQUIPMENT_CACHE
    DEVICE_TYPE_CACHE.clear()
    _QOT_COMB_CACHE.clear()
    _EQUIPMENT_CACHE = None


def _get_terminal_device() -> str:
    from sim_orchestrator.parameters import terminal_device
    return str(terminal_device)


def _load_equipment(eqpt_path: Path) -> Dict[str, Any]:
    global _EQUIPMENT_CACHE
    if _EQUIPMENT_CACHE is None:
        _EQUIPMENT_CACHE = load_equipments_and_configs(eqpt_path, [], [])
    return _EQUIPMENT_CACHE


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

        n_spans = max(1, math.ceil(length / span_target_length))
        span_length = length / n_spans

        current_node = u
        for s_idx in range(1, n_spans + 1):
            fiber_uid = f"Fiber_{u}_{v}_span{s_idx}"
            elements_dict[fiber_uid] = {
                "uid": fiber_uid,
                "type": "Fiber",
                "type_variety": default_fiber_variety,
                "params": {
                    "type_variety": default_fiber_variety,
                    "length": span_length,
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
    network = network_from_json(gnpy_topology, sim_equipment)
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
    return (network, src_trx_uid, dst_trx_uid)


def _route_distance_key(
    path_dict: Dict[str, Any],
) -> Tuple[Tuple[str, ...], Tuple[float, ...]]:
    return (
        tuple(path_dict.get("node_path", [])),
        tuple(float(h.get("length", 0.0)) for h in path_dict.get("hops", [])),
    )


def _build_centered_comb(central_freq_hz: float, spacing: float) -> List[float]:
    freqs: List[float] = []
    f = central_freq_hz
    while f - spacing / 2.0 >= grid_f_min - 1.0:
        freqs.append(f)
        f -= spacing
    freqs.reverse()
    f = central_freq_hz + spacing
    while f + spacing / 2.0 <= grid_f_max + 1.0:
        freqs.append(f)
        f += spacing
    return freqs


def _evaluate_single_path_gnpy(
    alloc: Dict[str, Any],
    path_index: int,
    total_paths: int,
    source: str,
    destination: str,
    bit_rate: float,
    sim_equipment: Dict[str, Any],
    trx_type: str,
    cand_mode: Dict[str, Any],
    cand_spacing: float,
    cand_format: str,
    cand_bit_rate: float,
    cand_baud_rate: float,
    cand_roll_off: float,
    cand_tx_osnr: float,
    cand_min_osnr: float,
    ref_spacing: float,
    si_f_min: float,
    si_f_max: float,
    power_watts: float,
    tx_power_watts: float,
    sys_margin: float,
    log_result: bool = True,
) -> Optional[Tuple[Dict[str, Any], Dict[str, Any]]]:
    alloc_path = alloc["path"]
    starting_index = int(alloc["starting_index"])
    central_freq_hz = float(alloc["central_frequency_hz"])
    cand_m_slots = max(1, int(round(cand_spacing / min_slot_granularity)))
    comb_key = (
        trx_type,
        _route_distance_key(alloc_path),
        cand_format,
        starting_index % cand_m_slots,
    )

    if comb_key in _QOT_COMB_CACHE:
        cached_entry = _QOT_COMB_CACHE[comb_key]
    else:
        path_network, src_trx_uid, dst_trx_uid = _build_designed_gnpy_network(
            path_dict=alloc_path,
            sim_equipment=sim_equipment,
            trx_type=trx_type,
            ref_spacing=ref_spacing,
            si_f_min=si_f_min,
            si_f_max=si_f_max,
            power_watts=power_watts,
            tx_power_watts=tx_power_watts,
        )

        tx_power_mode = cand_mode.get("tx_channel_power_max_dbm")
        carrier_tx_power = dbm2watt(
            float(tx_power_mode)) if tx_power_mode is not None else power_watts
        carrier_penalties = cand_mode.get("penalties") or {}
        equalization_offset = float(
            cand_mode.get("equalization_offset_db", 0.0))
        rx_p_min = cand_mode.get("rx_channel_power_min_dbm")
        rx_p_max = cand_mode.get("rx_channel_power_max_dbm")

        comb_freqs = _build_centered_comb(central_freq_hz, cand_spacing)
        initial_spectrum = {
            fr: Carrier(
                delta_pdb=equalization_offset,
                baud_rate=cand_baud_rate,
                slot_width=cand_spacing,
                roll_off=cand_roll_off,
                tx_osnr=cand_tx_osnr,
                tx_power=carrier_tx_power,
                required_osnr_db_01nm=cand_min_osnr,
                penalties=cast(Any, carrier_penalties),
                rx_channel_power_min_dbm=cast(Any, rx_p_min),
                rx_channel_power_max_dbm=cast(Any, rx_p_max),
                detailed_rx={},
                label=cand_format,
            )
            for fr in comb_freqs
        }

        srv_params = {
            "request_id": f"srv_{source}_{destination}_{int(bit_rate / 1e9)}G_p{path_index}",
            "source": src_trx_uid,
            "destination": dst_trx_uid,
            "trx_type": trx_type,
            "trx_mode": cand_format,
            "format": cand_format,
            "nodes_list": [dst_trx_uid],
            "loose_list": ["STRICT"],
            "spacing": cand_spacing,
            "baud_rate": cand_baud_rate,
            "bit_rate": cand_bit_rate,
            "path_bandwidth": cand_bit_rate,
            "roll_off": cand_roll_off,
            "tx_osnr": cand_tx_osnr,
            "OSNR": cand_min_osnr,
            "equalization_offset_db": equalization_offset,
            "penalties": carrier_penalties,
            "power": power_watts,
            "tx_power": carrier_tx_power,
            "f_min": si_f_min,
            "f_max": si_f_max,
            "effective_freq_slot": None,
        }
        cand_req = PathRequest(**srv_params)
        cast(Any, cand_req).initial_spectrum = initial_spectrum
        path = compute_constrained_path(path_network, cand_req)
        si_out = propagate(path, cand_req, sim_equipment) if path else None

        if not path or si_out is None or len(si_out.frequency) == 0:
            cached_entry = None
        else:
            dst_node = path[-1]
            snr_01nm = getattr(dst_node, "snr_01nm", None)
            snr_array = snr_01nm if snr_01nm is not None else getattr(
                dst_node, "snr", [0.0])
            osnr_01nm = getattr(dst_node, "osnr_ase_01nm", None)
            osnr_array = osnr_01nm if osnr_01nm is not None else [0.0]
            cd_arr = getattr(dst_node, "chromatic_dispersion", None)
            pmd_arr = getattr(dst_node, "pmd", None)
            lat_arr = getattr(dst_node, "latency", None)
            raw_penalty = getattr(dst_node, "total_penalty", None)
            pen_arr = raw_penalty if hasattr(raw_penalty, "__len__") else None
            freqs = [float(f) for f in si_out.frequency]
            cached_entry = {
                "freqs": freqs,
                "channels": [
                    (
                        float(snr_array[i]) if i < len(
                            snr_array) else float(snr_array[0]),
                        float(osnr_array[i]) if i < len(
                            osnr_array) else float(osnr_array[0]),
                        float(cd_arr[i]) if cd_arr is not None else 0.0,
                        float(pmd_arr[i]) if pmd_arr is not None else 0.0,
                        float(lat_arr[i]) if lat_arr is not None else 0.0,
                        float(pen_arr[i]) if pen_arr is not None else 0.0,
                    )
                    for i in range(len(freqs))
                ],
                "propagated_nch": len(snr_array) if hasattr(snr_array, "__len__") else 1,
                "path_elements_count": len(path),
                "path_sequence": [
                    f"{el.__class__.__name__}({getattr(el, 'uid', '')})" for el in path
                ],
                "blocked": bool(getattr(cand_req, "blocking_reason", None)),
            }
        _QOT_COMB_CACHE[comb_key] = cached_entry

    if cached_entry is None:
        required_gsnr = round(
            float(cand_mode.get("OSNR", 0.0)) + float(sys_margin), 2)
        if log_result:
            logger.info(
                "mode : %s, path : %d/%d, computed_gsnr : %s, required_gsnr : %s",
                cand_format,
                path_index,
                total_paths,
                None,
                required_gsnr,
            )
        return None

    freqs = cached_entry["freqs"]
    ch_idx = min(
        range(len(freqs)),
        key=lambda i: abs(freqs[i] - central_freq_hz),
    )
    (
        path_gsnr_01nm,
        path_osnr_01nm,
        path_cd,
        path_pmd,
        path_latency,
        ch_penalty,
    ) = cached_entry["channels"][ch_idx]
    propagated_nch = cached_entry["propagated_nch"]
    required_threshold = cand_min_osnr + sys_margin
    path_margin = path_gsnr_01nm - (required_threshold + ch_penalty)
    path_is_feasible = (
        not math.isinf(ch_penalty)
        and path_margin >= 0.0
        and not cached_entry["blocked"]
    )
    path_trace = cached_entry["path_sequence"]

    starting_frequency_thz = alloc["starting_frequency_thz"]
    central_frequency_thz = alloc["central_frequency_thz"]

    pq_dict = {
        "path_index": path_index,
        "path_id": alloc_path.get("path_id"),
        "node_path": list(alloc_path.get("node_path", [])),
        "is_feasible": path_is_feasible,
        "starting_index": starting_index,
        "starting_frequency_thz": starting_frequency_thz,
        "central_frequency_thz": central_frequency_thz,
        "final_gsnr_01nm_db": round(path_gsnr_01nm, 2),
        "final_osnr_ase_01nm_db": round(path_osnr_01nm, 2),
        "snr_margin_db": round(path_margin, 2),
        "chromatic_dispersion_ps_per_nm": round(path_cd, 2),
        "pmd_ps": round(path_pmd, 2),
        "latency_ms": round(path_latency, 3),
        "path_elements_count": cached_entry["path_elements_count"],
        "path_sequence": list(path_trace),
    }
    mode_meta = {
        "format": cand_format,
        "bit_rate": cand_bit_rate,
        "baud_rate": cand_baud_rate,
        "roll_off": cand_roll_off,
        "min_osnr": cand_min_osnr,
        "propagated_nch": propagated_nch,
        "power_max_w": float(
            TRANSCEIVER_MODE_POWER_W.get(trx_type, {}).get(cand_format, 0.0)
        ),
    }

    if log_result:
        logger.info(
            "Mode [%s] Path[%d/%d]: starting_index=%s, starting_freq=%s THz, central_freq=%s THz, "
            "GSNR=%.2f dB, Required=%.2f dB, feasible=%s",
            cand_format,
            path_index,
            total_paths,
            starting_index,
            f"{starting_frequency_thz:.4f}" if starting_frequency_thz is not None else "N/A",
            f"{central_frequency_thz:.4f}" if central_frequency_thz is not None else "N/A",
            path_gsnr_01nm,
            required_threshold,
            path_is_feasible,
        )
    return pq_dict, mode_meta


def probe_qot_on_node_candidates_for_mode(
    node_candidates: List[Dict[str, Any]],
    source: str,
    destination: str,
    bit_rate: float,
    sim_equipment: Dict[str, Any],
    trx_type: str,
    cand_mode: Dict[str, Any],
    cand_spacing: float,
    cand_m_slots: int,
    cand_format: str,
    cand_bit_rate: float,
    cand_baud_rate: float,
    cand_roll_off: float,
    cand_tx_osnr: float,
    cand_min_osnr: float,
    ref_spacing: float,
    si_f_min: float,
    si_f_max: float,
    power_watts: float,
    tx_power_watts: float,
    sys_margin: float,
) -> Iterator[Dict[str, Any]]:
    """Lazily probe distance-sorted node candidates for a single operational mode,
    yielding each QoT-feasible candidate and stopping strictly at the first failure."""
    total_candidates = len(node_candidates)
    req_gsnr = round(cand_min_osnr + sys_margin, 2)
    central_freq_hz = (
        grid_f_min + (cand_m_slots / 2.0) * min_slot_granularity
    )

    for idx, cand in enumerate(node_candidates, start=1):
        node_path = cand.get("node_path", [])
        if not node_path:
            continue

        probe_alloc = {
            "path": cand,
            "starting_index": 0,
            "starting_frequency_hz": grid_f_min,
            "central_frequency_hz": central_freq_hz,
            "starting_frequency_thz": round(grid_f_min / 1e12, 4),
            "central_frequency_thz": round(central_freq_hz / 1e12, 4),
        }
        eval_res = _evaluate_single_path_gnpy(
            alloc=probe_alloc,
            path_index=1,
            total_paths=1,
            source=source,
            destination=destination,
            bit_rate=bit_rate,
            sim_equipment=sim_equipment,
            trx_type=trx_type,
            cand_mode=cand_mode,
            cand_spacing=cand_spacing,
            cand_format=cand_format,
            cand_bit_rate=cand_bit_rate,
            cand_baud_rate=cand_baud_rate,
            cand_roll_off=cand_roll_off,
            cand_tx_osnr=cand_tx_osnr,
            cand_min_osnr=cand_min_osnr,
            ref_spacing=ref_spacing,
            si_f_min=si_f_min,
            si_f_max=si_f_max,
            power_watts=power_watts,
            tx_power_watts=tx_power_watts,
            sys_margin=sys_margin,
            log_result=False,
        )
        if eval_res is not None:
            pq, _ = eval_res
            last_gsnr = pq["final_gsnr_01nm_db"]
            if pq["is_feasible"]:
                logger.info(
                    "Probe-QoT Candidate[%d/%d] (%s, %gG): GSNR=%.2f dB (Req=%.2f dB) | slots=%d",
                    cand.get("path_id", idx),
                    total_candidates,
                    cand_format,
                    cand_bit_rate / 1e9,
                    last_gsnr,
                    req_gsnr,
                    cand_m_slots,
                )
                yield cand
                continue
            gsnr_str = f"{last_gsnr:.2f} dB"
        else:
            gsnr_str = "N/A"

        logger.info(
            "QoT probe stopped at Candidate[%d/%d] (%s, %.1f km) for mode [%s]: GSNR=%s < Req=%.2f dB; skipping %d remaining longer candidate(s).",
            cand.get("path_id", idx),
            total_candidates,
            " -> ".join(node_path),
            cand.get("total_length", 0.0),
            cand_format,
            gsnr_str,
            req_gsnr,
            total_candidates - idx,
        )
        return


def quality_of_transmission(
    node_candidates: List[Dict[str, Any]],
    spectrum_checker: Callable[..., Optional[Dict[str, Any]]],
    slot_stager: Callable[[Dict[str, Any], int, int, Dict[str, int]], None],
    bit_rate: float = 0e9,
) -> Dict[str, Any]:
    if not node_candidates or bit_rate <= 0:
        return {
            "is_feasible": False,
            "blocking_reason": "qot",
            "error": "No candidate paths or invalid bit rate.",
        }

    first_node_path = node_candidates[0].get("node_path", [])
    source = first_node_path[0]
    destination = first_node_path[-1]

    logger.info(
        "Evaluating QoT for %s -> %s for %gGbps",
        source,
        destination,
        bit_rate / 1e9,
    )
    eqpt_path = get_eqpt_config_path()

    try:
        sim_equipment = _load_equipment(eqpt_path)
        trx_type = _get_terminal_device()
        if trx_type not in sim_equipment["Transceiver"]:
            raise ValueError(
                f"Transceiver model '{trx_type}' not found in eqpt_config.json.")

        modes = [
            m
            for m in sim_equipment["Transceiver"][trx_type].mode
            if float(m.get("bit_rate", 0)) <= bit_rate
        ]
        if not modes:
            return {
                "is_feasible": False,
                "blocking_reason": "qot",
                "error": f"No transceiver operational mode supports bit rate <= {bit_rate / 1e9:g} Gbps.",
            }

        # candidate modes: highest bit_rate first, then most spectrally efficient (lowest baud_rate)
        active_modes = sorted(
            modes,
            key=lambda m: (-float(m.get("bit_rate", 0)),
                           float(m.get("baud_rate", 0)), float(m.get("OSNR", 0))),
        )

        # Reference parameters from eqpt_config.json -> "SI" block
        si_default = sim_equipment["SI"]["default"]
        ref_spacing = float(si_default.spacing)
        si_f_min = float(si_default.f_min)
        si_f_max = float(si_default.f_max)
        power_watts = dbm2watt(si_default.power_dbm)
        tx_power_watts = dbm2watt(
            si_default.tx_power_dbm if si_default.tx_power_dbm is not None else si_default.power_dbm
        )
        sys_margin = si_default.sys_margins

        skipped_for_spectrum = 0
        skipped_for_qot = 0

        for cand_mode in active_modes:
            cand_spacing = calculate_mode_spacing(
                cand_mode,
                min_commercial_spacing=ref_spacing,
            )
            cand_m_slots = max(
                1, int(round(cand_spacing / min_slot_granularity))
            )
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

            runtime_paths: List[Dict[str, Any]] = []
            paths_qot: List[Dict[str, Any]] = []
            staged_bitmaps: Dict[str, int] = {}
            last_mode_meta: Optional[Dict[str, Any]] = None
            mode_qot_feasible_count = 0

            for cand in probe_qot_on_node_candidates_for_mode(
                node_candidates=node_candidates,
                source=source,
                destination=destination,
                bit_rate=bit_rate,
                sim_equipment=sim_equipment,
                trx_type=trx_type,
                cand_mode=cand_mode,
                cand_spacing=cand_spacing,
                cand_m_slots=cand_m_slots,
                cand_format=cand_format,
                cand_bit_rate=cand_bit_rate,
                cand_baud_rate=cand_baud_rate,
                cand_roll_off=cand_roll_off,
                cand_tx_osnr=cand_tx_osnr,
                cand_min_osnr=cand_min_osnr,
                ref_spacing=ref_spacing,
                si_f_min=si_f_min,
                si_f_max=si_f_max,
                power_watts=power_watts,
                tx_power_watts=tx_power_watts,
                sys_margin=sys_margin,
            ):
                mode_qot_feasible_count += 1
                min_start = 0

                while len(runtime_paths) < cand_required_transceivers:
                    resolved = spectrum_checker(
                        node_path=cand["node_path"],
                        required_slots=cand_m_slots,
                        path_id=cand["path_id"],
                        staged_bitmaps=staged_bitmaps,
                        min_starting_index=min_start,
                    )
                    if resolved is None:
                        break

                    s = int(resolved["starting_index"])
                    starting_freq_hz = grid_f_min + s * min_slot_granularity
                    central_freq_hz = (
                        grid_f_min + (s + cand_m_slots / 2.0) * min_slot_granularity
                    )
                    cand_alloc = {
                        "path": resolved,
                        "starting_index": s,
                        "starting_frequency_hz": starting_freq_hz,
                        "central_frequency_hz": central_freq_hz,
                        "starting_frequency_thz": round(starting_freq_hz / 1e12, 4),
                        "central_frequency_thz": round(central_freq_hz / 1e12, 4),
                    }
                    eval_res = _evaluate_single_path_gnpy(
                        alloc=cand_alloc,
                        path_index=len(runtime_paths) + 1,
                        total_paths=cand_required_transceivers,
                        source=source,
                        destination=destination,
                        bit_rate=bit_rate,
                        sim_equipment=sim_equipment,
                        trx_type=trx_type,
                        cand_mode=cand_mode,
                        cand_spacing=cand_spacing,
                        cand_format=cand_format,
                        cand_bit_rate=cand_bit_rate,
                        cand_baud_rate=cand_baud_rate,
                        cand_roll_off=cand_roll_off,
                        cand_tx_osnr=cand_tx_osnr,
                        cand_min_osnr=cand_min_osnr,
                        ref_spacing=ref_spacing,
                        si_f_min=si_f_min,
                        si_f_max=si_f_max,
                        power_watts=power_watts,
                        tx_power_watts=tx_power_watts,
                        sys_margin=sys_margin,
                        log_result=True,
                    )
                    if eval_res is None:
                        min_start = s + 1
                        continue

                    pq, mode_meta = eval_res
                    last_mode_meta = mode_meta
                    if not pq["is_feasible"]:
                        min_start = s + 1
                        continue

                    slot_stager(resolved, s, cand_m_slots, staged_bitmaps)
                    paths_qot.append(pq)
                    runtime_paths.append(resolved)
                    min_start = 0

                if len(runtime_paths) == cand_required_transceivers:
                    break

            if (
                len(runtime_paths) == cand_required_transceivers
                and last_mode_meta is not None
            ):
                selected_format = last_mode_meta["format"]
                selected_bitrate = last_mode_meta["bit_rate"]
                selected_baud_rate = last_mode_meta["baud_rate"]
                selected_roll_off = last_mode_meta["roll_off"]
                selected_min_osnr = last_mode_meta["min_osnr"]
                propagated_nch = last_mode_meta["propagated_nch"]
                resolved_paths = runtime_paths
                required_transceivers = cand_required_transceivers
                module_power_w = round(float(last_mode_meta.get("power_max_w", 0.0)), 2)
                pluggable_count = 2 * required_transceivers
                lightpath_power_w = round(pluggable_count * module_power_w, 2)
                signal_bw = selected_baud_rate * (1.0 + selected_roll_off)
                m_slots = cand_m_slots
                effective_spacing_ghz = cand_spacing / 1e9
                required_threshold = selected_min_osnr + sys_margin

                final_gsnr_01nm = min(pr["final_gsnr_01nm_db"] for pr in paths_qot)
                final_osnr_01nm = min(pr["final_osnr_ase_01nm_db"] for pr in paths_qot)
                snr_margin = min(pr["snr_margin_db"] for pr in paths_qot)
                chromatic_dispersion = max(
                    pr["chromatic_dispersion_ps_per_nm"] for pr in paths_qot)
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
                        "required_gsnr_threshold_db": round(required_threshold, 2),
                        "module_power_w": module_power_w,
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
                        "pluggable_count": pluggable_count,
                        "lightpath_power_w": lightpath_power_w,
                        "chromatic_dispersion_ps_per_nm": round(chromatic_dispersion, 2),
                        "pmd_ps": round(pmd, 2),
                        "latency_ms": round(latency, 3),
                    },
                    "paths_qot": paths_qot,
                    "path_elements_count": first_pq["path_elements_count"],
                    "path_sequence": first_pq["path_sequence"],
                    "_resolved_paths": resolved_paths,
                }
                logger.info(
                    "Selected Mode: %s (%.1f Gbaud, %.1f Gbps, bw=%.2f GHz, M=%d slots / %.1f GHz), feasible=%s",
                    mode_result["selected_mode"]["format"],
                    mode_result["selected_mode"]["baud_rate_gbaud"],
                    mode_result["selected_mode"]["achieved_bit_rate_gbps"],
                    mode_result["selected_mode"]["signal_bandwidth_ghz"],
                    mode_result["spectrum_allocation"]["m_slots"],
                    mode_result["spectrum_allocation"]["total_channel_width_ghz"],
                    mode_result["is_feasible"],
                )
                logger.info(
                    "Results: OSNR=%.2f dB, GSNR=%.2f dB (Req=%.2f dB, Margin=%+.2f dB), Trx=%d, Plugs=%d, Power=%.2f W | CD=%.1f ps/nm, PMD=%.2f ps, Latency=%.3f ms",
                    mode_result["metrics"]["final_osnr_ase_01nm_db"],
                    mode_result["metrics"]["final_gsnr_01nm_db"],
                    mode_result["selected_mode"]["required_gsnr_threshold_db"],
                    mode_result["metrics"]["snr_margin_db"],
                    mode_result["metrics"]["required_transceivers"],
                    mode_result["metrics"]["pluggable_count"],
                    mode_result["metrics"]["lightpath_power_w"],
                    mode_result["metrics"]["chromatic_dispersion_ps_per_nm"],
                    mode_result["metrics"]["pmd_ps"],
                    mode_result["metrics"]["latency_ms"],
                )
                return mode_result

            if mode_qot_feasible_count > 0:
                skipped_for_spectrum += 1
                logger.info(
                    "Mode [%s] spectrum-insufficient (%d/%d sub-channels placed across %d QoT-feasible path(s)); trying fallback mode if available.",
                    cand_format,
                    len(runtime_paths),
                    cand_required_transceivers,
                    mode_qot_feasible_count,
                )
            else:
                skipped_for_qot += 1

        if skipped_for_spectrum > 0:
            return {
                "is_feasible": False,
                "blocking_reason": "spectrum",
                "error": "No contiguous spectrum slots available for any QoT-feasible transceiver mode.",
            }
        return {
            "is_feasible": False,
            "blocking_reason": "qot",
            "error": "No feasible transceiver mode satisfies transmission requirements.",
        }

    except Exception as exc:
        logger.error("QoT evaluation failed: %s", exc, exc_info=True)
        return {
            "is_feasible": False,
            "error": str(exc),
        }


def evaluate_big_pipe_segment_qot(
    node_candidates: List[Dict[str, Any]],
    spectrum_checker: Callable[..., Optional[Dict[str, Any]]],
    slot_stager: Callable[[Dict[str, Any], int, int, Dict[str, int]], None],
    requested_bit_rate: float,
    eligible_capacities_gbps: List[Any],
    staged_bitmaps: Optional[Dict[str, int]] = None,
) -> Dict[str, Any]:
    """Check-only single-carrier big-pipe probe reusing matrix reduction + lazy QoT.

    Stages slots into caller's temporary staged_bitmaps on success with zero DB or
    link_hash_map mutation. Iterates eligible_capacities_gbps highest-first.
    """
    if not node_candidates or requested_bit_rate <= 0 or not eligible_capacities_gbps:
        return {
            "is_feasible": False,
            "blocking_reason": "qot",
            "error": "No candidate paths or eligible pipe capacities.",
        }

    local_staged = staged_bitmaps if staged_bitmaps is not None else {}
    first_node_path = node_candidates[0].get("node_path", [])
    source = first_node_path[0]
    destination = first_node_path[-1]

    req_gbps = float(requested_bit_rate) / 1e9
    ordered_caps = sorted(
        {
            round(float(cap), 6)
            for cap in eligible_capacities_gbps
            if float(cap) * 1e9 + 1e-3 >= requested_bit_rate
        },
        reverse=True,
    )
    if not ordered_caps:
        return {
            "is_feasible": False,
            "blocking_reason": "qot",
            "error": f"No eligible pipe capacity >= {req_gbps:g} Gbps.",
        }

    logger.info(
        "Evaluating big-pipe segment QoT for %s -> %s (client=%gG, caps=%s)",
        source,
        destination,
        req_gbps,
        ordered_caps,
    )
    eqpt_path = get_eqpt_config_path()

    try:
        sim_equipment = _load_equipment(eqpt_path)
        trx_type = _get_terminal_device()
        if trx_type not in sim_equipment["Transceiver"]:
            raise ValueError(
                f"Transceiver model '{trx_type}' not found in eqpt_config.json."
            )

        si_default = sim_equipment["SI"]["default"]
        ref_spacing = float(si_default.spacing)
        si_f_min = float(si_default.f_min)
        si_f_max = float(si_default.f_max)
        power_watts = dbm2watt(si_default.power_dbm)
        tx_power_watts = dbm2watt(
            si_default.tx_power_dbm if si_default.tx_power_dbm is not None else si_default.power_dbm
        )
        sys_margin = si_default.sys_margins

        all_modes = sim_equipment["Transceiver"][trx_type].mode
        skipped_for_spectrum = 0
        skipped_for_qot = 0

        for cap_gbps in ordered_caps:
            cap_hz = float(cap_gbps) * 1e9
            matching_modes = sorted(
                (
                    m
                    for m in all_modes
                    if abs(float(m.get("bit_rate", 0.0)) - cap_hz) <= 1e3
                ),
                key=lambda m: (float(m.get("baud_rate", 0.0)), float(m.get("OSNR", 0.0))),
            )
            if not matching_modes:
                skipped_for_qot += 1
                continue

            for cand_mode in matching_modes:
                cand_spacing = calculate_mode_spacing(
                    cand_mode,
                    min_commercial_spacing=ref_spacing,
                )
                cand_m_slots = max(
                    1, int(round(cand_spacing / min_slot_granularity))
                )
                cand_format = cand_mode.get("format", "unknown")
                cand_bit_rate = float(cand_mode.get("bit_rate", cap_hz))
                cand_baud_rate = float(
                    cand_mode.get("baud_rate", si_default.baud_rate)
                )
                cand_roll_off = float(
                    cand_mode.get("roll_off", si_default.roll_off)
                )
                cand_tx_osnr = float(
                    cand_mode.get("tx_osnr", si_default.tx_osnr)
                )
                cand_min_osnr = float(cand_mode.get("OSNR", 0.0))
                mode_qot_feasible_count = 0

                for cand in probe_qot_on_node_candidates_for_mode(
                    node_candidates=node_candidates,
                    source=source,
                    destination=destination,
                    bit_rate=cap_hz,
                    sim_equipment=sim_equipment,
                    trx_type=trx_type,
                    cand_mode=cand_mode,
                    cand_spacing=cand_spacing,
                    cand_m_slots=cand_m_slots,
                    cand_format=cand_format,
                    cand_bit_rate=cand_bit_rate,
                    cand_baud_rate=cand_baud_rate,
                    cand_roll_off=cand_roll_off,
                    cand_tx_osnr=cand_tx_osnr,
                    cand_min_osnr=cand_min_osnr,
                    ref_spacing=ref_spacing,
                    si_f_min=si_f_min,
                    si_f_max=si_f_max,
                    power_watts=power_watts,
                    tx_power_watts=tx_power_watts,
                    sys_margin=sys_margin,
                ):
                    mode_qot_feasible_count += 1
                    min_start = 0

                    while True:
                        resolved = spectrum_checker(
                            node_path=cand["node_path"],
                            required_slots=cand_m_slots,
                            path_id=cand["path_id"],
                            staged_bitmaps=local_staged,
                            min_starting_index=min_start,
                        )
                        if resolved is None:
                            break

                        s = int(resolved["starting_index"])
                        starting_freq_hz = grid_f_min + s * min_slot_granularity
                        central_freq_hz = (
                            grid_f_min + (s + cand_m_slots / 2.0) * min_slot_granularity
                        )
                        cand_alloc = {
                            "path": resolved,
                            "starting_index": s,
                            "starting_frequency_hz": starting_freq_hz,
                            "central_frequency_hz": central_freq_hz,
                            "starting_frequency_thz": round(starting_freq_hz / 1e12, 4),
                            "central_frequency_thz": round(central_freq_hz / 1e12, 4),
                        }
                        eval_res = _evaluate_single_path_gnpy(
                            alloc=cand_alloc,
                            path_index=1,
                            total_paths=1,
                            source=source,
                            destination=destination,
                            bit_rate=cap_hz,
                            sim_equipment=sim_equipment,
                            trx_type=trx_type,
                            cand_mode=cand_mode,
                            cand_spacing=cand_spacing,
                            cand_format=cand_format,
                            cand_bit_rate=cand_bit_rate,
                            cand_baud_rate=cand_baud_rate,
                            cand_roll_off=cand_roll_off,
                            cand_tx_osnr=cand_tx_osnr,
                            cand_min_osnr=cand_min_osnr,
                            ref_spacing=ref_spacing,
                            si_f_min=si_f_min,
                            si_f_max=si_f_max,
                            power_watts=power_watts,
                            tx_power_watts=tx_power_watts,
                            sys_margin=sys_margin,
                            log_result=True,
                        )
                        if eval_res is None:
                            min_start = s + 1
                            continue

                        pq, mode_meta = eval_res
                        if not pq["is_feasible"]:
                            min_start = s + 1
                            continue

                        slot_stager(resolved, s, cand_m_slots, local_staged)
                        selected_format = mode_meta["format"]
                        selected_bitrate = mode_meta["bit_rate"]
                        selected_baud_rate = mode_meta["baud_rate"]
                        selected_roll_off = mode_meta["roll_off"]
                        selected_min_osnr = mode_meta["min_osnr"]
                        propagated_nch = mode_meta["propagated_nch"]
                        module_power_w = round(float(mode_meta.get("power_max_w", 0.0)), 2)
                        pluggable_count = 2
                        lightpath_power_w = round(pluggable_count * module_power_w, 2)
                        signal_bw = selected_baud_rate * (1.0 + selected_roll_off)
                        effective_spacing_ghz = cand_spacing / 1e9
                        required_threshold = selected_min_osnr + sys_margin

                        mode_result: Dict[str, Any] = {
                            "is_feasible": True,
                            "pipe_capacity_gbps": round(float(cap_gbps), 2),
                            "requested_bit_rate_gbps": round(float(cap_gbps), 2),
                            "client_requested_bit_rate_gbps": round(req_gbps, 2),
                            "source": source,
                            "destination": destination,
                            "selected_mode": {
                                "format": selected_format,
                                "achieved_bit_rate_hz": selected_bitrate,
                                "achieved_bit_rate_gbps": round(selected_bitrate / 1e9, 2),
                                "baud_rate_gbaud": round(selected_baud_rate / 1e9, 2),
                                "signal_bandwidth_ghz": round(signal_bw / 1e9, 2),
                                "min_required_osnr_db": round(selected_min_osnr, 2),
                                "system_margin_db": round(sys_margin, 2),
                                "required_gsnr_threshold_db": round(required_threshold, 2),
                                "module_power_w": module_power_w,
                            },
                            "spectrum_allocation": {
                                "optical_band": band.upper(),
                                "slot_granularity_ghz": round(min_slot_granularity / 1e9, 2),
                                "m_slots": cand_m_slots,
                                "total_channel_width_ghz": round(effective_spacing_ghz, 2),
                                "propagation_spacing_ghz": round(cand_spacing / 1e9, 2),
                                "propagated_channels": propagated_nch,
                                "starting_index": pq["starting_index"],
                                "starting_frequency_thz": pq["starting_frequency_thz"],
                                "central_frequency_thz": pq["central_frequency_thz"],
                            },
                            "metrics": {
                                "final_gsnr_01nm_db": round(pq["final_gsnr_01nm_db"], 2),
                                "final_osnr_ase_01nm_db": round(pq["final_osnr_ase_01nm_db"], 2),
                                "snr_margin_db": round(pq["snr_margin_db"], 2),
                                "required_transceivers": 1,
                                "pluggable_count": pluggable_count,
                                "lightpath_power_w": lightpath_power_w,
                                "chromatic_dispersion_ps_per_nm": round(pq["chromatic_dispersion_ps_per_nm"], 2),
                                "pmd_ps": round(pq["pmd_ps"], 2),
                                "latency_ms": round(pq["latency_ms"], 3),
                            },
                            "paths_qot": [pq],
                            "path_elements_count": pq["path_elements_count"],
                            "path_sequence": pq["path_sequence"],
                            "_resolved_paths": [resolved],
                        }
                        logger.info(
                            "Big-pipe segment feasible: %s->%s cap=%gG mode=%s start=%d slots=%d power_w=%.2f",
                            source,
                            destination,
                            cap_gbps,
                            selected_format,
                            pq["starting_index"],
                            cand_m_slots,
                            lightpath_power_w,
                        )
                        return mode_result

                if mode_qot_feasible_count > 0:
                    skipped_for_spectrum += 1
                else:
                    skipped_for_qot += 1

        if skipped_for_spectrum > 0:
            return {
                "is_feasible": False,
                "blocking_reason": "spectrum",
                "error": "No contiguous spectrum slots available for any QoT-feasible big-pipe mode.",
            }
        return {
            "is_feasible": False,
            "blocking_reason": "qot",
            "error": "No single-carrier big-pipe mode satisfies QoT requirements.",
        }

    except Exception as exc:
        logger.error("Big-pipe segment QoT evaluation failed: %s", exc, exc_info=True)
        return {
            "is_feasible": False,
            "error": str(exc),
        }
