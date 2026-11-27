import logging
from flask import Blueprint, render_template, jsonify, request
from . import db
from . import helpers
from . import qot
from . import qot_engine

logger = logging.getLogger("routes.py")
bp = Blueprint("main", __name__)


@bp.route("/")
def index():
    """Main dashboard page."""
    health = db.check_health()
    devices = []
    links = []
    stats = {
        "devices_count": 0,
        "endpoints_count": 0,
        "links_count": 0,
        "och_links_count": 0,
        "oms_links_count": 0,
    }

    if health.get("healthy"):
        try:
            devices = db.get_devices()
            links = db.get_links()
            endpoints = db.get_endpoints()

            stats["devices_count"] = len(devices)
            stats["endpoints_count"] = len(endpoints)
            stats["links_count"] = len(links)
            stats["och_links_count"] = sum(
                1 for l in links if l.get("link_type") == "och")
            stats["oms_links_count"] = sum(
                1 for l in links if l.get("link_type") == "oms")
        except Exception as err:
            health["healthy"] = False
            health["error"] = f"Failed to fetch data: {err}"

    return render_template(
        "index.html",
        health=health,
        stats=stats,
        devices=devices,
        links=links
    )


@bp.route("/api/health")
def api_health():
    """Healthcheck endpoint returning DB connectivity status."""
    status = db.check_health()
    status_code = 200 if status.get("healthy") else 503
    return jsonify(status), status_code


@bp.route("/api/simulate", methods=["GET", "POST"])
def api_simulate():

    try:
        if request.method == "POST":
            data = request.get_json(silent=True) or {}
            bitrate_gbps = data.get("bitrate", 0)
            src = data.get("src", "")
            dst = data.get("dst", "")
        bitrate = float(bitrate_gbps) * 1e9
        logger.info(f"Simulating for {src}->{dst} with {bitrate_gbps}Gbps")
        # sending for path computation
        path_result = helpers.compute_path(
            src=src,
            dst=dst,
            bit_rate=bitrate
        )

        selected_path = path_result.get("selected_path")
        if not selected_path:
            return jsonify({
                "status": "FAILED",
                "error": f"No physical path found between '{src}' and '{dst}'."
            }), 404

        qot_data = selected_path.get("qot", {})
        sim_status = "FAILED" if qot_data.get("error") else "SUCCESS"

        simulation_payload = {
            "status": sim_status,
            "demand": {
                "source": src,
                "destination": dst,
                "requested_bitrate_gbps": float(bitrate_gbps)
            },
            "path": {
                "path_id": selected_path.get("path_id"),
                "node_path": selected_path.get("node_path"),
                "hops_count": selected_path.get("hops_count"),
                "total_length_km": selected_path.get("total_length"),
                "bottleneck_slots": selected_path.get("bottleneck_slots"),
                "display": selected_path.get("display"),
                "hops": selected_path.get("hops", [])
            },
            "qot": qot_data
        }

        return jsonify(simulation_payload)

    except ValueError as err:
        return jsonify({"status": "FAILED", "error": str(err)}), 400
    except Exception as err:
        return jsonify({"status": "FAILED", "error": str(err)}), 500
