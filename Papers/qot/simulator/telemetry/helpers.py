from typing import Any, Dict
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
        "total_topological_capacity_hz": total_capacity_hz,
        "total_topological_capacity_thz": round(total_capacity_hz / 1e12, 3),
        "blocked_slots": blocked_slots,
        "consumed_capacity_hz": consumed_capacity_hz,
        "consumed_capacity_thz": round(consumed_capacity_hz / 1e12, 3),
        "consumed_capacity_pct": round(consumed_capacity_pct, 3),
    }
