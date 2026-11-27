"""
Database access module for Optical Network Simulator.
Handles connection management and queries for devices, endpoints, and links.
"""

import os
import logging
from contextlib import contextmanager
from typing import Dict, List, Optional, Any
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

_pool: Optional[pool.SimpleConnectionPool] = None


def get_connection_pool() -> pool.SimpleConnectionPool:
    """Initialize or return the existing connection pool."""
    global _pool
    if _pool is None or _pool.closed:
        logger.info("Initializing PostgreSQL connection pool to %s:%s/%s",
                    DB_HOST, DB_PORT, DB_NAME)
        _pool = pool.SimpleConnectionPool(
            minconn=1,
            maxconn=10,
            host=DB_HOST,
            port=DB_PORT,
            dbname=DB_NAME,
            user=DB_USER,
            password=DB_PASSWORD
        )
    return _pool


@contextmanager
def get_db_cursor(commit: bool = False):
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
