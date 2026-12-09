import json
import select
import threading
import time
from typing import Any, Dict, Set
import psycopg2
import psycopg2.extensions
from app import db
from . import helpers

CHANNEL_NAME = "telemetry_update"
BROADCAST_INTERVAL_SEC = 1.0

_clients: Set[Any] = set()
_lock = threading.Lock()
_listener_started = False
_triggers_ready = False


def collect_telemetry() -> Dict[str, Any]:
    ensure_db_triggers()
    data: Dict[str, Any] = {}
    data.update(helpers.get_network_capacity())
    data.update(helpers.get_physical_resources())
    data.update(helpers.get_media_channel_stats())
    data.update(helpers.get_top_loaded_paths(limit=20))
    return data


def ensure_db_triggers() -> None:
    global _triggers_ready
    if _triggers_ready:
        return
    with _lock:
        if _triggers_ready:
            return
        with db.get_db_cursor(commit=True) as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS media_channel_counters (
                    id SMALLINT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
                    active_count BIGINT NOT NULL DEFAULT 0,
                    inactive_count BIGINT NOT NULL DEFAULT 0,
                    failed_count BIGINT NOT NULL DEFAULT 0,
                    active_bitrate_gbps NUMERIC(20, 2) NOT NULL DEFAULT 0.00
                );

                INSERT INTO media_channel_counters (
                    id, active_count, inactive_count, failed_count, active_bitrate_gbps
                )
                SELECT
                    1,
                    COUNT(*) FILTER (WHERE status = 'active'),
                    COUNT(*) FILTER (WHERE status = 'inactive'),
                    COUNT(*) FILTER (WHERE status = 'failed'),
                    COALESCE(SUM(bitrate) FILTER (WHERE status = 'active'), 0.00)
                FROM media_channels
                WHERE NOT EXISTS (SELECT 1 FROM media_channel_counters WHERE id = 1)
                ON CONFLICT (id) DO NOTHING;

                CREATE OR REPLACE FUNCTION notify_telemetry_update()
                RETURNS trigger AS $$
                BEGIN
                    PERFORM pg_notify('telemetry_update', TG_TABLE_NAME);
                    RETURN NULL;
                END;
                $$ LANGUAGE plpgsql;

                CREATE OR REPLACE FUNCTION trg_fn_mc_insert()
                RETURNS trigger AS $$
                BEGIN
                    UPDATE media_channel_counters
                    SET active_count = active_count + s.act,
                        inactive_count = inactive_count + s.inact,
                        failed_count = failed_count + s.fail,
                        active_bitrate_gbps = active_bitrate_gbps + s.act_br
                    FROM (
                        SELECT
                            COUNT(*) FILTER (WHERE status = 'active') AS act,
                            COUNT(*) FILTER (WHERE status = 'inactive') AS inact,
                            COUNT(*) FILTER (WHERE status = 'failed') AS fail,
                            COALESCE(SUM(bitrate) FILTER (WHERE status = 'active'), 0.00) AS act_br
                        FROM new_rows
                    ) s
                    WHERE id = 1;
                    PERFORM pg_notify('telemetry_update', 'media_channels');
                    RETURN NULL;
                END;
                $$ LANGUAGE plpgsql;

                CREATE OR REPLACE FUNCTION trg_fn_mc_update()
                RETURNS trigger AS $$
                BEGIN
                    UPDATE media_channel_counters
                    SET active_count = active_count - o.act + n.act,
                        inactive_count = inactive_count - o.inact + n.inact,
                        failed_count = failed_count - o.fail + n.fail,
                        active_bitrate_gbps = active_bitrate_gbps - o.act_br + n.act_br
                    FROM (
                        SELECT
                            COUNT(*) FILTER (WHERE status = 'active') AS act,
                            COUNT(*) FILTER (WHERE status = 'inactive') AS inact,
                            COUNT(*) FILTER (WHERE status = 'failed') AS fail,
                            COALESCE(SUM(bitrate) FILTER (WHERE status = 'active'), 0.00) AS act_br
                        FROM old_rows
                    ) o,
                    (
                        SELECT
                            COUNT(*) FILTER (WHERE status = 'active') AS act,
                            COUNT(*) FILTER (WHERE status = 'inactive') AS inact,
                            COUNT(*) FILTER (WHERE status = 'failed') AS fail,
                            COALESCE(SUM(bitrate) FILTER (WHERE status = 'active'), 0.00) AS act_br
                        FROM new_rows
                    ) n
                    WHERE id = 1;
                    PERFORM pg_notify('telemetry_update', 'media_channels');
                    RETURN NULL;
                END;
                $$ LANGUAGE plpgsql;

                CREATE OR REPLACE FUNCTION trg_fn_mc_delete()
                RETURNS trigger AS $$
                BEGIN
                    UPDATE media_channel_counters
                    SET active_count = active_count - o.act,
                        inactive_count = inactive_count - o.inact,
                        failed_count = failed_count - o.fail,
                        active_bitrate_gbps = active_bitrate_gbps - o.act_br
                    FROM (
                        SELECT
                            COUNT(*) FILTER (WHERE status = 'active') AS act,
                            COUNT(*) FILTER (WHERE status = 'inactive') AS inact,
                            COUNT(*) FILTER (WHERE status = 'failed') AS fail,
                            COALESCE(SUM(bitrate) FILTER (WHERE status = 'active'), 0.00) AS act_br
                        FROM old_rows
                    ) o
                    WHERE id = 1;
                    PERFORM pg_notify('telemetry_update', 'media_channels');
                    RETURN NULL;
                END;
                $$ LANGUAGE plpgsql;

                CREATE OR REPLACE FUNCTION trg_fn_mc_truncate()
                RETURNS trigger AS $$
                BEGIN
                    UPDATE media_channel_counters
                    SET active_count = 0,
                        inactive_count = 0,
                        failed_count = 0,
                        active_bitrate_gbps = 0.00
                    WHERE id = 1;
                    PERFORM pg_notify('telemetry_update', 'media_channels');
                    RETURN NULL;
                END;
                $$ LANGUAGE plpgsql;

                DROP TRIGGER IF EXISTS trg_media_channels_telemetry ON media_channels;

                DO $$
                BEGIN
                    IF NOT EXISTS (
                        SELECT 1 FROM pg_trigger WHERE tgname = 'trg_links_telemetry'
                    ) THEN
                        CREATE TRIGGER trg_links_telemetry
                        AFTER INSERT OR UPDATE OR DELETE OR TRUNCATE ON links
                        FOR EACH STATEMENT EXECUTE FUNCTION notify_telemetry_update();
                    END IF;

                    IF NOT EXISTS (
                        SELECT 1 FROM pg_trigger WHERE tgname = 'trg_mc_insert'
                    ) THEN
                        CREATE TRIGGER trg_mc_insert
                        AFTER INSERT ON media_channels
                        REFERENCING NEW TABLE AS new_rows
                        FOR EACH STATEMENT EXECUTE FUNCTION trg_fn_mc_insert();
                    END IF;

                    IF NOT EXISTS (
                        SELECT 1 FROM pg_trigger WHERE tgname = 'trg_mc_update'
                    ) THEN
                        CREATE TRIGGER trg_mc_update
                        AFTER UPDATE ON media_channels
                        REFERENCING OLD TABLE AS old_rows NEW TABLE AS new_rows
                        FOR EACH STATEMENT EXECUTE FUNCTION trg_fn_mc_update();
                    END IF;

                    IF NOT EXISTS (
                        SELECT 1 FROM pg_trigger WHERE tgname = 'trg_mc_delete'
                    ) THEN
                        CREATE TRIGGER trg_mc_delete
                        AFTER DELETE ON media_channels
                        REFERENCING OLD TABLE AS old_rows
                        FOR EACH STATEMENT EXECUTE FUNCTION trg_fn_mc_delete();
                    END IF;

                    IF NOT EXISTS (
                        SELECT 1 FROM pg_trigger WHERE tgname = 'trg_mc_truncate'
                    ) THEN
                        CREATE TRIGGER trg_mc_truncate
                        AFTER TRUNCATE ON media_channels
                        FOR EACH STATEMENT EXECUTE FUNCTION trg_fn_mc_truncate();
                    END IF;
                END
                $$;
                """
            )
        _triggers_ready = True


def register_client(ws: Any) -> None:
    with _lock:
        _clients.add(ws)


def unregister_client(ws: Any) -> None:
    with _lock:
        _clients.discard(ws)


def broadcast_telemetry() -> None:
    with _lock:
        clients = list(_clients)
    if not clients:
        return

    message = json.dumps(collect_telemetry())
    stale = []
    for ws in clients:
        try:
            ws.send(message)
        except Exception:
            stale.append(ws)

    if stale:
        with _lock:
            for ws in stale:
                _clients.discard(ws)


def _listen_loop() -> None:
    while True:
        conn = None
        try:
            ensure_db_triggers()
            conn = psycopg2.connect(
                host=db.DB_HOST,
                port=db.DB_PORT,
                dbname=db.DB_NAME,
                user=db.DB_USER,
                password=db.DB_PASSWORD,
            )
            conn.set_isolation_level(
                psycopg2.extensions.ISOLATION_LEVEL_AUTOCOMMIT)
            with conn.cursor() as cur:
                cur.execute(f"LISTEN {CHANNEL_NAME};")

            last_broadcast = 0.0
            pending = False
            while True:
                timeout = (
                    max(0.0, BROADCAST_INTERVAL_SEC - (time.monotonic() - last_broadcast))
                    if pending
                    else 5.0
                )
                ready, _, _ = select.select([conn], [], [], timeout)
                if ready:
                    conn.poll()
                    if conn.notifies:
                        conn.notifies.clear()
                        pending = True

                if pending and (time.monotonic() - last_broadcast) >= BROADCAST_INTERVAL_SEC:
                    conn.poll()
                    conn.notifies.clear()
                    broadcast_telemetry()
                    last_broadcast = time.monotonic()
                    pending = False
        except Exception:
            time.sleep(2.0)
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass


def start_telemetry_listener() -> None:
    global _listener_started
    with _lock:
        if _listener_started:
            return
        _listener_started = True

    thread = threading.Thread(
        target=_listen_loop, name="telemetry-listener", daemon=True
    )
    thread.start()
