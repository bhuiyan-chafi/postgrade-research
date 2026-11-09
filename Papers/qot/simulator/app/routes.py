"""
HTTP routes and API endpoints for Optical Network Simulator.
"""

from flask import Blueprint, render_template, jsonify, request
from . import db
from . import helpers
from . import qot
from . import qot_engine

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


@bp.route("/api/devices")
def api_devices():
    """API endpoint returning all network devices."""
    try:
        devices = db.get_devices()
        return jsonify({"count": len(devices), "devices": devices})
    except Exception as err:
        return jsonify({"error": str(err)}), 500


@bp.route("/api/endpoints")
def api_endpoints():
    """API endpoint returning endpoints, optionally filtered by device_id."""
    device_id = request.args.get("device_id")
    try:
        endpoints = db.get_endpoints(device_id=device_id)
        return jsonify({"count": len(endpoints), "endpoints": endpoints})
    except Exception as err:
        return jsonify({"error": str(err)}), 500


@bp.route("/api/links")
def api_links():
    """API endpoint returning all 35 links and their spectrum occupancy."""
    try:
        links = db.get_links()
        return jsonify({"count": len(links), "links": links})
    except Exception as err:
        return jsonify({"error": str(err)}), 500


@bp.route("/api/cache")
def api_cache():
    """API endpoint returning the in-memory graph cache list of tuples."""
    cache = helpers.get_graph_cache()
    formatted = [
        {
            "src": c[0],
            "dst": c[1],
            "src_port": c[2],
            "dst_port": c[3],
            "slots": c[4]
        }
        for c in cache
    ]
    return jsonify({
        "count": len(cache),
        "raw_tuples": cache,
        "cache": formatted
    })


@bp.route("/api/paths")
def api_paths():
    """API endpoint computing candidate node paths and expanded parallel paths without DB lookup."""
    src = request.args.get("src", "pop-london")
    dst = request.args.get("dst", "pop-paris")
    bit_rate_gbps = request.args.get("bit_rate_gbps", default=None, type=float)
    target_mode = request.args.get("mode", default=None, type=str)
    bit_rate = (bit_rate_gbps * 1e9) if bit_rate_gbps else 800e9

    try:
        result = helpers.compute_path(
            src=src,
            dst=dst,
            bit_rate=bit_rate,
            target_mode=target_mode
        )
        return jsonify(result)
    except ValueError as err:
        return jsonify({"error": str(err)}), 400
    except Exception as err:
        return jsonify({"error": str(err)}), 500


@bp.route("/api/qot", methods=["GET", "POST"])
def api_qot():
    """API endpoint evaluating Quality of Transmission (QoT) for the least bottleneck path or custom path."""
    try:
        if request.method == "POST":
            data = request.get_json() or {}
            path_obj = data.get("path")
            bit_rate_gbps = data.get("bit_rate_gbps")
            target_mode = data.get("mode")
            bit_rate = (float(bit_rate_gbps) * 1e9) if bit_rate_gbps else 800e9

            if not path_obj:
                src = data.get("src", "pop-london")
                dst = data.get("dst", "pop-paris")
                path_res = helpers.compute_path(src=src, dst=dst, bit_rate=bit_rate, target_mode=target_mode)
                return jsonify(path_res.get("selected_path", {}).get("qot", {}))

            qot_res = qot.quality_of_transmission(path_obj, bit_rate=bit_rate, target_mode=target_mode)
            return jsonify(qot_res)
        else:
            src = request.args.get("src", "pop-london")
            dst = request.args.get("dst", "pop-paris")
            bit_rate_gbps = request.args.get("bit_rate_gbps", default=None, type=float)
            target_mode = request.args.get("mode", default=None, type=str)
            bit_rate = (bit_rate_gbps * 1e9) if bit_rate_gbps else 800e9

            path_res = helpers.compute_path(src=src, dst=dst, bit_rate=bit_rate, target_mode=target_mode)
            selected = path_res.get("selected_path")
            if not selected:
                return jsonify({"error": f"No path found between {src} and {dst}"}), 404
            return jsonify(selected.get("qot", {}))
    except Exception as err:
        return jsonify({"is_feasible": False, "error": str(err)}), 500


@bp.route("/api/gnpy/status")
def api_gnpy_status():
    """API endpoint checking GNPy library availability and equipment configuration loading."""
    try:
        status = qot_engine.check_gnpy_status()
        return jsonify(status)
    except Exception as err:
        return jsonify({"available": False, "error": str(err)}), 500


@bp.route("/api/simulate", methods=["GET", "POST"])
def api_simulate():
    """API endpoint to run an optical transmission simulation.

    Accepts bitrate (in Gbps), src, dst, and optional mode.
    Selects least-bottleneck path, translates topology to GNPy,
    evaluates physical QoT, and returns full simulation report.
    """
    try:
        if request.method == "POST":
            data = request.get_json(silent=True) or {}
            bitrate_gbps = data.get("bitrate", data.get("bit_rate_gbps", 800.0))
            src = data.get("src", "pop-london")
            dst = data.get("dst", "pop-paris")
            mode = data.get("mode", None)
        else:
            bitrate_gbps = request.args.get("bitrate", request.args.get("bit_rate_gbps", 800.0), type=float)
            src = request.args.get("src", "pop-london")
            dst = request.args.get("dst", "pop-paris")
            mode = request.args.get("mode", None)

        bitrate = float(bitrate_gbps) * 1e9

        path_result = helpers.compute_path(
            src=src,
            dst=dst,
            bit_rate=bitrate,
            target_mode=mode
        )

        selected_path = path_result.get("selected_path")
        if not selected_path:
            return jsonify({
                "status": "FAILED",
                "error": f"No physical path found between '{src}' and '{dst}'."
            }), 404

        qot_data = selected_path.get("qot", {})

        simulation_payload = {
            "status": "SUCCESS",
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


@bp.route("/api/topology")
def api_topology():
    """API endpoint returning graph node and edge objects for visualization."""
    try:
        devices = db.get_devices()
        links = db.get_links()

        nodes = [
            {
                "id": d["uuid"],
                "name": d["name"],
                "type": d["type"],
                "model": d["model"],
                "endpoints_total": d["total_endpoints"],
                "och_ports": d["och_count"],
                "oms_ports": d["oms_count"]
            }
            for d in devices
        ]

        edges = [
            {
                "id": l["uuid"],
                "name": l["name"],
                "type": l["link_type"],
                "source_device": l["src_device"],
                "source_endpoint": l["src_endpoint"],
                "target_device": l["dst_device"],
                "target_endpoint": l["dst_endpoint"],
                "available_fsus": l["available_fsus"],
                "occupancy_pct": l["occupancy_pct"]
            }
            for l in links
        ]

        return jsonify({"nodes": nodes, "edges": edges})
    except Exception as err:
        return jsonify({"error": str(err)}), 500
