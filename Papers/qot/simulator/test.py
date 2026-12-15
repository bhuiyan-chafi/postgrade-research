# python test.py --src=london --dst=paris --bitrate=400
# python test.py --reset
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


def apply_topology_reset() -> None:
    from sim_orchestrator.helpers import reset_topology

    reset_topology()
    logger.info("Topology reset to 0% load")


def run_simulation(
    src: str,
    dst: str,
    bitrate: float,
) -> Dict[str, Any]:
    url = "http://localhost:5000/api/provision"
    payload = {
        "src": src,
        "dst": dst,
        "bitrate": bitrate,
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
    parser.add_argument("--reset", action="store_true")

    args = parser.parse_args()

    has_req_fields = [
        args.src is not None,
        args.dst is not None,
        args.bitrate is not None,
    ]
    if any(has_req_fields) and not all(has_req_fields):
        parser.error("--src, --dst, and --bitrate must be provided together.")
    if not all(has_req_fields) and not args.reset:
        parser.error("Provide --src/--dst/--bitrate or --reset.")

    if args.reset:
        apply_topology_reset()

    if not all(has_req_fields):
        return

    logger.info(
        "Request: %s -> %s | bitrate=%sG",
        args.src,
        args.dst,
        args.bitrate,
    )
    result = run_simulation(args.src, args.dst, args.bitrate)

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
