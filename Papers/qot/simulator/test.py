import argparse
import json
import logging
import sys
import urllib.error
import urllib.request
from typing import Any, Dict
logger = logging.getLogger("test.py")


def run_simulation(src: str, dst: str, bitrate: float) -> Dict[str, Any]:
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
    parser.add_argument("--src", type=str, required=True)
    parser.add_argument("--dst", type=str, required=True)
    parser.add_argument("--bitrate", type=float, required=True)

    args = parser.parse_args()
    src = args.src
    dst = args.dst
    bitrate = args.bitrate
    logger.info(f"Request received for: {src, dst, bitrate}")
    result = run_simulation(src, dst, bitrate)

    is_feasible = result.get("qot", {}).get("is_feasible", False)
    sys.exit(0 if is_feasible else 1)


if __name__ == "__main__":
    main()
