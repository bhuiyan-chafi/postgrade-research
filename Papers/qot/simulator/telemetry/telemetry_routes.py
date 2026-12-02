import json
import os
from flask import Blueprint, jsonify
from flask_sock import Sock
from simple_websocket import ConnectionClosed
from .telemetry import (
    collect_telemetry,
    register_client,
    start_telemetry_listener,
    unregister_client,
)

sock = Sock()
telemetry_bp = Blueprint("telemetry", __name__)


@telemetry_bp.record_once
def _setup_telemetry(state) -> None:
    sock.init_app(state.app)
    if os.getenv("FLASK_DEBUG", "1") != "1" or os.getenv("WERKZEUG_RUN_MAIN") == "true":
        start_telemetry_listener()


@telemetry_bp.route("/api/telemetry")
def api_telemetry():
    try:
        return jsonify(collect_telemetry())
    except Exception as err:
        return jsonify({"error": str(err)}), 500


@sock.route("/api/telemetry/ws", bp=telemetry_bp)
def api_telemetry_ws(ws):
    start_telemetry_listener()
    register_client(ws)
    try:
        ws.send(json.dumps(collect_telemetry()))
        while True:
            if ws.receive() is None:
                break
    except ConnectionClosed:
        pass
    finally:
        unregister_client(ws)
