import heapq
import http.client
import json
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


def set_network_load() -> None:
    from app import db, enums

    load_pct = float(parameters.initial_load)
    if not (0.0 <= load_pct <= 100.0):
        raise ValueError(f"Invalid initial_load: {load_pct}. Must be between 0 and 100.")

    blocked_slots = round(enums.slots * (load_pct / 100.0))
    line_types = [t.lower() for t in enums.line_link_types]

    with db.get_db_cursor(commit=True) as cur:
        cur.execute(
            "SELECT uuid, bitmap FROM links WHERE LOWER(type) = ANY(%s);",
            (line_types,),
        )
        rows = cur.fetchall()
        for row in rows:
            current_bitmap = int(row["bitmap"])
            if blocked_slots > 0:
                final_bitmap = format(current_bitmap, f"0{enums.slots}b")
                starting_index = final_bitmap.find("1" * blocked_slots)
                if starting_index == -1:
                    raise ValueError(
                        f"Link '{row['uuid']}' does not have {blocked_slots} contiguous slots available."
                    )
                slot_mask = ((1 << blocked_slots) - 1) << (
                    enums.slots - (starting_index + blocked_slots)
                )
                new_bitmap = current_bitmap & ~slot_mask
            else:
                new_bitmap = current_bitmap

            cur.execute(
                "UPDATE links SET bitmap = %s WHERE uuid = %s;",
                (new_bitmap, row["uuid"]),
            )

    refresh_app_graph_cache()


def reset_topology(apply_initial_load: bool = True) -> None:
    from app import db, enums

    full_bitmap = (1 << enums.slots) - 1
    with db.get_db_cursor(commit=True) as cur:
        cur.execute("TRUNCATE TABLE media_channels RESTART IDENTITY CASCADE;")
        cur.execute("UPDATE links SET bitmap = %s;", (full_bitmap,))

    if apply_initial_load:
        set_network_load()
    else:
        refresh_app_graph_cache()


def provision_lightpath(
    src: str,
    dst: str,
    bitrate: float,
    test_case: str = "economic",
) -> Dict[str, Any]:
    return _api.post_json(
        "/api/provision",
        {"src": src, "dst": dst, "bitrate": bitrate, "test_case": test_case},
    )


def teardown_lightpath(channel_uuid: str) -> Dict[str, Any]:
    return _api.post_json("/api/teardown", {"uuid": channel_uuid})


def run_erlang_simulation(
    erlang: float,
    test_case: str = "economic",
    output_path: Optional[Path] = None,
) -> Dict[str, Any]:
    arrival_rate = float(erlang) / float(parameters.holding_time)
    holding_rate = 1.0 / float(parameters.holding_time)
    nodes = list(parameters.nodes)
    bit_rates = list(parameters.bit_rates)
    weights = [float(parameters.bit_rate_percentage[str(br)]) for br in bit_rates]
    total_requests = int(parameters.number_of_requests)
    log_interval = int(getattr(parameters, "log_every_n_requests", 0) or 0)

    virtual_time = 0.0
    active_heap: list[tuple[float, str]] = []
    provisioned = 0
    failed = 0
    blocked_due_to_path = 0
    blocked_due_to_spectrum = 0

    for req_num in range(1, total_requests + 1):
        virtual_time += random.expovariate(arrival_rate)

        while active_heap and active_heap[0][0] <= virtual_time:
            _, ch_uuid = heapq.heappop(active_heap)
            teardown_lightpath(ch_uuid)

        src, dst = random.sample(nodes, 2)
        bitrate = random.choices(bit_rates, weights=weights, k=1)[0]
        res = provision_lightpath(src, dst, bitrate, test_case=test_case)

        if res.get("status") == "SUCCESS":
            provisioned += 1
            ch_uuid = res["spectrum_assignment"]["channel_uuid"]
            duration = random.expovariate(holding_rate)
            heapq.heappush(active_heap, (virtual_time + duration, ch_uuid))
        else:
            failed += 1
            if res.get("blocking_reason") == "spectrum":
                blocked_due_to_spectrum += 1
            else:
                blocked_due_to_path += 1

        if output_path and log_interval > 0 and req_num % log_interval == 0:
            write_progress_line(
                output_path, req_num, total_requests, provisioned, failed
            )

    if output_path and log_interval > 0 and total_requests >= log_interval:
        with open(output_path, "a", encoding="utf-8") as f:
            f.write("\n")

    return {
        "test_case": test_case,
        "erlang": erlang,
        "initial_network_load": parameters.initial_load,
        "provisioned": provisioned,
        "failed": failed,
        "blocked_due_to_path": blocked_due_to_path,
        "blocked_due_to_spectrum": blocked_due_to_spectrum,
    }


def init_result_file(test_case: str, initial_load: Any) -> Path:
    results_dir = ORCHESTRATOR_DIR / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    output_path = results_dir / f"{test_case}_load_{initial_load}.txt"
    output_path.write_text("", encoding="utf-8")
    return output_path


def write_erlang_header(output_path: Path, erlang: Any) -> None:
    sep = "=" * 60
    header = f"{sep}\nSTARTING SIM: BITRATE=Dynamic | ERLANG={erlang}\n{sep}\n\n"
    with open(output_path, "a", encoding="utf-8") as f:
        f.write(header)


def write_progress_line(
    output_path: Path,
    completed: int,
    total: int,
    provisioned: int,
    failed: int,
) -> None:
    line = (
        f"[{completed}/{total}] "
        f"successful_requests={provisioned}, blocked_requests={failed}\n"
    )
    with open(output_path, "a", encoding="utf-8") as f:
        f.write(line)


def write_erlang_result(output_path: Path, stats: Dict[str, Any]) -> None:
    record = {
        "test_case": stats["test_case"],
        "bitrate": "Dynamic",
        "load": stats["erlang"],
        "initial_network_load": stats["initial_network_load"],
        "successful_requests": stats["provisioned"],
        "blocked_requests": stats["failed"],
        "blocked_due_to_path": stats["blocked_due_to_path"],
        "blocked_due_to_spectrum": stats["blocked_due_to_spectrum"],
    }
    with open(output_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, indent=4) + "\n\n")
