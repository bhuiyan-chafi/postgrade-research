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
