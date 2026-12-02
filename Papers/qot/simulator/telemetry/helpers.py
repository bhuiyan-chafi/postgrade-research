from typing import Any, Dict
from app import db, enums


def get_total_topological_capacity() -> Dict[str, Any]:
    line_types = [t.lower() for t in enums.line_link_types]
    with db.get_db_cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) AS count FROM links WHERE LOWER(type) = ANY(%s);",
            (line_types,),
        )
        row = cur.fetchone() or {}

    total_line_links = int(row.get("count") or 0)
    capacity_hz = total_line_links * enums.min_slot_granularity * enums.slots
    return {
        "total_line_links": total_line_links,
        "total_topological_capacity_hz": capacity_hz,
        "total_topological_capacity_thz": round(capacity_hz / 1e12, 2),
    }
