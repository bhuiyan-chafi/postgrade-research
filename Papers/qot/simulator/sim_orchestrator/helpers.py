import heapq
import http.client
import json
import math
import os
import random
import sys
from pathlib import Path
from typing import Any, Dict, Optional
from dotenv import load_dotenv

if __package__:
    from . import parameters
else:
    import parameters

ORCHESTRATOR_DIR = Path(__file__).resolve().parent
ROOT_DIR = ORCHESTRATOR_DIR.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

load_dotenv(ROOT_DIR / ".env")
if os.getenv("POSTGRES_HOST") == "db" and not Path("/.dockerenv").exists():
    os.environ["POSTGRES_HOST"] = "localhost"


class _ApiClient:
    def __init__(self) -> None:
        self.host = "localhost"
        self.port = int(os.getenv("APP_PORT", "5000"))
        self._conn: Optional[http.client.HTTPConnection] = None

    def _get_conn(self) -> http.client.HTTPConnection:
        if self._conn is None:
            self._conn = http.client.HTTPConnection(
                self.host, self.port, timeout=60
            )
        return self._conn

    def _close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None

    def post_json(self, path: str, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        body = json.dumps(payload).encode("utf-8") if payload is not None else b""
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Connection": "keep-alive",
        }
        for attempt in range(2):
            try:
                conn = self._get_conn()
                conn.request("POST", path, body=body, headers=headers)
                resp = conn.getresponse()
                raw = resp.read().decode("utf-8")
                if resp.will_close:
                    self._close()
                data = json.loads(raw) if raw else {}
                if resp.status >= 400:
                    raise RuntimeError(
                        f"HTTP {resp.status} on {path}: {data.get('error', raw)}"
                    )
                return data
            except (http.client.HTTPException, ConnectionError, OSError):
                self._close()
                if attempt == 1:
                    raise
        return {}


_api = _ApiClient()


def refresh_app_graph_cache() -> Dict[str, Any]:
    payload = _api.post_json("/api/graph/update")
    if payload.get("status") != "SUCCESS":
        raise RuntimeError(payload.get("error", "Failed to update graph cache."))
    return payload


def log_cache_stats(erlang: Any) -> Dict[str, Any]:
    return _api.post_json("/api/cache/stats", {"erlang": erlang})


def reset_topology() -> None:
    from app import db, enums

    full_bitmap = (1 << enums.slots) - 1
    with db.get_db_cursor(commit=True) as cur:
        cur.execute("TRUNCATE TABLE media_channels RESTART IDENTITY CASCADE;")
        cur.execute("UPDATE links SET bitmap = %s;", (full_bitmap,))

    refresh_app_graph_cache()


def provision_lightpath(
    src: str,
    dst: str,
    bitrate: float,
) -> Dict[str, Any]:
    return _api.post_json(
        "/api/provision",
        {"src": src, "dst": dst, "bitrate": bitrate},
    )


def teardown_lightpath(channel_uuid: str) -> Dict[str, Any]:
    return _api.post_json("/api/teardown", {"uuid": channel_uuid})


def _resolve_active_bitrates() -> tuple[list[Any], list[float], str]:
    active_rates: list[Any] = []
    active_weights: list[float] = []
    for br in parameters.bit_rates:
        w = float(parameters.bit_rate_percentage.get(str(br), 0))
        if w > 0:
            active_rates.append(br)
            active_weights.append(w)
    if not active_rates:
        raise ValueError(
            "At least one bit rate in bit_rate_percentage must have weight > 0."
        )
    bitrate_label = f"{active_rates[0]}G" if len(active_rates) == 1 else "Dynamic"
    return active_rates, active_weights, bitrate_label


def run_erlang_simulation(
    erlang: float,
    output_path: Optional[Path] = None,
) -> Dict[str, Any]:
    holding_time = float(parameters.initial_holding_time)
    arrival_rate = float(erlang) / holding_time
    holding_rate = 1.0 / holding_time
    transient_duration = float(parameters.transient_phase_duration)
    ci_threshold = float(parameters.ci_threshold)
    z = float(parameters.z)
    nodes = list(parameters.nodes)
    bit_rates, weights, bitrate_label = _resolve_active_bitrates()
    min_steady_requests = int(getattr(parameters, "min_requests", 1000))

    virtual_time = 0.0
    active_heap: list[tuple[float, str]] = []
    transient_requests = 0
    transient_provisioned = 0
    transient_blocked_path = 0
    transient_blocked_spectrum = 0
    transient_done = False
    steady_requests = 0
    provisioned = 0
    failed = 0
    blocked_due_to_path = 0
    blocked_due_to_spectrum = 0
    rel_ci: Optional[float] = None

    while True:
        virtual_time += random.expovariate(arrival_rate)

        while active_heap and active_heap[0][0] <= virtual_time:
            _, ch_uuid = heapq.heappop(active_heap)
            teardown_lightpath(ch_uuid)

        src, dst = random.sample(nodes, 2)
        if len(bit_rates) == 1:
            bitrate = bit_rates[0]
        else:
            bitrate = random.choices(bit_rates, weights=weights, k=1)[0]

        res = provision_lightpath(src, dst, bitrate)

        if res.get("status") == "SUCCESS":
            ch_uuid = res["spectrum_assignment"]["channel_uuid"]
            duration = random.expovariate(holding_rate)
            heapq.heappush(active_heap, (virtual_time + duration, ch_uuid))

        if virtual_time < transient_duration:
            transient_requests += 1
            if res.get("status") == "SUCCESS":
                transient_provisioned += 1
            elif res.get("blocking_reason") == "spectrum":
                transient_blocked_spectrum += 1
            else:
                transient_blocked_path += 1
            continue

        if not transient_done:
            transient_done = True
            if output_path is not None:
                with open(output_path, "a", encoding="utf-8") as f:
                    f.write(
                        f"total_requests={transient_requests}, successful_requests={transient_provisioned}, "
                        f"blocked_requests_path={transient_blocked_path}, blocked_requests_spectrum={transient_blocked_spectrum}\n\n"
                    )

        steady_requests += 1
        if res.get("status") == "SUCCESS":
            provisioned += 1
        else:
            failed += 1
            if res.get("blocking_reason") == "spectrum":
                blocked_due_to_spectrum += 1
            else:
                blocked_due_to_path += 1

        if 0 < failed < steady_requests:
            bp = failed / steady_requests
            rel_ci = z * math.sqrt((1.0 - bp) / (steady_requests * bp))
        else:
            rel_ci = None

        if steady_requests % 1000 == 0 and output_path is not None:
            stage_bp = failed / steady_requests
            ci_str = f"{rel_ci:.4f}" if rel_ci is not None else "N/A"
            with open(output_path, "a", encoding="utf-8") as f:
                f.write(
                    f"[{steady_requests}] successful_requests={provisioned}, "
                    f"blocked_requests_path={blocked_due_to_path}, "
                    f"blocked_requests_spectrum={blocked_due_to_spectrum}, "
                    f"blocking_probability={stage_bp:.6f}, ci={ci_str}\n"
                )

        if steady_requests >= min_steady_requests and rel_ci is not None and rel_ci <= ci_threshold:
            break

    blocking_prob = round(failed / steady_requests, 6) if steady_requests > 0 else 0.0

    return {
        "erlang": erlang,
        "bitrate_label": bitrate_label,
        "transient_requests": transient_requests,
        "steady_requests": steady_requests,
        "provisioned": provisioned,
        "failed": failed,
        "blocked_due_to_path": blocked_due_to_path,
        "blocked_due_to_spectrum": blocked_due_to_spectrum,
        "blocking_probability": blocking_prob,
        "relative_ci": round(rel_ci, 6) if rel_ci is not None else None,
    }


def init_result_file(filename: str = "base_case.txt") -> Path:
    results_dir = ORCHESTRATOR_DIR / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    output_path = results_dir / filename
    output_path.write_text("", encoding="utf-8")
    return output_path


def write_erlang_header(output_path: Path, erlang: Any) -> None:
    sep = "=" * 60
    bitrate_label = _resolve_active_bitrates()[2]
    header = f"{sep}\nSTARTING SIM: BITRATE={bitrate_label} | ERLANG={erlang}\n{sep}\n\n"
    with open(output_path, "a", encoding="utf-8") as f:
        f.write(header)


def write_erlang_result(output_path: Path, stats: Dict[str, Any]) -> None:
    bitrate_label = stats.get("bitrate_label") or _resolve_active_bitrates()[2]
    record = {
        "bitrate": bitrate_label,
        "load": stats["erlang"],
        "transient_requests": stats["transient_requests"],
        "steady_requests": stats["steady_requests"],
        "successful_requests": stats["provisioned"],
        "blocked_requests": stats["failed"],
        "blocked_due_to_path": stats["blocked_due_to_path"],
        "blocked_due_to_spectrum": stats["blocked_due_to_spectrum"],
        "blocking_probability": stats["blocking_probability"],
        "relative_ci": stats["relative_ci"],
    }
    with open(output_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, indent=4) + "\n\n")
