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


def collect_telemetry() -> Dict[str, Any]:
    return helpers.get_network_capacity()


def ensure_db_triggers() -> None:
    with db.get_db_cursor(commit=True) as cur:
        cur.execute(
            """
            CREATE OR REPLACE FUNCTION notify_telemetry_update()
            RETURNS trigger AS $$
            BEGIN
                PERFORM pg_notify('telemetry_update', TG_TABLE_NAME);
                RETURN NULL;
            END;
            $$ LANGUAGE plpgsql;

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
                    SELECT 1 FROM pg_trigger WHERE tgname = 'trg_media_channels_telemetry'
                ) THEN
                    CREATE TRIGGER trg_media_channels_telemetry
                    AFTER INSERT OR UPDATE OR DELETE OR TRUNCATE ON media_channels
                    FOR EACH STATEMENT EXECUTE FUNCTION notify_telemetry_update();
                END IF;
            END
            $$;
            """
        )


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
