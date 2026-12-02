"""
Database access module for Optical Network Simulator.
Handles connection management and queries for devices, endpoints, and links.
"""

import os
import logging
import threading
import uuid
from contextlib import contextmanager
from typing import Dict, Iterator, List, Optional, Any
import psycopg2
from psycopg2 import pool
from psycopg2.extras import RealDictCursor
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("db.py")

DB_HOST = os.getenv("POSTGRES_HOST", "localhost")
DB_PORT = int(os.getenv("POSTGRES_PORT", "5432"))
DB_NAME = os.getenv("POSTGRES_DB", "qot_paper")
DB_USER = os.getenv("POSTGRES_USER", "qot_user")
DB_PASSWORD = os.getenv("POSTGRES_PASSWORD", "qot_password")

_pool: Optional[pool.ThreadedConnectionPool] = None
_pool_lock = threading.Lock()


def get_connection_pool() -> pool.ThreadedConnectionPool:
    """Initialize or return the existing thread-safe connection pool."""
    global _pool
    if _pool is None or _pool.closed:
        with _pool_lock:
            if _pool is None or _pool.closed:
                # logger.info("Initializing PostgreSQL connection pool to %s:%s/%s",
                #             DB_HOST, DB_PORT, DB_NAME)
                _pool = pool.ThreadedConnectionPool(
                    minconn=1,
                    maxconn=20,
                    host=DB_HOST,
                    port=DB_PORT,
                    dbname=DB_NAME,
                    user=DB_USER,
                    password=DB_PASSWORD
                )
    return _pool


@contextmanager
def get_db_cursor(commit: bool = False) -> Iterator[Any]:
    """Context manager yielding a RealDictCursor from the pool."""
    p = get_connection_pool()
    conn = p.getconn()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            yield cur
        if commit:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        p.putconn(conn)


def check_health() -> Dict[str, Any]:
    """Verify database connectivity."""
    try:
        with get_db_cursor() as cur:
            cur.execute(
                "SELECT 1 AS status, current_database() AS db, version() AS ver;")
            row = cur.fetchone()
            return {
                "healthy": True,
                "database": row["db"] if row else DB_NAME,
                "version": row["ver"] if row else ""
            }
    except Exception as err:
        logger.error("Database health check failed: %s", err)
        return {
            "healthy": False,
            "error": str(err),
            "database": DB_NAME
        }


def get_devices() -> List[Dict[str, Any]]:
    """Retrieve all devices along with their endpoint count breakdown."""
    query = """
        SELECT
            d.uuid,
            d.name,
            d.type,
            d.model,
            COUNT(e.uuid) AS total_endpoints,
            COUNT(CASE WHEN e.type = 'och' THEN 1 END) AS och_count,
            COUNT(CASE WHEN e.type = 'oms' THEN 1 END) AS oms_count
        FROM devices d
        LEFT JOIN device_endpoints e ON d.uuid = e.device_id
        GROUP BY d.uuid, d.name, d.type, d.model
        ORDER BY d.name;
    """
    with get_db_cursor() as cur:
        cur.execute(query)
        rows = cur.fetchall()
        return [dict(r) for r in rows]


def get_endpoints(device_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """Retrieve endpoints, optionally filtered by device_id."""
    query = """
        SELECT
            e.uuid,
            e.device_id,
            d.name AS device_name,
            d.type AS device_type,
            e.name AS endpoint_name,
            e.type AS endpoint_type,
            e.enabled
        FROM device_endpoints e
        JOIN devices d ON e.device_id = d.uuid
    """
    params = []
    if device_id:
        query += " WHERE e.device_id = %s"
        params.append(device_id)
    query += " ORDER BY d.name, e.type, e.name;"

    with get_db_cursor() as cur:
        cur.execute(query, params)
        rows = cur.fetchall()
        return [dict(r) for r in rows]


def get_links() -> List[Dict[str, Any]]:
    """Retrieve all 35 links joined with source and destination details."""
    query = """
        SELECT
            l.uuid,
            l.name,
            l.type AS link_type,
            l.length,
            l.bitmap,
            src_e.name AS src_endpoint,
            src_d.name AS src_device,
            src_d.type AS src_device_type,
            dst_e.name AS dst_endpoint,
            dst_d.name AS dst_device,
            dst_d.type AS dst_device_type
        FROM links l
        JOIN device_endpoints src_e ON l.src_uuid = src_e.uuid
        JOIN devices src_d ON src_e.device_id = src_d.uuid
        JOIN device_endpoints dst_e ON l.dst_uuid = dst_e.uuid
        JOIN devices dst_d ON dst_e.device_id = dst_d.uuid
        ORDER BY l.type, l.name;
    """
    with get_db_cursor() as cur:
        cur.execute(query)
        rows = cur.fetchall()
        result = []
        for r in rows:
            item = dict(r)
            # Ensure length is a float
            try:
                item["length"] = float(item.get("length") or 0.0)
            except Exception:
                item["length"] = 80.0
            # Calculate available FSUs from 384-bit integer
            try:
                bm_int = int(item["bitmap"])
                avail_fsus = bin(bm_int).count("1")
                item["available_fsus"] = min(avail_fsus, 384)
                item["total_fsus"] = 384
                item["occupancy_pct"] = round(
                    (384 - item["available_fsus"]) / 384 * 100, 2)
            except Exception:
                item["available_fsus"] = 384
                item["total_fsus"] = 384
                item["occupancy_pct"] = 0.0
            result.append(item)
        return result


def get_lightpath_stats() -> Dict[str, int]:
    query = """
        SELECT
            COUNT(CASE WHEN status = 'active' THEN 1 END) AS active,
            COUNT(CASE WHEN status = 'inactive' THEN 1 END) AS inactive,
            COUNT(CASE WHEN status = 'failed' THEN 1 END) AS failed
        FROM media_channels;
    """
    with get_db_cursor() as cur:
        cur.execute(query)
        row = cur.fetchone() or {}
        return {
            "active": int(row.get("active") or 0),
            "inactive": int(row.get("inactive") or 0),
            "failed": int(row.get("failed") or 0),
        }


def search_lightpaths(search: str = "", limit: int = 20) -> List[Dict[str, Any]]:
    query = """
        SELECT uuid, name, source, destination, bitrate, slots, bandwidth, channel_aggregated, status
        FROM media_channels
        WHERE (%s = '' OR name ILIKE %s)
        ORDER BY created_at DESC, name ASC
        LIMIT %s;
    """
    pattern = f"%{search.strip()}%"
    with get_db_cursor() as cur:
        cur.execute(query, (search.strip(), pattern, limit))
        rows = cur.fetchall()
        return [
            {
                "uuid": str(r["uuid"]),
                "name": r["name"],
                "source": r["source"],
                "destination": r["destination"],
                "bitrate": float(r["bitrate"]),
                "slots": int(r["slots"]),
                "bandwidth": float(r["bandwidth"]),
                "channel_aggregated": int(r["channel_aggregated"]),
                "status": r["status"],
            }
            for r in rows
        ]


def get_lightpath_detail(channel_uuid: str) -> Optional[Dict[str, Any]]:
    with get_db_cursor() as cur:
        cur.execute(
            """
            SELECT uuid, name, source, destination, bitrate, slots, bandwidth,
                   channel_aggregated, status, created_at
            FROM media_channels
            WHERE uuid = %s;
            """,
            (channel_uuid,),
        )
        ch = cur.fetchone()
        if not ch:
            return None

        cur.execute(
            """
            SELECT uuid, channel_id, source, destination, path, slots,
                   starting_index, required_gsnr, calculated_gsnr,
                   central_frequency, created_at
            FROM channel_paths
            WHERE channel_id = %s
            ORDER BY starting_index ASC, created_at ASC;
            """,
            (channel_uuid,),
        )
        paths = cur.fetchall()

    return {
        "lightpath": {
            "uuid": str(ch["uuid"]),
            "name": ch["name"],
            "source": ch["source"],
            "destination": ch["destination"],
            "bitrate": float(ch["bitrate"]),
            "slots": int(ch["slots"]),
            "bandwidth": float(ch["bandwidth"]),
            "channel_aggregated": int(ch["channel_aggregated"]),
            "status": ch["status"],
            "created_at": ch["created_at"].isoformat() if ch.get("created_at") else None,
        },
        "paths": [
            {
                "uuid": str(p["uuid"]),
                "channel_id": str(p["channel_id"]),
                "source": p["source"],
                "destination": p["destination"],
                "path": list(p["path"] or []),
                "slots": int(p["slots"]),
                "starting_index": int(p["starting_index"]),
                "required_gsnr": float(p["required_gsnr"]),
                "calculated_gsnr": float(p["calculated_gsnr"]),
                "central_frequency": float(p["central_frequency"]),
                "created_at": p["created_at"].isoformat() if p.get("created_at") else None,
            }
            for p in paths
        ],
    }


def commit_lightpath(
    link_bitmaps: Dict[str, int],
    channel_data: Dict[str, Any],
    path_records: List[Dict[str, Any]],
) -> str:
    with get_db_cursor(commit=True) as cur:
        for link_uuid, new_bitmap in link_bitmaps.items():
            cur.execute(
                "UPDATE links SET bitmap = %s WHERE uuid = %s;",
                (new_bitmap, link_uuid),
            )

        cur.execute(
            """
            INSERT INTO media_channels (
                name, source, destination, bitrate, slots, bandwidth, channel_aggregated, status
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING uuid;
            """,
            (
                channel_data["name"],
                channel_data["source"],
                channel_data["destination"],
                channel_data["bitrate"],
                channel_data["slots"],
                channel_data["bandwidth"],
                channel_data["channel_aggregated"],
                channel_data["status"],
            ),
        )
        channel_uuid = str(cur.fetchone()["uuid"])

        for rec in path_records:
            cur.execute(
                """
                INSERT INTO channel_paths (
                    channel_id, source, destination, path, slots, starting_index,
                    required_gsnr, calculated_gsnr, central_frequency
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s);
                """,
                (
                    channel_uuid,
                    rec["source"],
                    rec["destination"],
                    rec["path"],
                    rec["slots"],
                    rec["starting_index"],
                    rec["required_gsnr"],
                    rec["calculated_gsnr"],
                    rec["central_frequency"],
                ),
            )

    return channel_uuid


def record_failed_lightpath(src: str, dst: str, bitrate_gbps: float) -> str:
    channel_name = f"LP-{src}-{dst}-{int(bitrate_gbps)}G-{uuid.uuid4().hex[:6]}"
    with get_db_cursor(commit=True) as cur:
        cur.execute(
            """
            INSERT INTO media_channels (
                name, source, destination, bitrate, slots, bandwidth, channel_aggregated, status
            )
            VALUES (%s, %s, %s, %s, 0, 0.00, 1, 'failed')
            RETURNING uuid;
            """,
            (channel_name, src, dst, bitrate_gbps),
        )
        return str(cur.fetchone()["uuid"])


def get_lightpath_for_teardown(channel_uuid: str) -> Optional[Dict[str, Any]]:
    with get_db_cursor() as cur:
        cur.execute(
            "SELECT uuid, status FROM media_channels WHERE uuid = %s;",
            (channel_uuid,),
        )
        ch = cur.fetchone()
        if not ch:
            return None

        cur.execute(
            """
            SELECT path, slots, starting_index
            FROM channel_paths
            WHERE channel_id = %s;
            """,
            (channel_uuid,),
        )
        paths = cur.fetchall()

    return {
        "uuid": str(ch["uuid"]),
        "status": ch["status"],
        "paths": [
            {
                "path": list(p["path"] or []),
                "slots": int(p["slots"]),
                "starting_index": int(p["starting_index"]),
            }
            for p in paths
        ],
    }


def release_lightpath(channel_uuid: str, link_bitmaps: Dict[str, int]) -> None:
    with get_db_cursor(commit=True) as cur:
        for link_uuid, new_bitmap in link_bitmaps.items():
            cur.execute(
                "UPDATE links SET bitmap = %s WHERE uuid = %s;",
                (new_bitmap, link_uuid),
            )
        cur.execute(
            "UPDATE media_channels SET status = 'inactive' WHERE uuid = %s;",
            (channel_uuid,),
        )
