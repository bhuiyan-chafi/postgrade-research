import logging
from uuid import UUID
from flask import Blueprint, jsonify, request
from . import db
from . import enums
from . import helpers
from telemetry.telemetry import broadcast_telemetry
from telemetry.telemetry_routes import telemetry_bp

logger = logging.getLogger("routes.py")
bp = Blueprint("main", __name__)
bp.register_blueprint(telemetry_bp)


def _endpoint_counts_by_device():
    counts = {}
    for e in db.get_endpoints():
        did = str(e["device_id"])
        c = counts.setdefault(did, [0, 0])
        etype = (e.get("endpoint_type") or "").lower()
        if etype in enums.input_port_types:
            c[0] += 1
        elif etype in enums.output_port_types:
            c[1] += 1
    return counts


@bp.route("/api/devices-links")
def api_devices_links():
    try:
        ep_counts = _endpoint_counts_by_device()
        devices = [
            {
                "uuid": str(d["uuid"]),
                "name": d["name"],
                "type": d["type"],
                "model": d["model"],
                "och_count": ep_counts.get(str(d["uuid"]), [0, 0])[0],
                "oms_count": ep_counts.get(str(d["uuid"]), [0, 0])[1],
                "total_endpoints": int(d.get("total_endpoints", 0)),
            }
            for d in db.get_devices()
        ]
        links = [
            {
                "uuid": str(l["uuid"]),
                "name": l["name"],
                "link_type": l["link_type"],
                "length": float(l.get("length", 0.0)),
                "src_device": l["src_device"],
                "src_endpoint": l["src_endpoint"],
                "dst_device": l["dst_device"],
                "dst_endpoint": l["dst_endpoint"],
                "available_fsus": int(l.get("available_fsus", 0)),
                "total_fsus": int(l.get("total_fsus", enums.slots)),
                "occupancy_pct": float(l.get("occupancy_pct", 0.0)),
            }
            for l in db.get_links()
        ]
        return jsonify({"devices": devices, "links": links})
    except Exception as err:
        return jsonify({"devices": [], "links": [], "error": str(err)}), 500


@bp.route("/api/topology")
def api_topology():
    try:
        devices = db.get_devices()
        links = db.get_links()
        ep_counts = _endpoint_counts_by_device()

        node_category = {}
        nodes = []
        for d in devices:
            dtype = (d.get("type") or "").lower()
            cat = "terminal" if dtype in enums.terminal_types else "multiplexer"
            node_category[d["name"]] = cat
            c = ep_counts.get(str(d["uuid"]), [0, 0])
            nodes.append({
                "id": d["name"],
                "uuid": str(d["uuid"]),
                "name": d["name"],
                "type": d["type"],
                "model": d["model"],
                "category": cat,
                "och_count": c[0],
                "oms_count": c[1],
                "total_endpoints": int(d.get("total_endpoints", 0)),
            })

        grouped = {}
        for l in links:
            u, v = l["src_device"], l["dst_device"]
            key = (u, v) if u <= v else (v, u)
            if key not in grouped:
                cu = node_category.get(key[0], "multiplexer")
                cv = node_category.get(key[1], "multiplexer")
                if {cu, cv} == {"terminal", "multiplexer"}:
                    edge_cat = "terminal-multiplexer"
                elif cu == "multiplexer" and cv == "multiplexer":
                    edge_cat = "multiplexer-multiplexer"
                else:
                    edge_cat = "other"
                grouped[key] = {
                    "id": f"{key[0]}--{key[1]}",
                    "source": key[0],
                    "target": key[1],
                    "count": 0,
                    "distance_km": 0.0,
                    "category": edge_cat,
                    "link_type": l["link_type"],
                    "available_fsus": 0,
                    "total_fsus": 0,
                }
            entry = grouped[key]
            entry["count"] += 1
            entry["distance_km"] = max(
                entry["distance_km"], float(l.get("length", 0.0)))
            entry["available_fsus"] += int(l.get("available_fsus", 0))
            entry["total_fsus"] += int(l.get("total_fsus", enums.slots))

        edges = [
            {**e, "label": f"{e['count']}x",
                "distance_km": round(e["distance_km"], 2)}
            for e in grouped.values()
        ]
        return jsonify({"nodes": nodes, "edges": edges})
    except Exception as err:
        return jsonify({"nodes": [], "edges": [], "error": str(err)}), 500


@bp.route("/api/stats")
def api_stats():
    try:
        devices = db.get_devices()
        links = db.get_links()
        endpoints = db.get_endpoints()
        return jsonify({
            "devices_count": len(devices),
            "transponders_count": sum(1 for d in devices if (d.get("type") or "").lower() in enums.terminal_types),
            "roadms_count": sum(1 for d in devices if (d.get("type") or "").lower() in enums.multiplexer_types),
            "endpoints_count": len(endpoints),
            "och_endpoints_count": sum(1 for e in endpoints if (e.get("endpoint_type") or "").lower() in enums.input_port_types),
            "oms_endpoints_count": sum(1 for e in endpoints if (e.get("endpoint_type") or "").lower() in enums.output_port_types),
            "links_count": len(links),
            "och_links_count": sum(1 for l in links if (l.get("link_type") or "").lower() in enums.input_port_types),
            "oms_links_count": sum(1 for l in links if (l.get("link_type") or "").lower() not in enums.input_port_types),
        })
    except Exception as err:
        return jsonify({"error": str(err)}), 500


@bp.route("/api/lightpaths/stats")
def api_lightpaths_stats():
    try:
        return jsonify(db.get_lightpath_stats())
    except Exception as err:
        return jsonify({"active": 0, "inactive": 0, "failed": 0, "error": str(err)}), 500


@bp.route("/api/lightpaths/search")
def api_lightpaths_search():
    q = request.args.get("q", "")
    try:
        items = db.search_lightpaths(q)
        return jsonify({"items": items})
    except Exception as err:
        return jsonify({"items": [], "error": str(err)}), 500


@bp.route("/api/lightpaths/<channel_uuid>")
def api_lightpath_detail(channel_uuid: str):
    try:
        UUID(channel_uuid)
    except ValueError:
        return jsonify({"error": "Invalid lightpath UUID."}), 400

    try:
        detail = db.get_lightpath_detail(channel_uuid)
        if not detail:
            return jsonify({"error": "Lightpath not found."}), 404
        return jsonify(detail)
    except Exception as err:
        return jsonify({"error": str(err)}), 500


@bp.route("/api/health")
def api_health():
    """Healthcheck endpoint returning DB connectivity status."""
    status = db.check_health()
    status_code = 200 if status.get("healthy") else 503
    return jsonify(status), status_code


@bp.route("/api/graph/update", methods=["POST"])
def api_update_graph():
    try:
        G = helpers.update_graph_from_db()
        broadcast_telemetry()
        return jsonify({
            "status": "SUCCESS",
            "nodes": G.number_of_nodes(),
            "edges": G.number_of_edges(),
        })
    except Exception as err:
        return jsonify({"status": "FAILED", "error": str(err)}), 500


@bp.route("/api/provision", methods=["GET", "POST"])
def api_provision():

    try:
        bitrate_gbps = 0.0
        src = ""
        dst = ""
        test_case = "economic"
        if request.method == "POST":
            data = request.get_json(silent=True) or {}
            bitrate_gbps = float(data.get("bitrate", 0))
            src = data.get("src", "")
            dst = data.get("dst", "")
            test_case = str(data.get("test_case") or "economic").strip().lower()
        if not src or not dst or bitrate_gbps <= 0:
            return jsonify({"status": "FAILED", "error": "Invalid src, dst, or bitrate."}), 400
        if test_case not in ("economic", "resourceful"):
            return jsonify({"status": "FAILED", "error": f"Invalid test_case '{test_case}'."}), 400

        bitrate = float(bitrate_gbps) * 1e9
        logger.info(f"Simulating for {src}->{dst} with {bitrate_gbps}Gbps")
        # sending for path computation
        path_result = helpers.compute_path(
            src=src,
            dst=dst,
            bit_rate=bitrate,
            test_case=test_case,
        )

        selected_paths = path_result.get("selected_paths", [])
        if not selected_paths:
            blocking_reason = path_result.get("blocking_reason") or "path"
            failed_uuid = db.record_failed_lightpath(src, dst, bitrate_gbps)
            return jsonify({
                "status": "FAILED",
                "blocking_reason": blocking_reason,
                "channel_uuid": failed_uuid,
                "error": f"No available path found between '{src}' and '{dst}'."
            })

        qot_data = selected_paths[0].get("qot", {})
        sim_status = "SUCCESS" if qot_data.get(
            "is_feasible") and not qot_data.get("error") else "FAILED"
        blocking_reason = (
            None
            if sim_status == "SUCCESS"
            else (path_result.get("blocking_reason") or "path")
        )
        # spectrum assignment
        sa_result = None
        if sim_status == "SUCCESS":
            sa_result = helpers.spectrum_assignment(selected_paths)
            if not sa_result.get("allocated"):
                fallback_paths = path_result.get("fallback_paths") or []
                if fallback_paths:
                    fallback_sa = helpers.spectrum_assignment(fallback_paths)
                    if fallback_sa.get("allocated"):
                        selected_paths = fallback_paths
                        qot_data = selected_paths[0].get("qot", {})
                        sa_result = fallback_sa
                if not sa_result.get("allocated"):
                    sim_status = "FAILED"
                    blocking_reason = "spectrum"

        failed_uuid = None
        if sim_status == "FAILED":
            failed_uuid = db.record_failed_lightpath(src, dst, bitrate_gbps)

        simulation_payload = {
            "status": sim_status,
            "blocking_reason": blocking_reason,
            "channel_uuid": (
                sa_result.get("channel_uuid") if sim_status == "SUCCESS" and sa_result else failed_uuid
            ),
            "demand": {
                "source": src,
                "destination": dst,
                "requested_bitrate_gbps": float(bitrate_gbps)
            },
            "paths": [
                {
                    "path_id": p.get("path_id"),
                    "node_path": p.get("node_path"),
                    "hops_count": p.get("hops_count"),
                    "total_length_km": p.get("total_length"),
                    "bottleneck_slots": p.get("bottleneck_slots"),
                    "hops": p.get("hops", [])
                }
                for p in selected_paths
            ],
            "qot": qot_data,
            "spectrum_assignment": sa_result
        }

        return jsonify(simulation_payload)

    except ValueError as err:
        return jsonify({"status": "FAILED", "error": str(err)}), 400
    except Exception as err:
        return jsonify({"status": "FAILED", "error": str(err)}), 500


@bp.route("/api/teardown", methods=["POST"])
def api_teardown():
    data = request.get_json(silent=True) or {}
    channel_uuid = str(data.get("uuid", "")).strip()
    try:
        UUID(channel_uuid)
    except ValueError:
        return jsonify({"status": "FAILED", "error": "Invalid lightpath UUID."}), 400

    try:
        res = helpers.teardown_lightpath(channel_uuid)
        if not res.get("released"):
            code = 404 if res.get("not_found") else 400
            return jsonify({"status": "FAILED", "error": res.get("error")}), code
        return jsonify({"status": "SUCCESS", "channel_uuid": channel_uuid})
    except Exception as err:
        return jsonify({"status": "FAILED", "error": str(err)}), 500
