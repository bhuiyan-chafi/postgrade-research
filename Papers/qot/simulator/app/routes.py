import logging
import time
from uuid import UUID
from flask import Blueprint, jsonify, request
from . import db
from . import enums
from . import helpers
from . import qot
from telemetry.telemetry import broadcast_telemetry
from telemetry.telemetry_routes import telemetry_bp

logger = logging.getLogger("routes.py")
bp = Blueprint("main", __name__)
bp.register_blueprint(telemetry_bp)


@bp.route("/api/devices-links")
def api_devices_links():
    try:
        devices = [
            {
                "uuid": str(d["uuid"]),
                "name": d["name"],
                "type": d["type"],
                "model": d["model"],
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

        nodes = [
            {
                "id": d["name"],
                "uuid": str(d["uuid"]),
                "name": d["name"],
                "type": d["type"],
                "model": d["model"],
                "total_endpoints": int(d.get("total_endpoints", 0)),
            }
            for d in devices
        ]

        grouped = {}
        for l in links:
            u, v = l["src_device"], l["dst_device"]
            key = (u, v) if u <= v else (v, u)
            if key not in grouped:
                grouped[key] = {
                    "id": f"{key[0]}--{key[1]}",
                    "source": key[0],
                    "target": key[1],
                    "count": 0,
                    "distance_km": 0.0,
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
            "roadms_count": sum(1 for d in devices if (d.get("type") or "").lower() in enums.multiplexer_types),
            "endpoints_count": len(endpoints),
            "links_count": len(links),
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


@bp.route("/api/cache/stats", methods=["POST"])
def api_cache_stats():
    try:
        data = request.get_json(silent=True) or {}
        summary = qot.log_lazy_cache_stats(erlang=data.get("erlang"))
        return jsonify({"status": "SUCCESS", "caches": summary})
    except Exception as err:
        return jsonify({"status": "FAILED", "error": str(err)}), 500


@bp.route("/api/provision", methods=["GET", "POST"])
def api_provision():

    try:
        bitrate_gbps = 0.0
        src = ""
        dst = ""
        virtual_time = 0.0
        holding_time = None
        if request.method == "POST":
            data = request.get_json(silent=True) or {}
            bitrate_gbps = float(data.get("bitrate", 0))
            src = str(data.get("src", "")).strip()
            dst = str(data.get("dst", "")).strip()
            virtual_time = float(data.get("virtual_time", 0.0) or 0.0)
            raw_hold = data.get("holding_time")
            holding_time = float(raw_hold) if raw_hold is not None else None
        if not src or not dst or bitrate_gbps <= 0:
            return jsonify({"status": "FAILED", "error": "Invalid src, dst, or bitrate."}), 400

        logger.info(
            "==> Simulating for %s->%s with %sGbps (t=%s)",
            src,
            dst,
            bitrate_gbps,
            virtual_time,
        )
        algo_t0 = time.perf_counter()
        gmrsa_res = helpers.provision_gmrsa(
            src=src,
            dst=dst,
            bitrate_gbps=bitrate_gbps,
            virtual_time=virtual_time,
            holding_time=holding_time,
        )
        raw_ms = (time.perf_counter() - algo_t0) * 1000.0
        db_ms = float(gmrsa_res.pop("_db_commit_ms", 0.0) or 0.0)
        algo_time_ms = round(max(0.0001, raw_ms - db_ms), 4)

        gmrsa_block = {
            "provision_mode": gmrsa_res.get("provision_mode"),
            "demand_uuid": gmrsa_res.get("demand_uuid"),
            "reused_pipes": gmrsa_res.get("reused_pipes", []),
            "new_pipes": gmrsa_res.get("new_pipes", []),
            "logical_hops": int(gmrsa_res.get("logical_hops", 0)),
            "transit_gbps": float(gmrsa_res.get("transit_gbps", 0.0)),
            "idle_hits": int(gmrsa_res.get("idle_hits", 0)),
            "idle_power_cancelled_w": float(gmrsa_res.get("idle_power_cancelled_w", 0.0)),
            "physical_delta": gmrsa_res.get("physical_delta") or {
                "pluggable_count": 0,
                "lightpath_power_w": 0.0,
                "occupied_fsus": 0,
            },
        }

        if gmrsa_res.get("status") != "SUCCESS":
            blocking_reason = gmrsa_res.get("blocking_reason") or "qot"
            failed_uuid = db.record_failed_lightpath(src, dst, bitrate_gbps)
            err_msg = gmrsa_res.get("error") or (
                f"No contiguous spectrum slots available between '{src}' and '{dst}'."
                if blocking_reason == "spectrum"
                else f"No QoT-feasible path found between '{src}' and '{dst}'."
            )
            return jsonify({
                "status": "FAILED",
                "blocking_reason": blocking_reason,
                "channel_uuid": failed_uuid,
                "gmrsa": gmrsa_block,
                "algo_time_ms": algo_time_ms,
                "error": err_msg,
            })

        simulation_payload = {
            "status": "SUCCESS",
            "blocking_reason": None,
            "channel_uuid": gmrsa_res["channel_uuid"],
            "demand": {
                "source": src,
                "destination": dst,
                "requested_bitrate_gbps": float(bitrate_gbps),
                "delivered_bitrate_gbps": float(gmrsa_res["delivered_bitrate_gbps"]),
            },
            "paths": gmrsa_res["paths"],
            "qot": gmrsa_res["qot"],
            "spectrum_assignment": gmrsa_res["spectrum_assignment"],
            "resources": gmrsa_res["resources"],
            "gmrsa": gmrsa_block,
            "algo_time_ms": algo_time_ms,
        }

        return jsonify(simulation_payload)

    except ValueError as err:
        return jsonify({"status": "FAILED", "error": str(err)}), 400
    except Exception as err:
        return jsonify({"status": "FAILED", "error": str(err)}), 500


@bp.route("/api/teardown", methods=["POST"])
def api_teardown():
    data = request.get_json(silent=True) or {}
    target_uuid = str(data.get("uuid", "")).strip()
    try:
        UUID(target_uuid)
    except ValueError:
        return jsonify({"status": "FAILED", "error": "Invalid lightpath UUID."}), 400

    event_type = str(data.get("event_type", "demand")).strip().lower()
    if event_type not in ("demand", "pipe"):
        return jsonify({"status": "FAILED", "error": f"Invalid event_type '{event_type}'."}), 400

    try:
        virtual_time = float(data.get("virtual_time", 0.0) or 0.0)
        if event_type == "pipe":
            raw_gen = data.get("hold_gen")
            if raw_gen is None:
                return jsonify({"status": "FAILED", "error": "hold_gen is required for pipe teardown."}), 400
            hold_gen = int(raw_gen)
            res = helpers.teardown_idle_pipe(
                channel_uuid=target_uuid,
                hold_gen=hold_gen,
                virtual_time=virtual_time,
            )
        else:
            res = helpers.teardown_demand(
                demand_uuid=target_uuid,
                virtual_time=virtual_time,
            )
    except ValueError as err:
        return jsonify({"status": "FAILED", "error": str(err)}), 400
    except Exception as err:
        return jsonify({"status": "FAILED", "error": str(err)}), 500

    skipped_reused = bool(res.get("skipped_reused", False))
    if not res.get("released") and not skipped_reused:
        code = 404 if res.get("not_found") else 400
        return jsonify({
            "status": "FAILED",
            "event_type": event_type,
            "channel_uuid": target_uuid,
            "error": res.get("error"),
        }), code

    return jsonify({
        "status": "SUCCESS",
        "event_type": event_type,
        "channel_uuid": target_uuid,
        "released": bool(res.get("released", False)),
        "released_pipes": res.get("released_pipes", []),
        "scheduled_holdoffs": res.get("scheduled_holdoffs", []),
        "skipped_reused": skipped_reused,
        "idle_power_added_w": float(res.get("idle_power_added_w", 0.0)),
        "idle_power_removed_w": float(res.get("idle_power_removed_w", 0.0)),
    })
