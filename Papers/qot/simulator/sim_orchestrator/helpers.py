import heapq
import http.client
import json
import math
import os
import random
import sys
import time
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


def reset_topology() -> Dict[str, Any]:
    from app import db, enums

    full_bitmap = (1 << enums.slots) - 1
    with db.get_db_cursor(commit=True) as cur:
        cur.execute("TRUNCATE TABLE media_channels RESTART IDENTITY CASCADE;")
        cur.execute("UPDATE links SET bitmap = %s;", (full_bitmap,))

    return refresh_app_graph_cache()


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


def _new_window_acc() -> Dict[str, Any]:
    return {
        "energy_j": 0.0,
        "data_gbit": 0.0,
        "plug_s": 0.0,
        "occupied_fsu_s": 0.0,
        "peak_plugs": 0,
        "peak_power_w": 0.0,
    }


def _advance_integrator(
    prev_t: float,
    new_t: float,
    t0: float,
    active_plugs: int,
    active_power_w: float,
    active_bitrate_gbps: float,
    active_occupied_fsus: int,
    trans_acc: Dict[str, Any],
    steady_acc: Dict[str, Any],
) -> None:
    if new_t <= prev_t:
        return
    if prev_t < t0:
        seg_end = min(new_t, t0)
        dt_trans = seg_end - prev_t
        if dt_trans > 0.0:
            trans_acc["energy_j"] += active_power_w * dt_trans
            trans_acc["data_gbit"] += active_bitrate_gbps * dt_trans
            trans_acc["plug_s"] += active_plugs * dt_trans
            trans_acc["occupied_fsu_s"] += active_occupied_fsus * dt_trans
            if active_plugs > trans_acc["peak_plugs"]:
                trans_acc["peak_plugs"] = active_plugs
            if active_power_w > trans_acc["peak_power_w"]:
                trans_acc["peak_power_w"] = active_power_w
    if new_t > t0:
        seg_start = max(prev_t, t0)
        dt_steady = new_t - seg_start
        if dt_steady > 0.0:
            steady_acc["energy_j"] += active_power_w * dt_steady
            steady_acc["data_gbit"] += active_bitrate_gbps * dt_steady
            steady_acc["plug_s"] += active_plugs * dt_steady
            steady_acc["occupied_fsu_s"] += active_occupied_fsus * dt_steady
            if active_plugs > steady_acc["peak_plugs"]:
                steady_acc["peak_plugs"] = active_plugs
            if active_power_w > steady_acc["peak_power_w"]:
                steady_acc["peak_power_w"] = active_power_w


def _summarize_window(
    acc: Dict[str, Any],
    window_s: float,
    total_network_fsus: int,
) -> Dict[str, Any]:
    energy_j = acc["energy_j"]
    data_gbit = acc["data_gbit"]
    plug_s = acc["plug_s"]
    occupied_fsu_s = acc["occupied_fsu_s"]

    if window_s > 0.0:
        avg_plugs = plug_s / window_s
        avg_power_w = energy_j / window_s
        avg_throughput_gbps = data_gbit / window_s
        avg_occupied_fsus = occupied_fsu_s / window_s
    else:
        avg_plugs = 0.0
        avg_power_w = 0.0
        avg_throughput_gbps = 0.0
        avg_occupied_fsus = 0.0

    e_bit = (energy_j / data_gbit) if data_gbit > 0.0 else 0.0
    occupied_fsus_per_gbps = (occupied_fsu_s / data_gbit) if data_gbit > 0.0 else 0.0
    fsu_occ_pct = (
        (avg_occupied_fsus / total_network_fsus) * 100.0
        if total_network_fsus > 0
        else 0.0
    )

    return {
        "window_s": round(window_s, 2),
        "resources_and_power": {
            "avg_pluggables": round(avg_plugs, 2),
            "peak_pluggables": int(acc["peak_plugs"]),
            "total_energy_j": round(energy_j, 2),
            "total_data_gbit": round(data_gbit, 2),
            "avg_power_w": round(avg_power_w, 2),
            "peak_power_w": round(acc["peak_power_w"], 2),
            "avg_throughput_gbps": round(avg_throughput_gbps, 2),
            "energy_per_bit_w_per_gbps": round(e_bit, 6),
        },
        "spectrum": {
            "avg_occupied_fsus": round(avg_occupied_fsus, 2),
            "avg_fsu_occupancy_pct": round(fsu_occ_pct, 4),
            "occupied_fsus_per_gbps": round(occupied_fsus_per_gbps, 6),
        },
    }


def _build_gravity_sampler(
    nodes: list[str],
    node_weights: Dict[str, float],
) -> tuple[list[tuple[str, str]], list[float]]:
    pairs: list[tuple[str, str]] = []
    cum_weights: list[float] = []
    total = 0.0
    for i in range(len(nodes)):
        wi = float(node_weights.get(nodes[i], 1.0))
        for j in range(i + 1, len(nodes)):
            wj = float(node_weights.get(nodes[j], 1.0))
            total += wi * wj
            pairs.append((nodes[i], nodes[j]))
            cum_weights.append(total)
    return pairs, cum_weights


def _sample_src_dst(
    nodes: list[str],
    traffic_profile: str,
    rng: random.Random,
    gravity_pairs: Optional[list[tuple[str, str]]] = None,
    gravity_cum_weights: Optional[list[float]] = None,
) -> tuple[str, str]:
    if traffic_profile == "gravity" and gravity_pairs and gravity_cum_weights:
        u, v = rng.choices(gravity_pairs, cum_weights=gravity_cum_weights, k=1)[0]
        return (u, v) if rng.random() < 0.5 else (v, u)
    src, dst = rng.sample(nodes, 2)
    return src, dst


def _compute_blocking_metrics(
    steady_requests: int,
    failed: int,
    offered_bitrate_gbps: float,
    blocked_bitrate_gbps: float,
    per_bitrate_counts: Dict[str, Dict[str, int]],
) -> tuple[float, float, Dict[str, Dict[str, Any]]]:
    blocking_prob = round(failed / steady_requests, 6) if steady_requests > 0 else 0.0
    bbp = (
        round(blocked_bitrate_gbps / offered_bitrate_gbps, 6)
        if offered_bitrate_gbps > 0.0
        else 0.0
    )
    per_bitrate_blocking = {
        k: {
            "requests": v["requests"],
            "blocked": v["blocked"],
            "blocking_probability": (
                round(v["blocked"] / v["requests"], 6) if v["requests"] > 0 else 0.0
            ),
        }
        for k, v in per_bitrate_counts.items()
    }
    return blocking_prob, bbp, per_bitrate_blocking


def run_erlang_simulation(
    erlang: float,
    output_path: Optional[Path] = None,
    max_requests: Optional[int] = None,
) -> Dict[str, Any]:
    from app import enums

    graph_info = refresh_app_graph_cache()
    num_fibers = int(graph_info.get("edges") or 82)
    total_network_fsus = num_fibers * int(enums.slots)

    holding_time = float(parameters.initial_holding_time)
    arrival_rate = float(erlang) / holding_time
    holding_rate = 1.0 / holding_time
    transient_duration = float(parameters.transient_phase_duration)
    ci_threshold = float(parameters.ci_threshold)
    z = float(parameters.z)
    nodes = list(parameters.nodes)
    bit_rates, weights, bitrate_label = _resolve_active_bitrates()
    raw_seed = getattr(parameters, "random_seed", 42)
    random_seed = int(raw_seed) if raw_seed is not None else None
    rng = random.Random(random_seed)
    traffic_profile = str(getattr(parameters, "traffic_profile", "uniform")).strip().lower()
    if traffic_profile not in ("uniform", "gravity"):
        raise ValueError(
            f"Unsupported traffic_profile '{traffic_profile}'; expected 'uniform' or 'gravity'."
        )
    node_weights = dict(getattr(parameters, "node_weights", {}))
    gravity_pairs: Optional[list[tuple[str, str]]] = None
    gravity_cum_weights: Optional[list[float]] = None
    if traffic_profile == "gravity":
        gravity_pairs, gravity_cum_weights = _build_gravity_sampler(nodes, node_weights)
    min_steady_requests = int(getattr(parameters, "min_requests", 1000))
    raw_max_requests = (
        max_requests
        if max_requests is not None
        else getattr(parameters, "max_requests", None)
    )
    max_steady_requests = (
        int(raw_max_requests)
        if raw_max_requests is not None and int(raw_max_requests) > 0
        else None
    )

    start_wall = time.perf_counter()
    total_algo_time_ms = 0.0
    virtual_time = 0.0
    prev_time = 0.0
    active_heap: list[tuple[float, str, int, float, float, int]] = []
    active_plugs = 0
    active_power_w = 0.0
    active_bitrate_gbps = 0.0
    active_occupied_fsus = 0
    trans_acc = _new_window_acc()
    steady_acc = _new_window_acc()

    transient_requests = 0
    transient_provisioned = 0
    transient_blocked_qot = 0
    transient_blocked_spectrum = 0
    transient_done = False
    steady_requests = 0
    provisioned = 0
    failed = 0
    blocked_due_to_qot = 0
    blocked_due_to_spectrum = 0
    offered_bitrate_gbps = 0.0
    blocked_bitrate_gbps = 0.0
    per_bitrate_counts: Dict[str, Dict[str, int]] = {
        f"{int(br)}G": {"requests": 0, "blocked": 0}
        for br in parameters.bit_rates
    }
    rel_ci: Optional[float] = None
    stop_reason = "ci_threshold"

    while True:
        arrival_time = virtual_time + rng.expovariate(arrival_rate)

        while active_heap and active_heap[0][0] <= arrival_time:
            (
                end_time,
                ch_uuid,
                lp_plugs,
                lp_power_w,
                lp_bitrate_gbps,
                lp_occupied_fsus,
            ) = heapq.heappop(active_heap)
            _advance_integrator(
                prev_time,
                end_time,
                transient_duration,
                active_plugs,
                active_power_w,
                active_bitrate_gbps,
                active_occupied_fsus,
                trans_acc,
                steady_acc,
            )
            prev_time = end_time
            teardown_lightpath(ch_uuid)
            if active_heap:
                active_plugs = max(0, active_plugs - lp_plugs)
                active_power_w = max(0.0, round(active_power_w - lp_power_w, 6))
                active_bitrate_gbps = max(
                    0.0, round(active_bitrate_gbps - lp_bitrate_gbps, 6)
                )
                active_occupied_fsus = max(0, active_occupied_fsus - lp_occupied_fsus)
            else:
                active_plugs = 0
                active_power_w = 0.0
                active_bitrate_gbps = 0.0
                active_occupied_fsus = 0

        _advance_integrator(
            prev_time,
            arrival_time,
            transient_duration,
            active_plugs,
            active_power_w,
            active_bitrate_gbps,
            active_occupied_fsus,
            trans_acc,
            steady_acc,
        )
        virtual_time = arrival_time
        prev_time = arrival_time

        if not transient_done and virtual_time >= transient_duration:
            if active_plugs > steady_acc["peak_plugs"]:
                steady_acc["peak_plugs"] = active_plugs
            if active_power_w > steady_acc["peak_power_w"]:
                steady_acc["peak_power_w"] = active_power_w

        src, dst = _sample_src_dst(
            nodes,
            traffic_profile,
            rng,
            gravity_pairs=gravity_pairs,
            gravity_cum_weights=gravity_cum_weights,
        )
        if len(bit_rates) == 1:
            bitrate = bit_rates[0]
        else:
            bitrate = rng.choices(bit_rates, weights=weights, k=1)[0]

        # Draw holding time unconditionally before provisioning so CRN streams stay synchronized across branches
        duration = rng.expovariate(holding_rate)
        res = provision_lightpath(src, dst, bitrate)
        total_algo_time_ms += float(res.get("algo_time_ms") or 0.0)

        if res.get("status") == "SUCCESS":
            sa = res["spectrum_assignment"]
            resources = res.get("resources") or {}
            ch_uuid = sa["channel_uuid"]
            lp_plugs = int(
                sa.get("pluggable_count", resources.get("pluggable_count", 2))
            )
            lp_power_w = float(
                sa.get("lightpath_power_w", resources.get("lightpath_power_w", 0.0))
            )
            lp_occupied_fsus = int(
                sa.get("occupied_fsus", resources.get("occupied_fsus", 0))
            )
            lp_bitrate_gbps = float(
                (res.get("demand") or {}).get("requested_bitrate_gbps", bitrate)
            )
            heapq.heappush(
                active_heap,
                (
                    virtual_time + duration,
                    ch_uuid,
                    lp_plugs,
                    lp_power_w,
                    lp_bitrate_gbps,
                    lp_occupied_fsus,
                ),
            )
            active_plugs += lp_plugs
            active_power_w = round(active_power_w + lp_power_w, 6)
            active_bitrate_gbps = round(active_bitrate_gbps + lp_bitrate_gbps, 6)
            active_occupied_fsus += lp_occupied_fsus
            target_acc = (
                trans_acc if virtual_time < transient_duration else steady_acc
            )
            if active_plugs > target_acc["peak_plugs"]:
                target_acc["peak_plugs"] = active_plugs
            if active_power_w > target_acc["peak_power_w"]:
                target_acc["peak_power_w"] = active_power_w

        if virtual_time < transient_duration:
            transient_requests += 1
            if res.get("status") == "SUCCESS":
                transient_provisioned += 1
            elif res.get("blocking_reason") == "spectrum":
                transient_blocked_spectrum += 1
            else:
                transient_blocked_qot += 1
            continue

        if not transient_done:
            transient_done = True
            if output_path is not None:
                trans_summary = _summarize_window(
                    trans_acc,
                    min(virtual_time, transient_duration),
                    total_network_fsus,
                )
                trans_rp = trans_summary["resources_and_power"]
                trans_sp = trans_summary["spectrum"]
                with open(output_path, "a", encoding="utf-8") as f:
                    f.write(
                        f"total_requests={transient_requests}, successful_requests={transient_provisioned}, "
                        f"blocked_requests_qot={transient_blocked_qot}, blocked_requests_spectrum={transient_blocked_spectrum}, "
                        f"avg_plugs={trans_rp['avg_pluggables']:.2f}, peak_plugs={trans_rp['peak_pluggables']}, "
                        f"avg_power_w={trans_rp['avg_power_w']:.2f}, peak_power_w={trans_rp['peak_power_w']:.2f}, "
                        f"e_bit_w_per_gbps={trans_rp['energy_per_bit_w_per_gbps']:.6f}, "
                        f"fsu_occupancy_pct={trans_sp['avg_fsu_occupancy_pct']:.4f}, "
                        f"fsus_per_gbps={trans_sp['occupied_fsus_per_gbps']:.6f}\n\n"
                    )

        steady_requests += 1
        br_key = f"{int(bitrate)}G"
        if br_key not in per_bitrate_counts:
            per_bitrate_counts[br_key] = {"requests": 0, "blocked": 0}
        offered_bitrate_gbps += float(bitrate)
        per_bitrate_counts[br_key]["requests"] += 1
        if res.get("status") == "SUCCESS":
            provisioned += 1
        else:
            failed += 1
            blocked_bitrate_gbps += float(bitrate)
            per_bitrate_counts[br_key]["blocked"] += 1
            if res.get("blocking_reason") == "spectrum":
                blocked_due_to_spectrum += 1
            else:
                blocked_due_to_qot += 1

        if 0 < failed < steady_requests:
            bp = failed / steady_requests
            rel_ci = z * math.sqrt((1.0 - bp) / (steady_requests * bp))
        else:
            rel_ci = None

        if steady_requests % 1000 == 0 and output_path is not None:
            stage_bp = failed / steady_requests
            ci_str = f"{rel_ci:.4f}" if rel_ci is not None else "N/A"
            stage_summary = _summarize_window(
                steady_acc,
                max(0.0, virtual_time - transient_duration),
                total_network_fsus,
            )
            stage_rp = stage_summary["resources_and_power"]
            stage_sp = stage_summary["spectrum"]
            with open(output_path, "a", encoding="utf-8") as f:
                f.write(
                    f"[{steady_requests}] successful_requests={provisioned}, "
                    f"blocked_requests_qot={blocked_due_to_qot}, "
                    f"blocked_requests_spectrum={blocked_due_to_spectrum}, "
                    f"blocking_probability={stage_bp:.6f}, ci={ci_str}, "
                    f"avg_plugs={stage_rp['avg_pluggables']:.2f}, peak_plugs={stage_rp['peak_pluggables']}, "
                    f"avg_power_w={stage_rp['avg_power_w']:.2f}, peak_power_w={stage_rp['peak_power_w']:.2f}, "
                    f"e_bit_w_per_gbps={stage_rp['energy_per_bit_w_per_gbps']:.6f}, "
                    f"fsu_occupancy_pct={stage_sp['avg_fsu_occupancy_pct']:.4f}, "
                    f"fsus_per_gbps={stage_sp['occupied_fsus_per_gbps']:.6f}\n"
                )

        ci_reached = (
            steady_requests >= min_steady_requests
            and rel_ci is not None
            and rel_ci <= ci_threshold
        )
        max_reached = (
            max_steady_requests is not None
            and steady_requests >= max_steady_requests
        )
        if ci_reached or max_reached:
            stop_reason = "ci_threshold" if ci_reached else "max_requests"
            break

    elapsed_raw = time.perf_counter() - start_wall
    elapsed_sec = round(elapsed_raw, 3)
    total_requests = transient_requests + steady_requests
    avg_exec_ms = round((elapsed_raw * 1000.0) / total_requests, 3) if total_requests > 0 else 0.0
    avg_algo_ms = round(total_algo_time_ms / total_requests, 3) if total_requests > 0 else 0.0
    blocking_prob, bbp, per_bitrate_blocking = _compute_blocking_metrics(
        steady_requests=steady_requests,
        failed=failed,
        offered_bitrate_gbps=offered_bitrate_gbps,
        blocked_bitrate_gbps=blocked_bitrate_gbps,
        per_bitrate_counts=per_bitrate_counts,
    )
    transient_window_s = min(virtual_time, transient_duration)
    steady_window_s = max(0.0, virtual_time - transient_duration)
    transient_metrics = _summarize_window(
        trans_acc, transient_window_s, total_network_fsus
    )
    steady_metrics = _summarize_window(
        steady_acc, steady_window_s, total_network_fsus
    )

    return {
        "erlang": erlang,
        "bitrate_label": bitrate_label,
        "traffic_profile": traffic_profile,
        "random_seed": random_seed,
        "transient_requests": transient_requests,
        "steady_requests": steady_requests,
        "provisioned": provisioned,
        "failed": failed,
        "blocked_due_to_qot": blocked_due_to_qot,
        "blocked_due_to_spectrum": blocked_due_to_spectrum,
        "blocking_probability": blocking_prob,
        "bandwidth_blocking_probability": bbp,
        "per_bitrate_blocking": per_bitrate_blocking,
        "relative_ci": round(rel_ci, 6) if rel_ci is not None else None,
        "stop_reason": stop_reason,
        "execution_time_sec": elapsed_sec,
        "avg_execution_time_ms": avg_exec_ms,
        "avg_algo_time_ms": avg_algo_ms,
        "steady_window_s": steady_metrics["window_s"],
        "resources_and_power": steady_metrics["resources_and_power"],
        "spectrum": steady_metrics["spectrum"],
        "transient_metrics": transient_metrics,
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
        "traffic_profile": stats["traffic_profile"],
        "random_seed": stats["random_seed"],
        "load": stats["erlang"],
        "transient_requests": stats["transient_requests"],
        "steady_requests": stats["steady_requests"],
        "successful_requests": stats["provisioned"],
        "blocked_requests": stats["failed"],
        "blocked_due_to_qot": stats["blocked_due_to_qot"],
        "blocked_due_to_spectrum": stats["blocked_due_to_spectrum"],
        "blocking_probability": stats["blocking_probability"],
        "bandwidth_blocking_probability": stats["bandwidth_blocking_probability"],
        "per_bitrate_blocking": stats["per_bitrate_blocking"],
        "relative_ci": stats["relative_ci"],
        "stop_reason": stats["stop_reason"],
        "execution_time_sec": stats["execution_time_sec"],
        "avg_execution_time_ms": stats["avg_execution_time_ms"],
        "avg_algo_time_ms": stats["avg_algo_time_ms"],
        "steady_window_s": stats["steady_window_s"],
        "resources_and_power": stats["resources_and_power"],
        "spectrum": stats["spectrum"],
    }
    with open(output_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, indent=4) + "\n\n")
