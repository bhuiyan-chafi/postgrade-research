# python test.py --src=pos-amsterdam --dst=pos-brussels --bitrate=200 --test-case=economic --network-load=70
# python test.py --src=pos-amsterdam --dst=pos-brussels --bitrate=200 --test-case=resourceful --network-load=70
# python test.py --src=pos-london --dst=pos-paris --bitrate=200 --test-case=resourceful
# Set load only, or reset topology back to 0%
# python test.py - -network-load = 70
# python test.py - -reset
import argparse
import json
import logging
import sys
import urllib.error
import urllib.request
from typing import Any, Dict

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] [%(name)s]: %(message)s",
)
logger = logging.getLogger("test.py")


def apply_topology_setup(reset: bool, network_load: float | None) -> None:
    from sim_orchestrator import parameters as sim_parameters
    from sim_orchestrator.helpers import reset_topology

    if network_load is not None:
        sim_parameters.initial_load = (
            int(network_load) if network_load.is_integer() else network_load
        )
        reset_topology(apply_initial_load=True)
        logger.info("Topology reset and network load set to %s%%",
                    sim_parameters.initial_load)
    elif reset:
        reset_topology(apply_initial_load=False)
        logger.info("Topology reset to 0% load")


def run_simulation(
    src: str,
    dst: str,
    bitrate: float,
    test_case: str = "economic",
) -> Dict[str, Any]:
    url = "http://localhost:5000/api/provision"
    payload = {
        "src": src,
        "dst": dst,
        "bitrate": bitrate,
        "test_case": test_case,
    }

    req_data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=req_data,
        headers={"Content-Type": "application/json",
                 "Accept": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        try:
            err_json = json.loads(err.read().decode("utf-8"))
            err_msg = err_json.get("error", err_json.get("message", str(err)))
        except Exception:
            err_msg = str(err)
        print(f"[ERROR] HTTP {err.code}: {err_msg}", file=sys.stderr)
        sys.exit(1)
    except urllib.error.URLError as err:
        print(f"[ERROR] Connection failed: {err.reason}", file=sys.stderr)
        sys.exit(1)
    except Exception as exc:
        print(f"[ERROR] Unexpected error: {exc}", file=sys.stderr)
        sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--src", type=str)
    parser.add_argument("--dst", type=str)
    parser.add_argument("--bitrate", type=float)
    parser.add_argument(
        "--test-case",
        type=str,
        default="economic",
        choices=["economic", "resourceful"],
    )
    parser.add_argument("--network-load", type=float, default=None)
    parser.add_argument("--reset", action="store_true")

    args = parser.parse_args()

    if args.network_load is not None and not (0.0 <= args.network_load <= 100.0):
        parser.error("--network-load must be between 0 and 100.")

    has_req_fields = [
        args.src is not None,
        args.dst is not None,
        args.bitrate is not None,
    ]
    if any(has_req_fields) and not all(has_req_fields):
        parser.error("--src, --dst, and --bitrate must be provided together.")
    if not all(has_req_fields) and not args.reset and args.network_load is None:
        parser.error(
            "Provide --src/--dst/--bitrate, --network-load, or --reset.")

    if args.reset or args.network_load is not None:
        apply_topology_setup(args.reset, args.network_load)

    if not all(has_req_fields):
        return

    logger.info(
        "Request: %s -> %s | bitrate=%sG | test_case=%s",
        args.src,
        args.dst,
        args.bitrate,
        args.test_case,
    )
    result = run_simulation(args.src, args.dst, args.bitrate, args.test_case)

    status = result.get("status", "FAILED")
    qot = result.get("qot") or {}
    sa = result.get("spectrum_assignment") or {}
    mode_fmt = (qot.get("selected_mode") or {}).get("format", "N/A")
    mode_br = (qot.get("selected_mode") or {}).get("achieved_bit_rate_gbps", 0)
    paths_count = len(result.get("paths") or [])
    total_slots = sa.get("total_slots", 0)
    ch_uuid = result.get("channel_uuid")

    if status == "SUCCESS":
        logger.info(
            "Result: status=%s | mode=%s (%sG) | paths=%d | total_slots=%d | uuid=%s",
            status,
            mode_fmt,
            mode_br,
            paths_count,
            total_slots,
            ch_uuid,
        )
    else:
        err_reason = result.get("error") or qot.get(
            "error") or sa.get("error") or "Blocked"
        logger.info("Result: status=%s | reason=%s | uuid=%s",
                    status, err_reason, ch_uuid)

    sys.exit(0 if status == "SUCCESS" else 1)


if __name__ == "__main__":
    main()
