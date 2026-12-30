import collections
import json
import logging
import uuid
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple, Union

from sim_orchestrator import parameters

from .qot import deep_size_bytes, get_eqpt_config_path

logger = logging.getLogger("gmrsa.py")

# Unified in-memory GMRSA state
_GMRSA_CACHE: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
_GMRSA_PIPES_BY_UUID: Dict[str, Dict[str, Any]] = {}
_GMRSA_DEMANDS: Dict[str, Dict[str, Any]] = {}
_GMRSA_PAIR_STATS: Dict[Tuple[str, str], Dict[str, Any]] = {}
_GMRSA_FALLBACK_CHANNELS: Dict[str, Dict[str, Any]] = {}

# Cache for supported transceiver mode bitrates keyed by (eqpt_path, mtime_ns, trx_type)
_SUPPORTED_BITRATES_CACHE: Dict[Tuple[str, int, str], List[float]] = {}


def _format_capacity(cap_gbps: float) -> Union[int, float]:
    rounded = round(float(cap_gbps), 6)
    return int(rounded) if rounded.is_integer() else rounded


def _get_idle_hold_off_setting() -> float:
    return max(0.0, float(getattr(parameters, "idle_hold_off", 10.0)))


def _get_cold_pair_threshold_setting() -> float:
    default_thresh = float(getattr(parameters, "initial_holding_time", 60.0)) / 2.0
    return max(0.0, float(getattr(parameters, "cold_pair_threshold", default_thresh)))


def pair_key(u: str, v: str) -> Tuple[str, str]:
    """Return canonical sorted undirected node-pair tuple."""
    src = str(u).strip()
    dst = str(v).strip()
    if not src or not dst:
        raise ValueError("Node names for pair_key must be non-empty.")
    if src == dst:
        raise ValueError(f"Self-loop pair_key is not allowed: '{src}'.")
    return (src, dst) if src <= dst else (dst, src)


def get_supported_transceiver_bitrates_gbps(
    eqpt_path: Optional[Path] = None,
    terminal_device: Optional[str] = None,
) -> List[float]:
    """Read and cache supported operational-mode bitrates (Gbps) for terminal_device."""
    trx_type = str(
        terminal_device
        if terminal_device is not None
        else getattr(parameters, "terminal_device", "")
    ).strip()
    if not trx_type:
        raise ValueError("terminal_device must be configured in parameters.py.")

    resolved_path = Path(eqpt_path) if eqpt_path is not None else get_eqpt_config_path()
    stat = resolved_path.stat()
    cache_key = (str(resolved_path.resolve()), stat.st_mtime_ns, trx_type)
    cached = _SUPPORTED_BITRATES_CACHE.get(cache_key)
    if cached is not None:
        return list(cached)

    with open(resolved_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    transceivers = data.get("Transceiver", [])
    matched_entry: Optional[Dict[str, Any]] = None
    for entry in transceivers:
        if entry.get("type_variety") == trx_type:
            matched_entry = entry
            break

    if matched_entry is None:
        raise ValueError(
            f"Transceiver model '{trx_type}' not found in {resolved_path}."
        )

    bitrates_set: set[float] = set()
    for mode in matched_entry.get("mode", []):
        raw_br = float(mode.get("bit_rate", 0.0))
        if raw_br <= 0.0:
            continue
        br_gbps = raw_br / 1e9 if raw_br >= 1e6 else raw_br
        bitrates_set.add(round(br_gbps, 6))

    supported = sorted(bitrates_set)
    _SUPPORTED_BITRATES_CACHE[cache_key] = supported
    return list(supported)


def get_eligible_pipe_capacities(
    requested_bitrate_gbps: float,
    supported_mode_bitrates_gbps: Optional[Iterable[float]] = None,
) -> List[Union[int, float]]:
    """Intersect configured grooming_pipe_capacities with supported modes, >= requested, descending."""
    req = round(float(requested_bitrate_gbps), 6)
    if req <= 0.0:
        raise ValueError(f"requested_bitrate_gbps must be > 0, got {requested_bitrate_gbps}.")

    configured_raw = getattr(parameters, "grooming_pipe_capacities", [])
    configured = {
        round(float(c), 6)
        for c in configured_raw
        if float(c) > 0.0
    }
    supported_raw = (
        supported_mode_bitrates_gbps
        if supported_mode_bitrates_gbps is not None
        else get_supported_transceiver_bitrates_gbps()
    )
    supported = {
        round(float(c), 6)
        for c in supported_raw
        if float(c) > 0.0
    }

    eligible = sorted(
        (cap for cap in (configured & supported) if cap >= req),
        reverse=True,
    )
    return [_format_capacity(cap) for cap in eligible]


def record_pair_arrival(u: str, v: str, virtual_time: float = 0.0) -> Dict[str, Any]:
    """Update exact running-mean arrival stats for undirected pair (u, v)."""
    key = pair_key(u, v)
    vt = float(virtual_time)
    stats = _GMRSA_PAIR_STATS.get(key)
    if stats is None:
        stats = {
            "first_arrival": vt,
            "last_arrival": vt,
            "count": 1,
        }
        _GMRSA_PAIR_STATS[key] = stats
    else:
        if vt < stats["first_arrival"]:
            stats["first_arrival"] = vt
        if vt > stats["last_arrival"]:
            stats["last_arrival"] = vt
        stats["count"] += 1
    return dict(stats)


def get_pair_mean_gap(u: str, v: str) -> float:
    """Return exact running-mean inter-arrival gap in virtual seconds (seeded before 2nd arrival)."""
    key = pair_key(u, v)
    seed = _get_idle_hold_off_setting()
    stats = _GMRSA_PAIR_STATS.get(key)
    if stats is None or int(stats["count"]) < 2:
        return seed
    span = float(stats["last_arrival"]) - float(stats["first_arrival"])
    return max(0.0, span / (int(stats["count"]) - 1))


def is_cold_pair(u: str, v: str) -> bool:
    """Return True if undirected pair (u, v) exceeds Little's Law cold_pair_threshold."""
    return get_pair_mean_gap(u, v) > _get_cold_pair_threshold_setting()


def compute_hold_off(u: str, v: str) -> float:
    """Compute idle hold-off duration (virtual seconds) for undirected pair (u, v)."""
    mode = str(getattr(parameters, "hold_off_mode", "adaptive")).strip().lower()
    idle_hold = _get_idle_hold_off_setting()
    cold_thresh = _get_cold_pair_threshold_setting()

    if mode == "none":
        return 0.0
    if mode == "fixed":
        return round(min(idle_hold, cold_thresh), 6)
    if mode == "adaptive":
        mean_gap = get_pair_mean_gap(u, v)
        if mean_gap > cold_thresh:
            return 0.0
        return round(mean_gap, 6)
    raise ValueError(
        f"Unsupported hold_off_mode '{mode}'; expected 'none', 'fixed', or 'adaptive'."
    )


def select_best_fit_pipe(u: str, v: str, bitrate_gbps: float) -> Optional[Dict[str, Any]]:
    """Select the qualifying pipe with smallest remaining_capacity >= bitrate_gbps (active before idle)."""
    req = round(float(bitrate_gbps), 6)
    if req <= 0.0:
        return None
    key = pair_key(u, v)
    pipes = _GMRSA_CACHE.get(key)
    if not pipes:
        return None

    best_pipe: Optional[Dict[str, Any]] = None
    best_sort_key: Optional[Tuple[float, int, int]] = None
    for idx, pipe in enumerate(pipes):
        status = pipe.get("status")
        if status not in ("active", "idle"):
            continue
        rem = round(float(pipe.get("remaining_capacity_gbps", 0.0)), 6)
        if rem < req:
            continue
        sort_key = (rem, 0 if status == "active" else 1, idx)
        if best_sort_key is None or sort_key < best_sort_key:
            best_sort_key = sort_key
            best_pipe = pipe
    return best_pipe


def find_single_hop_pipe(src: str, dst: str, bitrate_gbps: float) -> Optional[Dict[str, Any]]:
    """Step 1: Look up a direct single-hop Best-Fit pipe on undirected pair (src, dst)."""
    return select_best_fit_pipe(src, dst, bitrate_gbps)


def find_multi_hop_pipes(
    src: str,
    dst: str,
    bitrate_gbps: float,
    max_logical_hops: int,
) -> Optional[List[Dict[str, Any]]]:
    """Step 2: BFS over qualifying Best-Fit virtual pipes bounded by max_logical_hops (>= 2)."""
    s = str(src).strip()
    t = str(dst).strip()
    if not s or not t or s == t:
        return None
    if float(bitrate_gbps) <= 0.0 or int(max_logical_hops) < 2:
        return None

    direct_key = pair_key(s, t)
    adj: Dict[str, List[Tuple[float, int, str, Dict[str, Any]]]] = collections.defaultdict(list)
    for (u, v), pipes in _GMRSA_CACHE.items():
        if not pipes or (u, v) == direct_key:
            continue
        best_pipe = select_best_fit_pipe(u, v, bitrate_gbps)
        if best_pipe is None:
            continue
        rem = round(float(best_pipe["remaining_capacity_gbps"]), 6)
        status_rank = 0 if best_pipe["status"] == "active" else 1
        adj[u].append((rem, status_rank, v, best_pipe))
        adj[v].append((rem, status_rank, u, best_pipe))

    if s not in adj or t not in adj:
        return None

    for node in adj:
        adj[node].sort(key=lambda item: (item[0], item[1], item[2]))

    queue: collections.deque[Tuple[str, List[Dict[str, Any]], frozenset[str]]] = (
        collections.deque([(s, [], frozenset((s,)))])
    )
    best_depth_seen: Dict[str, int] = {s: 0}
    hop_limit = int(max_logical_hops)

    while queue:
        cur, chain, visited = queue.popleft()
        cur_depth = len(chain)
        if cur_depth >= hop_limit:
            continue
        next_depth = cur_depth + 1
        for _, _, nxt, pipe in adj.get(cur, ()):
            if nxt in visited:
                continue
            if nxt == t:
                if next_depth >= 2:
                    return [*chain, pipe]
                continue
            if next_depth >= hop_limit:
                continue
            prev_depth = best_depth_seen.get(nxt)
            if prev_depth is not None and prev_depth <= next_depth:
                continue
            best_depth_seen[nxt] = next_depth
            queue.append((nxt, [*chain, pipe], visited | {nxt}))
    return None


def register_big_pipe(
    channel_uuid: str,
    u: str,
    v: str,
    total_capacity_gbps: float,
    pluggable_count: int = 2,
    lightpath_power_w: float = 45.4,
    occupied_fsus: int = 6,
    mode_format: str = "400G-E-65",
    virtual_time: float = 0.0,
    status: str = "active",
    paths: Optional[List[Dict[str, Any]]] = None,
    qot: Optional[Dict[str, Any]] = None,
    spectrum_assignment: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Register a newly lit big virtual pipe in _GMRSA_CACHE and _GMRSA_PIPES_BY_UUID."""
    ch_uuid = str(channel_uuid).strip()
    if not ch_uuid:
        raise ValueError("channel_uuid must be non-empty.")
    if ch_uuid in _GMRSA_PIPES_BY_UUID:
        raise ValueError(f"Pipe '{ch_uuid}' is already registered in _GMRSA_CACHE.")

    cap = round(float(total_capacity_gbps), 6)
    if cap <= 0.0:
        raise ValueError(f"total_capacity_gbps must be > 0, got {total_capacity_gbps}.")

    pipe_status = str(status).strip().lower()
    if pipe_status not in ("active", "idle"):
        raise ValueError(f"Unsupported pipe status '{status}'; expected 'active' or 'idle'.")

    key = pair_key(u, v)
    initial_gen = 1 if pipe_status == "idle" else 0
    pipe: Dict[str, Any] = {
        "channel_uuid": ch_uuid,
        "pair": key,
        "source": str(u).strip(),
        "destination": str(v).strip(),
        "total_capacity_gbps": cap,
        "remaining_capacity_gbps": cap,
        "status": pipe_status,
        "hold_gen": initial_gen,
        "last_idle_gen": initial_gen,
        "last_scheduled_gen": initial_gen,
        "pluggable_count": int(pluggable_count),
        "lightpath_power_w": round(float(lightpath_power_w), 6),
        "occupied_fsus": int(occupied_fsus),
        "mode_format": str(mode_format),
        "created_at": float(virtual_time),
        "paths": list(paths) if paths is not None else [],
        "qot": dict(qot) if qot is not None else {},
        "spectrum_assignment": (
            dict(spectrum_assignment) if spectrum_assignment is not None else {}
        ),
        "demands": {},
    }
    _GMRSA_CACHE.setdefault(key, []).append(pipe)
    _GMRSA_PIPES_BY_UUID[ch_uuid] = pipe
    logger.info(
        "Registered big pipe uuid=%s pair=%s-%s cap=%g status=%s mode=%s plugs=%d power_w=%.2f occupied_fsus=%d",
        ch_uuid,
        key[0],
        key[1],
        cap,
        pipe_status,
        pipe["mode_format"],
        pipe["pluggable_count"],
        pipe["lightpath_power_w"],
        pipe["occupied_fsus"],
    )
    return pipe


def attach_demand_to_pipes(
    pipes: List[Dict[str, Any]],
    bitrate_gbps: float,
    demand_uuid: Optional[str] = None,
    src: Optional[str] = None,
    dst: Optional[str] = None,
    virtual_time: float = 0.0,
    holding_time: Optional[float] = None,
    provision_mode: str = "single_hop_groomed",
) -> Dict[str, Any]:
    """Atomically attach a client demand across one or more registered pipes (cancelling idle state)."""
    if not pipes:
        raise ValueError("pipes must contain at least one registered big pipe.")

    req = round(float(bitrate_gbps), 6)
    if req <= 0.0:
        raise ValueError(f"bitrate_gbps must be > 0, got {bitrate_gbps}.")

    d_uuid = str(demand_uuid).strip() if demand_uuid is not None else str(uuid.uuid4())
    if not d_uuid:
        raise ValueError("demand_uuid must be non-empty.")
    if d_uuid in _GMRSA_DEMANDS:
        raise ValueError(f"Demand '{d_uuid}' is already registered in _GMRSA_DEMANDS.")

    # Pre-validate all pipes before mutating any state
    seen_uuids: set[str] = set()
    resolved_pipes: List[Dict[str, Any]] = []
    for p in pipes:
        p_uuid = str(p.get("channel_uuid", "")).strip()
        if not p_uuid:
            raise ValueError("Pipe missing channel_uuid.")
        if p_uuid in seen_uuids:
            raise ValueError(f"Duplicate pipe '{p_uuid}' in attach_demand_to_pipes.")
        reg = _GMRSA_PIPES_BY_UUID.get(p_uuid)
        if reg is None:
            raise ValueError(f"Pipe '{p_uuid}' is not registered in _GMRSA_PIPES_BY_UUID.")
        if reg.get("status") not in ("active", "idle"):
            raise ValueError(f"Pipe '{p_uuid}' has non-usable status '{reg.get('status')}'.")
        rem = round(float(reg.get("remaining_capacity_gbps", 0.0)), 6)
        if rem < req:
            raise ValueError(
                f"Pipe '{p_uuid}' remaining_capacity={rem:g} < requested={req:g}."
            )
        seen_uuids.add(p_uuid)
        resolved_pipes.append(reg)

    start_time = float(virtual_time)
    end_time = (
        start_time + float(holding_time)
        if holding_time is not None
        else None
    )

    idle_hits = 0
    idle_power_cancelled_w = 0.0
    pipe_uuids: List[str] = []

    for reg in resolved_pipes:
        if reg["status"] == "idle":
            reg["status"] = "active"
            next_gen = int(reg["hold_gen"]) + 1
            reg["hold_gen"] = next_gen
            reg["last_idle_gen"] = max(int(reg.get("last_idle_gen", 0)), next_gen)
            idle_hits += 1
            idle_power_cancelled_w = round(
                idle_power_cancelled_w + float(reg["lightpath_power_w"]), 6
            )
        reg["remaining_capacity_gbps"] = round(
            float(reg["remaining_capacity_gbps"]) - req, 6
        )
        reg["demands"][d_uuid] = (d_uuid, req, "active", start_time, end_time)
        pipe_uuids.append(reg["channel_uuid"])

    logical_hops = len(resolved_pipes)
    transit_gbps = round(max(0, logical_hops - 1) * req, 6)

    demand_src = str(src).strip() if src is not None else resolved_pipes[0]["source"]
    demand_dst = str(dst).strip() if dst is not None else resolved_pipes[-1]["destination"]

    _GMRSA_DEMANDS[d_uuid] = {
        "demand_uuid": d_uuid,
        "source": demand_src,
        "destination": demand_dst,
        "bitrate_gbps": req,
        "status": "active",
        "start_time": start_time,
        "end_time": end_time,
        "pipe_uuids": pipe_uuids,
        "provision_mode": str(provision_mode),
    }

    return {
        "demand_uuid": d_uuid,
        "bitrate_gbps": req,
        "logical_hops": logical_hops,
        "transit_gbps": transit_gbps,
        "pipe_uuids": list(pipe_uuids),
        "idle_hits": idle_hits,
        "idle_power_cancelled_w": idle_power_cancelled_w,
    }


def get_gmrsa_cache_summary() -> Dict[str, Any]:
    """Return counts and memory footprint summary for GMRSA in-memory caches."""
    total_pipes = len(_GMRSA_PIPES_BY_UUID)
    active_pipes = sum(1 for p in _GMRSA_PIPES_BY_UUID.values() if p.get("status") == "active")
    idle_pipes = sum(1 for p in _GMRSA_PIPES_BY_UUID.values() if p.get("status") == "idle")
    size_bytes = deep_size_bytes(
        {
            "cache": _GMRSA_CACHE,
            "pipes_by_uuid": _GMRSA_PIPES_BY_UUID,
            "demands": _GMRSA_DEMANDS,
            "pair_stats": _GMRSA_PAIR_STATS,
            "fallback_channels": _GMRSA_FALLBACK_CHANNELS,
        }
    )
    return {
        "pairs": len(_GMRSA_CACHE),
        "total_pipes": total_pipes,
        "active_pipes": active_pipes,
        "idle_pipes": idle_pipes,
        "active_demands": len(_GMRSA_DEMANDS),
        "fallback_channels": len(_GMRSA_FALLBACK_CHANNELS),
        "pair_stats_entries": len(_GMRSA_PAIR_STATS),
        "bytes": size_bytes,
    }


def reset_gmrsa_state() -> None:
    """Clear all GMRSA caches, reverse indices, and per-pair arrival statistics."""
    _GMRSA_CACHE.clear()
    _GMRSA_PIPES_BY_UUID.clear()
    _GMRSA_DEMANDS.clear()
    _GMRSA_PAIR_STATS.clear()
    _GMRSA_FALLBACK_CHANNELS.clear()
    logger.info(
        "Reset GMRSA state: pairs=%d pipes=%d demands=%d pair_stats=%d",
        len(_GMRSA_CACHE),
        len(_GMRSA_PIPES_BY_UUID),
        len(_GMRSA_DEMANDS),
        len(_GMRSA_PAIR_STATS),
    )


def _unregister_pipe_from_cache(channel_uuid: str) -> Optional[Dict[str, Any]]:
    pipe = _GMRSA_PIPES_BY_UUID.pop(channel_uuid, None)
    if pipe is None:
        return None
    p_key = pipe["pair"]
    if p_key in _GMRSA_CACHE:
        _GMRSA_CACHE[p_key] = [
            p for p in _GMRSA_CACHE[p_key] if p.get("channel_uuid") != channel_uuid
        ]
        if not _GMRSA_CACHE[p_key]:
            del _GMRSA_CACHE[p_key]
    return pipe


def _reused_spectrum_assignment(pipe: Dict[str, Any]) -> Dict[str, Any]:
    sa = dict(pipe.get("spectrum_assignment") or {})
    sa["reused_virtual_pipe"] = True
    sa["pluggable_count"] = 0
    sa["lightpath_power_w"] = 0.0
    sa["occupied_fsus"] = 0
    sa["total_slots"] = 0
    return sa


def _pipe_summary(pipe: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "channel_uuid": pipe["channel_uuid"],
        "pair": list(pipe["pair"]),
        "source": pipe["source"],
        "destination": pipe["destination"],
        "total_capacity_gbps": pipe["total_capacity_gbps"],
        "remaining_capacity_gbps": pipe["remaining_capacity_gbps"],
        "status": pipe["status"],
        "hold_gen": int(pipe["hold_gen"]),
        "mode_format": pipe["mode_format"],
        "pluggable_count": int(pipe["pluggable_count"]),
        "lightpath_power_w": float(pipe["lightpath_power_w"]),
        "occupied_fsus": int(pipe["occupied_fsus"]),
    }


def _format_api_paths(selected_paths: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [
        {
            "path_id": p.get("path_id"),
            "node_path": p.get("node_path"),
            "hops_count": p.get("hops_count"),
            "total_length_km": p.get("total_length"),
            "bottleneck_slots": p.get("bottleneck_slots"),
            "hops": p.get("hops", []),
        }
        for p in selected_paths
    ]


def _log_provision_outcome(result: Dict[str, Any], src: str, dst: str, bitrate_gbps: float) -> None:
    pd = result.get("physical_delta") or {"pluggable_count": 0, "lightpath_power_w": 0.0, "occupied_fsus": 0}
    logger.info(
        "GMRSA provision status=%s mode=%s src=%s dst=%s req_gbps=%g logical_hops=%d "
        "reused=%d new=%d plugs_delta=%d power_delta_w=%.2f fsus_delta=%d idle_hits=%d blocking_reason=%s",
        result.get("status"),
        result.get("provision_mode"),
        src,
        dst,
        bitrate_gbps,
        int(result.get("logical_hops", 0)),
        len(result.get("reused_pipes") or []),
        len(result.get("new_pipes") or []),
        int(pd.get("pluggable_count", 0)),
        float(pd.get("lightpath_power_w", 0.0)),
        int(pd.get("occupied_fsus", 0)),
        int(result.get("idle_hits", 0)),
        result.get("blocking_reason"),
    )


def generate_hybrid_stitch_plans(
    node_candidates: List[Dict[str, Any]],
    bitrate_gbps: float,
    max_logical_hops: int,
) -> List[Dict[str, Any]]:
    """Enumerate deduplicated, ranked Hybrid Partial Stitching plans across node_candidates."""
    hop_limit = int(max_logical_hops)
    if hop_limit < 2 or not node_candidates or float(bitrate_gbps) <= 0.0:
        return []

    dedup: Dict[Tuple[Tuple[str, Tuple[str, str]], ...], Dict[str, Any]] = {}

    for cand in node_candidates:
        node_path = cand.get("node_path", [])
        m = len(node_path) - 1
        if m < 2:
            continue
        cand_len = float(cand.get("total_length", 0.0))

        # Precompute Best-Fit reusable pipe for every sub-interval (a, b) with 0 <= a < b <= m
        avail_pipe: Dict[Tuple[int, int], Dict[str, Any]] = {}
        for a in range(m):
            for b in range(a + 1, m + 1):
                if a == 0 and b == m:
                    continue
                pipe = select_best_fit_pipe(node_path[a], node_path[b], bitrate_gbps)
                if pipe is not None:
                    avail_pipe[(a, b)] = pipe

        if not avail_pipe:
            continue

        by_start: Dict[int, List[int]] = collections.defaultdict(list)
        for a, b in avail_pipe:
            by_start[a].append(b)
        for a in by_start:
            by_start[a].sort(reverse=True)

        chosen: List[Tuple[int, int]] = []

        def _backtrack(start_idx: int) -> None:
            if chosen:
                segments: List[Dict[str, Any]] = []
                cursor = 0
                valid = True
                for a, b in chosen:
                    if a > cursor:
                        # Reject if an entire missing interval actually has a reusable pipe
                        if (cursor, a) in avail_pipe:
                            valid = False
                            break
                        segments.append({
                            "kind": "missing",
                            "u": node_path[cursor],
                            "v": node_path[a],
                            "hint_path": node_path[cursor : a + 1],
                        })
                    segments.append({
                        "kind": "reused",
                        "u": node_path[a],
                        "v": node_path[b],
                        "pipe": avail_pipe[(a, b)],
                    })
                    cursor = b

                if valid and cursor < m:
                    if (cursor, m) in avail_pipe:
                        valid = False
                    else:
                        segments.append({
                            "kind": "missing",
                            "u": node_path[cursor],
                            "v": node_path[m],
                            "hint_path": node_path[cursor : m + 1],
                        })

                if valid:
                    num_reused = len(chosen)
                    num_missing = len(segments) - num_reused
                    total_segments = len(segments)
                    if num_reused >= 1 and num_missing >= 1 and total_segments <= hop_limit:
                        sig = tuple(
                            (seg["kind"], pair_key(seg["u"], seg["v"]))
                            for seg in segments
                        )
                        rank = (num_missing, total_segments, -num_reused, cand_len)
                        existing = dedup.get(sig)
                        if existing is None or rank < existing["rank"]:
                            dedup[sig] = {
                                "signature": sig,
                                "rank": rank,
                                "segments": segments,
                                "num_reused": num_reused,
                                "num_missing": num_missing,
                                "total_segments": total_segments,
                                "cand_total_length": cand_len,
                                "source_node_path": list(node_path),
                            }

            if len(chosen) >= hop_limit - 1:
                return

            for a in range(start_idx, m):
                for b in by_start.get(a, ()):
                    chosen.append((a, b))
                    _backtrack(b)
                    chosen.pop()

        _backtrack(0)

    plans = list(dedup.values())
    plans.sort(key=lambda p: p["rank"])
    return plans


def try_hybrid_partial_stitching(
    src: str,
    dst: str,
    bitrate_gbps: float,
    shortest_hops: int,
    node_candidates: List[Dict[str, Any]],
    eligible_caps: List[Union[int, float]],
    virtual_time: float = 0.0,
    holding_time: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    """Step 3: Reuse >=1 existing/held pipe and bridge missing contiguous segment(s) atomically."""
    if not eligible_caps or shortest_hops < 2:
        return None

    from . import helpers
    from . import qot

    plans = generate_hybrid_stitch_plans(
        node_candidates=node_candidates,
        bitrate_gbps=bitrate_gbps,
        max_logical_hops=shortest_hops,
    )
    if not plans:
        return None

    req_hz = float(bitrate_gbps) * 1e9
    sub_cands_cache: Dict[Tuple[str, str, Tuple[str, ...]], List[Dict[str, Any]]] = {}

    for plan in plans:
        staged_bitmaps: Dict[str, int] = {}
        staged_bridges: List[Tuple[int, Dict[str, Any], Dict[str, Any], List[Dict[str, Any]]]] = []
        plan_ok = True

        for seg_idx, seg in enumerate(plan["segments"]):
            if seg["kind"] != "missing":
                continue
            seg_u = seg["u"]
            seg_v = seg["v"]
            hint_tuple = tuple(seg["hint_path"])
            c_key = (seg_u, seg_v, hint_tuple)
            seg_cands = sub_cands_cache.get(c_key)
            if seg_cands is None:
                _, seg_cands = helpers.get_sorted_node_candidates(
                    seg_u,
                    seg_v,
                    extra_node_path=list(hint_tuple),
                )
                sub_cands_cache[c_key] = seg_cands
            if not seg_cands:
                plan_ok = False
                break

            qot_res = qot.evaluate_big_pipe_segment_qot(
                node_candidates=seg_cands,
                spectrum_checker=helpers.expand_node_to_parallel_for_spectrum_check,
                slot_stager=helpers.stage_path_slot_block,
                requested_bit_rate=req_hz,
                eligible_capacities_gbps=eligible_caps,
                staged_bitmaps=staged_bitmaps,
            )
            resolved_primary = qot_res.pop("_resolved_paths", None)
            if not qot_res.get("is_feasible") or not resolved_primary:
                plan_ok = False
                break
            staged_bridges.append((seg_idx, seg, qot_res, resolved_primary))

        if not plan_ok or not staged_bridges:
            # Discard staged_bitmaps with zero DB/bitmap/_GMRSA_CACHE mutation
            continue

        committed_pipes: Dict[int, Dict[str, Any]] = {}
        committed_sa: List[Dict[str, Any]] = []
        committed_paths: List[Dict[str, Any]] = []
        commit_db_ms = 0.0
        first_qot: Dict[str, Any] = staged_bridges[0][2]

        try:
            for seg_idx, seg, qot_res, resolved_primary in staged_bridges:
                selected_paths = helpers._attach_path_qots(resolved_primary, qot_res)
                sa_result = helpers.spectrum_assignment(selected_paths)
                commit_db_ms += float(sa_result.pop("_db_commit_ms", 0.0) or 0.0)
                if not sa_result.get("allocated"):
                    raise RuntimeError(
                        sa_result.get("error") or f"Bridge spectrum assignment failed for {seg['u']}->{seg['v']}."
                    )
                new_pipe = register_big_pipe(
                    channel_uuid=sa_result["channel_uuid"],
                    u=seg["u"],
                    v=seg["v"],
                    total_capacity_gbps=float(qot_res["pipe_capacity_gbps"]),
                    pluggable_count=int(sa_result["pluggable_count"]),
                    lightpath_power_w=float(sa_result["lightpath_power_w"]),
                    occupied_fsus=int(sa_result["occupied_fsus"]),
                    mode_format=str(qot_res["selected_mode"]["format"]),
                    virtual_time=virtual_time,
                    status="active",
                    paths=_format_api_paths(selected_paths),
                    qot=qot_res,
                    spectrum_assignment=sa_result,
                )
                committed_pipes[seg_idx] = new_pipe
                committed_sa.append(sa_result)
                committed_paths.extend(selected_paths)
        except Exception as exc:
            logger.error("Hybrid stitch commit failed; rolling back bridges: %s", exc)
            for p_obj in committed_pipes.values():
                ch_uuid = p_obj["channel_uuid"]
                p_key = p_obj["pair"]
                _GMRSA_PIPES_BY_UUID.pop(ch_uuid, None)
                if p_key in _GMRSA_CACHE:
                    _GMRSA_CACHE[p_key] = [
                        x for x in _GMRSA_CACHE[p_key] if x.get("channel_uuid") != ch_uuid
                    ]
                    if not _GMRSA_CACHE[p_key]:
                        del _GMRSA_CACHE[p_key]
                try:
                    helpers.teardown_lightpath(ch_uuid)
                except Exception as td_exc:
                    logger.error("Bridge rollback teardown failed uuid=%s err=%s", ch_uuid, td_exc)
            continue

        ordered_pipes: List[Dict[str, Any]] = []
        reused_pipes: List[Dict[str, Any]] = []
        new_pipes: List[Dict[str, Any]] = []
        for seg_idx, seg in enumerate(plan["segments"]):
            if seg["kind"] == "reused":
                pipe_obj = seg["pipe"]
                ordered_pipes.append(pipe_obj)
                reused_pipes.append(pipe_obj)
            else:
                pipe_obj = committed_pipes[seg_idx]
                ordered_pipes.append(pipe_obj)
                new_pipes.append(pipe_obj)

        attach_res = attach_demand_to_pipes(
            ordered_pipes,
            bitrate_gbps=bitrate_gbps,
            src=src,
            dst=dst,
            virtual_time=virtual_time,
            holding_time=holding_time,
            provision_mode="hybrid_stitched",
        )

        # Record pair arrival once per unique intermediate pipe pair != demand pair
        demand_pair = pair_key(src, dst)
        touched_pairs: set[Tuple[str, str]] = set()
        for p_obj in ordered_pipes:
            p_key = p_obj["pair"]
            if p_key != demand_pair and p_key not in touched_pairs:
                record_pair_arrival(p_key[0], p_key[1], virtual_time)
                touched_pairs.add(p_key)

        plugs_delta = sum(int(sa["pluggable_count"]) for sa in committed_sa)
        power_delta = round(sum(float(sa["lightpath_power_w"]) for sa in committed_sa), 2)
        fsus_delta = sum(int(sa["occupied_fsus"]) for sa in committed_sa)
        total_slots_delta = sum(int(sa.get("total_slots", 0)) for sa in committed_sa)

        primary_sa = dict(committed_sa[0])
        primary_sa["pluggable_count"] = plugs_delta
        primary_sa["lightpath_power_w"] = power_delta
        primary_sa["occupied_fsus"] = fsus_delta
        primary_sa["total_slots"] = total_slots_delta
        return {
            "status": "SUCCESS",
            "provision_mode": "hybrid_stitched",
            "blocking_reason": None,
            "demand_uuid": attach_res["demand_uuid"],
            "channel_uuid": attach_res["demand_uuid"],
            "reused_pipes": [_pipe_summary(p) for p in reused_pipes],
            "new_pipes": [_pipe_summary(p) for p in new_pipes],
            "logical_hops": attach_res["logical_hops"],
            "transit_gbps": attach_res["transit_gbps"],
            "idle_hits": attach_res["idle_hits"],
            "idle_power_cancelled_w": attach_res["idle_power_cancelled_w"],
            "physical_delta": {
                "pluggable_count": plugs_delta,
                "lightpath_power_w": power_delta,
                "occupied_fsus": fsus_delta,
            },
            "delivered_bitrate_gbps": float(bitrate_gbps),
            "paths": _format_api_paths(committed_paths),
            "qot": first_qot,
            "spectrum_assignment": primary_sa,
            "resources": {
                "pluggable_count": plugs_delta,
                "lightpath_power_w": power_delta,
                "occupied_fsus": fsus_delta,
                "delivered_bitrate_gbps": float(bitrate_gbps),
                "energy_per_bit_w_per_gbps": round(power_delta / float(bitrate_gbps), 6),
                "occupied_fsus_per_gbps": round(fsus_delta / float(bitrate_gbps), 6),
            },
            "_db_commit_ms": round(commit_db_ms, 4),
        }

    return None


def provision_gmrsa(
    src: str,
    dst: str,
    bitrate_gbps: float,
    virtual_time: float = 0.0,
    holding_time: Optional[float] = None,
) -> Dict[str, Any]:
    """Execute the full 5-step GMRSA provisioning pipeline."""
    from . import helpers
    from . import qot

    s = str(src).strip()
    d = str(dst).strip()
    req_gbps = float(bitrate_gbps)
    if not s or not d or req_gbps <= 0.0:
        raise ValueError("Invalid src, dst, or bitrate_gbps.")
    if s == d:
        raise ValueError(f"Source and destination cannot be identical: '{s}'.")

    G = helpers.TOPOLOGY_GRAPH
    if G is None:
        raise ValueError("NetworkX graph is not initialized.")
    if s not in G or d not in G:
        raise ValueError(
            f"Source/Destination node '{s}/{d}' not found in topology graph."
        )

    # Record arrival once for the demand pair before Step 4 warm/cold decision
    demand_pair = pair_key(s, d)
    record_pair_arrival(s, d, virtual_time)

    # Step 1: Single-hop grooming (direct existing/held pipe on undirected pair)
    sh_pipe = find_single_hop_pipe(s, d, req_gbps)
    if sh_pipe is not None:
        attach_res = attach_demand_to_pipes(
            [sh_pipe],
            bitrate_gbps=req_gbps,
            src=s,
            dst=d,
            virtual_time=virtual_time,
            holding_time=holding_time,
            provision_mode="single_hop_groomed",
        )
        res: Dict[str, Any] = {
            "status": "SUCCESS",
            "provision_mode": "single_hop_groomed",
            "blocking_reason": None,
            "demand_uuid": attach_res["demand_uuid"],
            "channel_uuid": attach_res["demand_uuid"],
            "reused_pipes": [_pipe_summary(sh_pipe)],
            "new_pipes": [],
            "logical_hops": attach_res["logical_hops"],
            "transit_gbps": attach_res["transit_gbps"],
            "idle_hits": attach_res["idle_hits"],
            "idle_power_cancelled_w": attach_res["idle_power_cancelled_w"],
            "physical_delta": {
                "pluggable_count": 0,
                "lightpath_power_w": 0.0,
                "occupied_fsus": 0,
            },
            "delivered_bitrate_gbps": req_gbps,
            "paths": list(sh_pipe.get("paths") or []),
            "qot": dict(sh_pipe.get("qot") or {}),
            "spectrum_assignment": _reused_spectrum_assignment(sh_pipe),
            "resources": {
                "pluggable_count": 0,
                "lightpath_power_w": 0.0,
                "occupied_fsus": 0,
                "delivered_bitrate_gbps": req_gbps,
                "energy_per_bit_w_per_gbps": 0.0,
                "occupied_fsus_per_gbps": 0.0,
            },
            "_db_commit_ms": 0.0,
        }
        _log_provision_outcome(res, s, d, req_gbps)
        return res

    shortest_hops, node_candidates = helpers.get_sorted_node_candidates(s, d)
    if not node_candidates:
        fail_res: Dict[str, Any] = {
            "status": "FAILED",
            "provision_mode": None,
            "blocking_reason": "qot",
            "demand_uuid": None,
            "channel_uuid": None,
            "reused_pipes": [],
            "new_pipes": [],
            "logical_hops": 0,
            "transit_gbps": 0.0,
            "idle_hits": 0,
            "idle_power_cancelled_w": 0.0,
            "physical_delta": {
                "pluggable_count": 0,
                "lightpath_power_w": 0.0,
                "occupied_fsus": 0,
            },
            "delivered_bitrate_gbps": 0.0,
            "error": f"No QoT-feasible path found between '{s}' and '{d}'.",
            "paths": [],
            "qot": {},
            "spectrum_assignment": None,
            "resources": None,
        }
        _log_provision_outcome(fail_res, s, d, req_gbps)
        return fail_res

    # Step 2: Full multi-hop grooming (bounded by physical shortest-path hop count)
    if bool(getattr(parameters, "enable_multi_hop", True)) and shortest_hops >= 2:
        mh_pipes = find_multi_hop_pipes(s, d, req_gbps, max_logical_hops=shortest_hops)
        if mh_pipes:
            attach_res = attach_demand_to_pipes(
                mh_pipes,
                bitrate_gbps=req_gbps,
                src=s,
                dst=d,
                virtual_time=virtual_time,
                holding_time=holding_time,
                provision_mode="multi_hop_groomed",
            )
            touched_pairs: set[Tuple[str, str]] = set()
            for p_obj in mh_pipes:
                p_key = p_obj["pair"]
                if p_key != demand_pair and p_key not in touched_pairs:
                    record_pair_arrival(p_key[0], p_key[1], virtual_time)
                    touched_pairs.add(p_key)

            res = {
                "status": "SUCCESS",
                "provision_mode": "multi_hop_groomed",
                "blocking_reason": None,
                "demand_uuid": attach_res["demand_uuid"],
                "channel_uuid": attach_res["demand_uuid"],
                "reused_pipes": [_pipe_summary(p) for p in mh_pipes],
                "new_pipes": [],
                "logical_hops": attach_res["logical_hops"],
                "transit_gbps": attach_res["transit_gbps"],
                "idle_hits": attach_res["idle_hits"],
                "idle_power_cancelled_w": attach_res["idle_power_cancelled_w"],
                "physical_delta": {
                    "pluggable_count": 0,
                    "lightpath_power_w": 0.0,
                    "occupied_fsus": 0,
                },
                "delivered_bitrate_gbps": req_gbps,
                "paths": [
                    path_item
                    for p in mh_pipes
                    for path_item in (p.get("paths") or [])
                ],
                "qot": dict(mh_pipes[0].get("qot") or {}),
                "spectrum_assignment": _reused_spectrum_assignment(mh_pipes[0]),
                "resources": {
                    "pluggable_count": 0,
                    "lightpath_power_w": 0.0,
                    "occupied_fsus": 0,
                    "delivered_bitrate_gbps": req_gbps,
                    "energy_per_bit_w_per_gbps": 0.0,
                    "occupied_fsus_per_gbps": 0.0,
                },
                "_db_commit_ms": 0.0,
            }
            _log_provision_outcome(res, s, d, req_gbps)
            return res

    all_eligible_caps = get_eligible_pipe_capacities(req_gbps)

    # Step 3: Hybrid partial stitching (>=1 existing/held pipe + new bridge pipe(s))
    if (
        bool(getattr(parameters, "enable_hybrid_stitching", True))
        and shortest_hops >= 2
        and all_eligible_caps
    ):
        stitch_res = try_hybrid_partial_stitching(
            src=s,
            dst=d,
            bitrate_gbps=req_gbps,
            shortest_hops=shortest_hops,
            node_candidates=node_candidates,
            eligible_caps=all_eligible_caps,
            virtual_time=virtual_time,
            holding_time=holding_time,
        )
        if stitch_res is not None:
            _log_provision_outcome(stitch_res, s, d, req_gbps)
            return stitch_res

    # Step 4: New direct big virtual pipe (cold pairs skip sub-rate promotion)
    if is_cold_pair(s, d):
        step4_caps = [
            c for c in all_eligible_caps if abs(float(c) - req_gbps) <= 1e-6
        ]
    else:
        step4_caps = list(all_eligible_caps)

    req_hz = req_gbps * 1e9
    if step4_caps:
        bp_qot = qot.evaluate_big_pipe_segment_qot(
            node_candidates=node_candidates,
            spectrum_checker=helpers.expand_node_to_parallel_for_spectrum_check,
            slot_stager=helpers.stage_path_slot_block,
            requested_bit_rate=req_hz,
            eligible_capacities_gbps=step4_caps,
            staged_bitmaps={},
        )
        bp_resolved = bp_qot.pop("_resolved_paths", None)
        if bp_qot.get("is_feasible") and bp_resolved:
            selected_paths = helpers._attach_path_qots(bp_resolved, bp_qot)
            sa_result = helpers.spectrum_assignment(selected_paths)
            db_commit_ms = float(sa_result.pop("_db_commit_ms", 0.0) or 0.0)
            if sa_result.get("allocated"):
                plugs_delta = int(sa_result["pluggable_count"])
                power_delta = float(sa_result["lightpath_power_w"])
                fsus_delta = int(sa_result["occupied_fsus"])
                api_paths = _format_api_paths(selected_paths)
                new_pipe = register_big_pipe(
                    channel_uuid=sa_result["channel_uuid"],
                    u=s,
                    v=d,
                    total_capacity_gbps=float(bp_qot["pipe_capacity_gbps"]),
                    pluggable_count=plugs_delta,
                    lightpath_power_w=power_delta,
                    occupied_fsus=fsus_delta,
                    mode_format=str(bp_qot["selected_mode"]["format"]),
                    virtual_time=virtual_time,
                    status="active",
                    paths=api_paths,
                    qot=bp_qot,
                    spectrum_assignment=sa_result,
                )
                attach_res = attach_demand_to_pipes(
                    [new_pipe],
                    bitrate_gbps=req_gbps,
                    src=s,
                    dst=d,
                    virtual_time=virtual_time,
                    holding_time=holding_time,
                    provision_mode="new_big_pipe",
                )
                res = {
                    "status": "SUCCESS",
                    "provision_mode": "new_big_pipe",
                    "blocking_reason": None,
                    "demand_uuid": attach_res["demand_uuid"],
                    "channel_uuid": attach_res["demand_uuid"],
                    "reused_pipes": [],
                    "new_pipes": [_pipe_summary(new_pipe)],
                    "logical_hops": attach_res["logical_hops"],
                    "transit_gbps": attach_res["transit_gbps"],
                    "idle_hits": attach_res["idle_hits"],
                    "idle_power_cancelled_w": attach_res["idle_power_cancelled_w"],
                    "physical_delta": {
                        "pluggable_count": plugs_delta,
                        "lightpath_power_w": power_delta,
                        "occupied_fsus": fsus_delta,
                    },
                    "delivered_bitrate_gbps": req_gbps,
                    "paths": api_paths,
                    "qot": bp_qot,
                    "spectrum_assignment": sa_result,
                    "resources": {
                        "pluggable_count": plugs_delta,
                        "lightpath_power_w": power_delta,
                        "occupied_fsus": fsus_delta,
                        "delivered_bitrate_gbps": req_gbps,
                        "energy_per_bit_w_per_gbps": round(power_delta / req_gbps, 6),
                        "occupied_fsus_per_gbps": round(fsus_delta / req_gbps, 6),
                    },
                    "_db_commit_ms": round(db_commit_ms, 4),
                }
                _log_provision_outcome(res, s, d, req_gbps)
                return res

    # Step 5: Normal fallback (not registered in _GMRSA_CACHE, never held idle)
    qot_fb = qot.quality_of_transmission(
        node_candidates=node_candidates,
        spectrum_checker=helpers.expand_node_to_parallel_for_spectrum_check,
        slot_stager=helpers.stage_path_slot_block,
        bit_rate=req_hz,
    )
    fb_resolved = qot_fb.pop("_resolved_paths", None)
    if not qot_fb.get("is_feasible") or not fb_resolved:
        blocking_reason = qot_fb.get("blocking_reason") or "qot"
        err_msg = (
            f"No contiguous spectrum slots available between '{s}' and '{d}'."
            if blocking_reason == "spectrum"
            else f"No QoT-feasible path found between '{s}' and '{d}'."
        )
        fail_res = {
            "status": "FAILED",
            "provision_mode": None,
            "blocking_reason": blocking_reason,
            "demand_uuid": None,
            "channel_uuid": None,
            "reused_pipes": [],
            "new_pipes": [],
            "logical_hops": 0,
            "transit_gbps": 0.0,
            "idle_hits": 0,
            "idle_power_cancelled_w": 0.0,
            "physical_delta": {
                "pluggable_count": 0,
                "lightpath_power_w": 0.0,
                "occupied_fsus": 0,
            },
            "delivered_bitrate_gbps": 0.0,
            "error": err_msg,
            "paths": [],
            "qot": qot_fb,
            "spectrum_assignment": None,
            "resources": None,
        }
        _log_provision_outcome(fail_res, s, d, req_gbps)
        return fail_res

    selected_paths = helpers._attach_path_qots(fb_resolved, qot_fb)
    sa_result = helpers.spectrum_assignment(selected_paths)
    db_commit_ms = float(sa_result.pop("_db_commit_ms", 0.0) or 0.0)
    if not sa_result.get("allocated"):
        fail_res = {
            "status": "FAILED",
            "provision_mode": None,
            "blocking_reason": "spectrum",
            "demand_uuid": None,
            "channel_uuid": None,
            "reused_pipes": [],
            "new_pipes": [],
            "logical_hops": 0,
            "transit_gbps": 0.0,
            "idle_hits": 0,
            "idle_power_cancelled_w": 0.0,
            "physical_delta": {
                "pluggable_count": 0,
                "lightpath_power_w": 0.0,
                "occupied_fsus": 0,
            },
            "delivered_bitrate_gbps": 0.0,
            "error": sa_result.get("error") or f"No contiguous spectrum slots available between '{s}' and '{d}'.",
            "paths": _format_api_paths(selected_paths),
            "qot": qot_fb,
            "spectrum_assignment": sa_result,
            "resources": None,
        }
        _log_provision_outcome(fail_res, s, d, req_gbps)
        return fail_res

    plugs_delta = int(sa_result["pluggable_count"])
    power_delta = float(sa_result["lightpath_power_w"])
    fsus_delta = int(sa_result["occupied_fsus"])
    ch_uuid = sa_result["channel_uuid"]
    _GMRSA_FALLBACK_CHANNELS[ch_uuid] = {
        "channel_uuid": ch_uuid,
        "source": s,
        "destination": d,
        "pluggable_count": plugs_delta,
        "lightpath_power_w": power_delta,
        "occupied_fsus": fsus_delta,
        "mode_format": str((qot_fb.get("selected_mode") or {}).get("format", "unknown")),
    }
    res = {
        "status": "SUCCESS",
        "provision_mode": "fallback",
        "blocking_reason": None,
        "demand_uuid": ch_uuid,
        "channel_uuid": ch_uuid,
        "reused_pipes": [],
        "new_pipes": [],
        "logical_hops": 1,
        "transit_gbps": 0.0,
        "idle_hits": 0,
        "idle_power_cancelled_w": 0.0,
        "physical_delta": {
            "pluggable_count": plugs_delta,
            "lightpath_power_w": power_delta,
            "occupied_fsus": fsus_delta,
        },
        "delivered_bitrate_gbps": req_gbps,
        "paths": _format_api_paths(selected_paths),
        "qot": qot_fb,
        "spectrum_assignment": sa_result,
        "resources": {
            "pluggable_count": plugs_delta,
            "lightpath_power_w": power_delta,
            "occupied_fsus": fsus_delta,
            "delivered_bitrate_gbps": req_gbps,
            "energy_per_bit_w_per_gbps": round(power_delta / req_gbps, 6),
            "occupied_fsus_per_gbps": round(fsus_delta / req_gbps, 6),
        },
        "_db_commit_ms": round(db_commit_ms, 4),
    }
    _log_provision_outcome(res, s, d, req_gbps)
    return res


def teardown_demand(demand_uuid: str, virtual_time: float = 0.0) -> Dict[str, Any]:
    """Handle DEMAND_END: restore capacity on traversed pipes, hold idle or tear down immediately."""
    from . import helpers

    d_uuid = str(demand_uuid).strip()
    if not d_uuid:
        raise ValueError("demand_uuid must be non-empty.")

    released_pipes: List[Dict[str, Any]] = []
    scheduled_holdoffs: List[Dict[str, Any]] = []
    idle_power_added_w = 0.0

    demand_rec = _GMRSA_DEMANDS.pop(d_uuid, None)
    if demand_rec is not None:
        req = round(float(demand_rec["bitrate_gbps"]), 6)
        for p_uuid in demand_rec.get("pipe_uuids", []):
            pipe = _GMRSA_PIPES_BY_UUID.get(p_uuid)
            if pipe is None:
                continue
            pipe["demands"].pop(d_uuid, None)
            pipe["remaining_capacity_gbps"] = min(
                float(pipe["total_capacity_gbps"]),
                round(float(pipe["remaining_capacity_gbps"]) + req, 6),
            )
            if pipe["demands"]:
                continue

            tau_hold = compute_hold_off(pipe["pair"][0], pipe["pair"][1])
            if tau_hold <= 0.0:
                td_res = helpers.teardown_lightpath(p_uuid)
                if not td_res.get("released") and not td_res.get("not_found"):
                    return {
                        "released": False,
                        "not_found": False,
                        "error": td_res.get("error"),
                        "event_type": "demand",
                        "channel_uuid": d_uuid,
                        "released_pipes": released_pipes,
                        "scheduled_holdoffs": scheduled_holdoffs,
                        "skipped_reused": False,
                        "idle_power_added_w": idle_power_added_w,
                        "idle_power_removed_w": 0.0,
                    }
                _unregister_pipe_from_cache(p_uuid)
                released_pipes.append({
                    "channel_uuid": p_uuid,
                    "pair": list(pipe["pair"]),
                    "pluggable_count": int(pipe["pluggable_count"]),
                    "lightpath_power_w": float(pipe["lightpath_power_w"]),
                    "occupied_fsus": int(pipe["occupied_fsus"]),
                    "mode_format": pipe["mode_format"],
                })
            else:
                pipe["status"] = "idle"
                last_sched = int(pipe.get("last_scheduled_gen", 0))
                if int(pipe["hold_gen"]) <= last_sched:
                    pipe["hold_gen"] = last_sched + 1
                pipe["last_scheduled_gen"] = int(pipe["hold_gen"])
                pipe["last_idle_gen"] = max(int(pipe.get("last_idle_gen", 0)), int(pipe["hold_gen"]))
                power_w = float(pipe["lightpath_power_w"])
                idle_power_added_w = round(idle_power_added_w + power_w, 6)
                scheduled_holdoffs.append({
                    "channel_uuid": p_uuid,
                    "hold_gen": int(pipe["hold_gen"]),
                    "teardown_time": round(float(virtual_time) + tau_hold, 6),
                    "tau_hold_s": round(tau_hold, 6),
                    "pluggable_count": int(pipe["pluggable_count"]),
                    "lightpath_power_w": power_w,
                    "occupied_fsus": int(pipe["occupied_fsus"]),
                })

        logger.info(
            "GMRSA teardown demand uuid=%s t=%s released=%d holdoffs=%d idle_power_added_w=%.2f",
            d_uuid,
            virtual_time,
            len(released_pipes),
            len(scheduled_holdoffs),
            idle_power_added_w,
        )
        return {
            "released": True,
            "event_type": "demand",
            "channel_uuid": d_uuid,
            "released_pipes": released_pipes,
            "scheduled_holdoffs": scheduled_holdoffs,
            "skipped_reused": False,
            "idle_power_added_w": idle_power_added_w,
            "idle_power_removed_w": 0.0,
        }

    # Non-pipe fallback lightpath teardown
    fb_meta = _GMRSA_FALLBACK_CHANNELS.pop(d_uuid, None)
    td_res = helpers.teardown_lightpath(d_uuid)
    if not td_res.get("released"):
        return {
            "released": False,
            "not_found": bool(td_res.get("not_found")),
            "error": td_res.get("error"),
            "event_type": "demand",
            "channel_uuid": d_uuid,
            "released_pipes": [],
            "scheduled_holdoffs": [],
            "skipped_reused": False,
            "idle_power_added_w": 0.0,
            "idle_power_removed_w": 0.0,
        }

    if fb_meta is not None:
        released_entry = {
            "channel_uuid": d_uuid,
            "pluggable_count": int(fb_meta["pluggable_count"]),
            "lightpath_power_w": float(fb_meta["lightpath_power_w"]),
            "occupied_fsus": int(fb_meta["occupied_fsus"]),
            "mode_format": str(fb_meta["mode_format"]),
        }
    else:
        released_entry = {
            "channel_uuid": d_uuid,
            "pluggable_count": int(td_res.get("pluggable_count", 0)),
            "lightpath_power_w": 0.0,
            "occupied_fsus": int(td_res.get("occupied_fsus", 0)),
            "mode_format": "unknown",
        }
    released_pipes.append(released_entry)
    logger.info(
        "GMRSA teardown fallback uuid=%s t=%s plugs=%d power_w=%.2f occupied_fsus=%d",
        d_uuid,
        virtual_time,
        released_entry["pluggable_count"],
        released_entry["lightpath_power_w"],
        released_entry["occupied_fsus"],
    )
    return {
        "released": True,
        "event_type": "demand",
        "channel_uuid": d_uuid,
        "released_pipes": released_pipes,
        "scheduled_holdoffs": [],
        "skipped_reused": False,
        "idle_power_added_w": 0.0,
        "idle_power_removed_w": 0.0,
    }


def teardown_idle_pipe(
    channel_uuid: str,
    hold_gen: int,
    virtual_time: float = 0.0,
) -> Dict[str, Any]:
    """Handle PIPE_TEARDOWN: release optical pipe only if still idle with matching hold_gen."""
    from . import helpers

    ch_uuid = str(channel_uuid).strip()
    if not ch_uuid:
        raise ValueError("channel_uuid must be non-empty.")

    req_gen = int(hold_gen)
    pipe = _GMRSA_PIPES_BY_UUID.get(ch_uuid)
    if (
        pipe is None
        or pipe.get("status") != "idle"
        or int(pipe.get("hold_gen", -1)) != req_gen
    ):
        logger.info(
            "GMRSA teardown pipe skipped uuid=%s req_gen=%d cur_status=%s cur_gen=%s t=%s",
            ch_uuid,
            req_gen,
            pipe.get("status") if pipe is not None else "missing",
            pipe.get("hold_gen") if pipe is not None else "none",
            virtual_time,
        )
        return {
            "released": False,
            "event_type": "pipe",
            "channel_uuid": ch_uuid,
            "released_pipes": [],
            "scheduled_holdoffs": [],
            "skipped_reused": True,
            "idle_power_added_w": 0.0,
            "idle_power_removed_w": 0.0,
        }

    td_res = helpers.teardown_lightpath(ch_uuid)
    if not td_res.get("released"):
        return {
            "released": False,
            "not_found": bool(td_res.get("not_found")),
            "error": td_res.get("error"),
            "event_type": "pipe",
            "channel_uuid": ch_uuid,
            "released_pipes": [],
            "scheduled_holdoffs": [],
            "skipped_reused": False,
            "idle_power_added_w": 0.0,
            "idle_power_removed_w": 0.0,
        }

    _unregister_pipe_from_cache(ch_uuid)
    power_w = float(pipe["lightpath_power_w"])
    logger.info(
        "GMRSA teardown pipe released uuid=%s hold_gen=%d t=%s plugs=%d power_w=%.2f occupied_fsus=%d",
        ch_uuid,
        req_gen,
        virtual_time,
        int(pipe["pluggable_count"]),
        power_w,
        int(pipe["occupied_fsus"]),
    )
    return {
        "released": True,
        "event_type": "pipe",
        "channel_uuid": ch_uuid,
        "released_pipes": [{
            "channel_uuid": ch_uuid,
            "pair": list(pipe["pair"]),
            "pluggable_count": int(pipe["pluggable_count"]),
            "lightpath_power_w": power_w,
            "occupied_fsus": int(pipe["occupied_fsus"]),
            "mode_format": pipe["mode_format"],
        }],
        "scheduled_holdoffs": [],
        "skipped_reused": False,
        "idle_power_added_w": 0.0,
        "idle_power_removed_w": power_w,
    }
