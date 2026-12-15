from typing import Any, Dict, List, Optional, Tuple
from app import db, enums


def get_network_capacity() -> Dict[str, Any]:
    line_types = [t.lower() for t in enums.line_link_types]
    with db.get_db_cursor() as cur:
        cur.execute(
            "SELECT bitmap FROM links WHERE LOWER(type) = ANY(%s);",
            (line_types,),
        )
        rows = cur.fetchall() or []

    total_line_links = len(rows)
    total_slots = total_line_links * enums.slots
    blocked_slots = 0
    for row in rows:
        bm = row.get("bitmap")
        free_slots = enums.slots if bm is None else min(int(bm).bit_count(), enums.slots)
        blocked_slots += enums.slots - free_slots

    total_capacity_hz = total_slots * enums.min_slot_granularity
    consumed_capacity_hz = blocked_slots * enums.min_slot_granularity
    consumed_capacity_pct = (
        (consumed_capacity_hz / total_capacity_hz) * 100.0
        if total_capacity_hz > 0
        else 0.0
    )

    return {
        "total_line_links": total_line_links,
        "total_slots": total_slots,
        "total_topological_capacity_hz": total_capacity_hz,
        "total_topological_capacity_thz": round(total_capacity_hz / 1e12, 3),
        "blocked_slots": blocked_slots,
        "available_slots": total_slots - blocked_slots,
        "consumed_capacity_hz": consumed_capacity_hz,
        "consumed_capacity_thz": round(consumed_capacity_hz / 1e12, 3),
        "consumed_capacity_pct": round(consumed_capacity_pct, 3),
    }


def get_media_channel_stats() -> Dict[str, Any]:
    with db.get_db_cursor() as cur:
        cur.execute(
            """
            SELECT active_count, inactive_count, failed_count, active_bitrate_gbps
            FROM media_channel_counters
            WHERE id = 1;
            """
        )
        row = cur.fetchone() or {}

    active_gbps = float(row.get("active_bitrate_gbps") or 0.0)
    return {
        "active_lightpaths": int(row.get("active_count") or 0),
        "inactive_lightpaths": int(row.get("inactive_count") or 0),
        "blocked_lightpaths": int(row.get("failed_count") or 0),
        "active_bitrate_gbps": round(active_gbps, 2),
        "active_bitrate_tbps": round(active_gbps / 1000.0, 3),
    }


def _get_node_path_free_slots(
    node_path: List[str],
    hop_cache: Optional[Dict[Tuple[str, str], int]] = None,
) -> int:
    from app import helpers as app_helpers

    G = app_helpers.TOPOLOGY_GRAPH
    if G is None or len(node_path) < 2:
        return 0

    b_slots = enums.slots
    for i in range(len(node_path) - 1):
        u, v = node_path[i], node_path[i + 1]
        if not G.has_edge(u, v):
            return 0
        hop_key = (u, v) if u <= v else (v, u)
        if hop_cache is not None and hop_key in hop_cache:
            hop_slots = hop_cache[hop_key]
        else:
            avail = [
                d
                for d in G[u][v].values()
                if d.get("status") != enums.link_status["full"]
            ]
            if not avail:
                hop_slots = 0
            else:
                min_l = min(float(d.get("length", 80.0)) for d in avail)
                hop_slots = int(
                    max(
                        d.get("slots", enums.slots)
                        for d in avail
                        if float(d.get("length", 80.0)) == min_l
                    )
                )
            if hop_cache is not None:
                hop_cache[hop_key] = hop_slots
        if hop_slots == 0:
            return 0
        if hop_slots < b_slots:
            b_slots = hop_slots

    return b_slots


def get_path_load(
    path: Any,
    _hop_cache: Optional[Dict[Tuple[str, str], int]] = None,
) -> Dict[str, Any]:
    total_slots = enums.slots
    if isinstance(path, (list, tuple)):
        node_path = list(path)
        free_slots = _get_node_path_free_slots(node_path, _hop_cache)
    else:
        node_path = list(path.get("node_path") or [])
        free_slots = int(path.get("bottleneck_slots", total_slots))

    free_slots = max(0, min(free_slots, total_slots))
    consumed_slots = total_slots - free_slots
    load_pct = (consumed_slots / total_slots) * 100.0 if total_slots > 0 else 0.0

    return {
        "source": node_path[0] if node_path else "",
        "destination": node_path[-1] if node_path else "",
        "node_path": node_path,
        "hops_count": max(0, len(node_path) - 1),
        "total_slots": total_slots,
        "free_slots": free_slots,
        "consumed_slots": consumed_slots,
        "load_pct": round(load_pct, 2),
    }


def get_paths_load(paths: List[Any]) -> List[Dict[str, Any]]:
    hop_cache: Dict[Tuple[str, str], int] = {}
    return [get_path_load(p, hop_cache) for p in paths if p]


def _get_ranked_path_loads() -> List[Dict[str, Any]]:
    from app import helpers as app_helpers

    loads = get_paths_load(app_helpers.get_cached_topology_paths())
    loads.sort(
        key=lambda p: (
            -p["consumed_slots"],
            -p["hops_count"],
            p["source"],
            p["destination"],
        )
    )
    for idx, item in enumerate(loads, start=1):
        item["rank"] = idx
    return loads


def get_top_loaded_paths(limit: int = 20) -> Dict[str, Any]:
    from app import helpers as app_helpers

    loads = _get_ranked_path_loads()
    return {
        "nodes": app_helpers.get_topology_nodes(),
        "total_cached_paths": len(loads),
        "top_loaded_paths": loads[:limit],
    }


def get_pair_path_load(src: str, dst: str) -> Optional[Dict[str, Any]]:
    src = src.strip()
    dst = dst.strip()
    if not src or not dst or src == dst:
        raise ValueError("Distinct source and destination are required.")

    for item in _get_ranked_path_loads():
        if item["source"] == src and item["destination"] == dst:
            return item
        if item["source"] == dst and item["destination"] == src:
            return {
                **item,
                "source": src,
                "destination": dst,
                "node_path": list(reversed(item["node_path"])),
            }
    return None
