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


def get_physical_resources() -> Dict[str, Any]:
    terminal_types = [t.lower() for t in enums.terminal_types]
    full_bitmap = (1 << enums.slots) - 1
    with db.get_db_cursor() as cur:
        cur.execute(
            """
            SELECT
                COUNT(*) AS total_transceivers,
                COUNT(*) FILTER (WHERE l.bitmap < %s) AS used_transceivers
            FROM links l
            WHERE EXISTS (
                SELECT 1
                FROM device_endpoints e
                JOIN devices d ON e.device_id = d.uuid
                WHERE (e.uuid = l.src_uuid OR e.uuid = l.dst_uuid)
                  AND LOWER(d.type) = ANY(%s)
            );
            """,
            (full_bitmap, terminal_types),
        )
        row = cur.fetchone() or {}

    total_transceivers = int(row.get("total_transceivers") or 0)
    used_transceivers = int(row.get("used_transceivers") or 0)
    return {
        "total_transceivers": total_transceivers,
        "used_transceivers": used_transceivers,
        "available_transceivers": total_transceivers - used_transceivers,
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
    end_cache: Optional[Dict[Tuple[str, str], List[Dict[str, Any]]]] = None,
    mid_cache: Optional[Dict[Tuple[str, str], int]] = None,
) -> int:
    from app import helpers as app_helpers

    G = app_helpers.TOPOLOGY_GRAPH
    if G is None or len(node_path) < 2:
        return 0

    m = len(node_path) - 1
    for i in range(m):
        if not G.has_edge(node_path[i], node_path[i + 1]):
            return 0

    if m == 1:
        avail = [
            d
            for d in G[node_path[0]][node_path[1]].values()
            if d.get("status") != enums.link_status["full"]
        ]
        if not avail:
            return 0
        min_l = min(float(d.get("length", 80.0)) for d in avail)
        return int(
            max(
                d.get("slots", enums.slots)
                for d in avail
                if float(d.get("length", 80.0)) == min_l
            )
        )

    first_key = (node_path[0], node_path[1])
    if end_cache is not None and first_key in end_cache:
        first_avail = end_cache[first_key]
    else:
        first_avail = [
            d
            for d in G[first_key[0]][first_key[1]].values()
            if d.get("status") != enums.link_status["full"]
        ][:8]
        if end_cache is not None:
            end_cache[first_key] = first_avail

    last_key = (node_path[-2], node_path[-1])
    if end_cache is not None and last_key in end_cache:
        last_avail = end_cache[last_key]
    else:
        last_avail = [
            d
            for d in G[last_key[0]][last_key[1]].values()
            if d.get("status") != enums.link_status["full"]
        ][:8]
        if end_cache is not None:
            end_cache[last_key] = last_avail

    if not first_avail or not last_avail:
        return 0

    end_pairs = list(zip(first_avail, last_avail))[:8]
    best_end = min(
        end_pairs,
        key=lambda pair: (
            float(pair[0].get("length", 80.0)) + float(pair[1].get("length", 80.0)),
            -min(
                int(pair[0].get("slots", enums.slots)),
                int(pair[1].get("slots", enums.slots)),
            ),
        ),
    )
    b_slots = min(
        int(best_end[0].get("slots", enums.slots)),
        int(best_end[1].get("slots", enums.slots)),
    )

    for i in range(1, m - 1):
        u, v = node_path[i], node_path[i + 1]
        mid_key = (u, v) if u <= v else (v, u)
        if mid_cache is not None and mid_key in mid_cache:
            mid_slots = mid_cache[mid_key]
        else:
            avail = [
                d
                for d in G[u][v].values()
                if d.get("status") != enums.link_status["full"]
            ]
            if not avail:
                mid_slots = -1
            else:
                min_l = min(float(d.get("length", 80.0)) for d in avail)
                mid_slots = int(
                    max(
                        d.get("slots", enums.slots)
                        for d in avail
                        if float(d.get("length", 80.0)) == min_l
                    )
                )
            if mid_cache is not None:
                mid_cache[mid_key] = mid_slots
        if mid_slots < 0:
            return 0
        if mid_slots < b_slots:
            b_slots = mid_slots

    return b_slots


def get_path_load(
    path: Any,
    _end_cache: Optional[Dict[Tuple[str, str], List[Dict[str, Any]]]] = None,
    _mid_cache: Optional[Dict[Tuple[str, str], int]] = None,
) -> Dict[str, Any]:
    total_slots = enums.slots
    if isinstance(path, (list, tuple)):
        node_path = list(path)
        free_slots = _get_node_path_free_slots(node_path, _end_cache, _mid_cache)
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
    end_cache: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    mid_cache: Dict[Tuple[str, str], int] = {}
    return [get_path_load(p, end_cache, mid_cache) for p in paths if p]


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
        "terminal_nodes": app_helpers.get_terminal_nodes(),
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
