# python tests/test_gmrsa.py --sprint=1
# python tests/test_gmrsa.py --sprint=2
# python tests/test_gmrsa.py --sprint=3
# python tests/test_gmrsa.py --sprint=4
# python tests/test_gmrsa.py
import argparse
import collections
import json
import logging
import os
import random
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict

from dotenv import load_dotenv

SIM_ROOT = Path(__file__).resolve().parent.parent
if str(SIM_ROOT) not in sys.path:
    sys.path.insert(0, str(SIM_ROOT))

load_dotenv(SIM_ROOT / ".env")
if os.getenv("POSTGRES_HOST") == "db" and not Path("/.dockerenv").exists():
    os.environ["POSTGRES_HOST"] = "localhost"

from app import db, enums, gmrsa, helpers, qot  # noqa: E402
from sim_orchestrator import helpers as sim_helpers  # noqa: E402
from sim_orchestrator import parameters  # noqa: E402

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] [%(name)s]: %(message)s",
)
logger = logging.getLogger("test_gmrsa.py")


def _expect_raises(exc_type: type[BaseException], fn: Callable[..., Any], *args: Any, **kwargs: Any) -> str:
    try:
        fn(*args, **kwargs)
    except exc_type as exc:
        return str(exc)
    raise AssertionError(f"Expected {exc_type.__name__} from {fn.__name__}")


def _post_json(url: str, payload: Dict[str, Any] | None = None, timeout: int = 30) -> Dict[str, Any]:
    body = json.dumps(payload).encode("utf-8") if payload is not None else b""
    request = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {err.code} on {url}: {raw}") from err
    except urllib.error.URLError as err:
        raise RuntimeError(f"Connection failed on {url}: {err.reason}") from err


def _reset_live_topology(api_url: str) -> Dict[str, Any]:
    full_bitmap = (1 << enums.slots) - 1
    with db.get_db_cursor(commit=True) as cur:
        cur.execute("TRUNCATE TABLE media_channels RESTART IDENTITY CASCADE;")
        cur.execute("UPDATE links SET bitmap = %s;", (full_bitmap,))
    return _post_json(f"{api_url.rstrip('/')}/api/graph/update")


def run_sprint1(api_url: str) -> None:
    logger.info("=== Sprint 1 Verification: Config, _GMRSA_CACHE, Best-Fit, Multi-Hop BFS, Hold-Off ===")

    # 1. Config & Dynamic Capacity Filtering
    orig_caps = list(parameters.grooming_pipe_capacities)
    try:
        logger.info(
            "[Sprint1.1 Config & CapacityFilter] terminal_device=%s | grooming_pipe_capacities=%s | "
            "enable_multi_hop=%s | enable_hybrid_stitching=%s | hold_off_mode=%s | "
            "idle_hold_off=%s | cold_pair_threshold=%s",
            parameters.terminal_device,
            parameters.grooming_pipe_capacities,
            parameters.enable_multi_hop,
            parameters.enable_hybrid_stitching,
            parameters.hold_off_mode,
            parameters.idle_hold_off,
            parameters.cold_pair_threshold,
        )
        supported_live = gmrsa.get_supported_transceiver_bitrates_gbps()
        assert supported_live == [100.0, 200.0, 400.0], f"Unexpected live modes: {supported_live}"
        elig_100 = gmrsa.get_eligible_pipe_capacities(100)
        elig_200 = gmrsa.get_eligible_pipe_capacities(200)
        elig_400 = gmrsa.get_eligible_pipe_capacities(400)
        elig_600 = gmrsa.get_eligible_pipe_capacities(600)
        assert elig_100 == [400] and elig_200 == [400] and elig_400 == [400] and elig_600 == []
        logger.info(
            "[Sprint1.1 Config & CapacityFilter] live_modes=%s | eligible_100G=%s | eligible_200G=%s | "
            "eligible_400G=%s | eligible_600G=%s",
            supported_live,
            elig_100,
            elig_200,
            elig_400,
            elig_600,
        )

        parameters.grooming_pipe_capacities = [400, 800]
        live_filtered = gmrsa.get_eligible_pipe_capacities(200)
        mock_200 = gmrsa.get_eligible_pipe_capacities(200, supported_mode_bitrates_gbps=[100, 200, 400, 800])
        mock_600 = gmrsa.get_eligible_pipe_capacities(600, supported_mode_bitrates_gbps=[100, 200, 400, 800])
        mock_1000 = gmrsa.get_eligible_pipe_capacities(1000, supported_mode_bitrates_gbps=[100, 200, 400, 800])
        assert live_filtered == [400]
        assert mock_200 == [800, 400] and mock_600 == [800] and mock_1000 == []
        logger.info(
            "[Sprint1.1 Config & CapacityFilter] status=PASS | cfg=[400,800]_live_200G=%s | "
            "mock800_200G=%s | mock800_600G=%s | mock800_1000G=%s",
            live_filtered,
            mock_200,
            mock_600,
            mock_1000,
        )
    finally:
        parameters.grooming_pipe_capacities = orig_caps

    # 2. Undirected Pair Key Symmetry
    k_fwd = gmrsa.pair_key("london", "paris")
    k_rev = gmrsa.pair_key("paris", "london")
    k_trim = gmrsa.pair_key(" berlin ", "amsterdam")
    assert k_fwd == k_rev == ("london", "paris")
    assert k_trim == ("amsterdam", "berlin")
    self_err = _expect_raises(ValueError, gmrsa.pair_key, "london", "london")
    empty_err = _expect_raises(ValueError, gmrsa.pair_key, "", "paris")
    logger.info(
        "[Sprint1.2 PairKey] status=PASS | fwd=%s | rev=%s | trim=%s | self_loop_err=%r | empty_err=%r",
        k_fwd,
        k_rev,
        k_trim,
        self_err,
        empty_err,
    )

    # 3. Strict Capacity, Best-Fit Selection, Atomic Attach Rollback, & Idle Cancellation
    gmrsa.reset_gmrsa_state()
    p1 = gmrsa.register_big_pipe("pipe-1", "london", "paris", 400, virtual_time=0.0, status="active")
    att1 = gmrsa.attach_demand_to_pipes([p1], 200, demand_uuid="d1", virtual_time=0.0, holding_time=60.0)
    assert p1["remaining_capacity_gbps"] == 200.0
    assert att1["idle_hits"] == 0 and att1["idle_power_cancelled_w"] == 0.0
    logger.info(
        "[Sprint1.3 BestFit & IdleCancel] pipe=pipe-1 | attached=d1 (200G, t=0..60s) | rem_gbps=%g | "
        "logical_hops=%d | transit_gbps=%g",
        p1["remaining_capacity_gbps"],
        att1["logical_hops"],
        att1["transit_gbps"],
    )

    fit_400_before = gmrsa.find_single_hop_pipe("london", "paris", 400)
    fit_200_before = gmrsa.find_single_hop_pipe("paris", "london", 200)
    fit_100_before = gmrsa.find_single_hop_pipe("paris", "london", 100)
    assert fit_400_before is None
    assert fit_200_before is not None and fit_200_before["channel_uuid"] == "pipe-1"
    assert fit_100_before is not None and fit_100_before["channel_uuid"] == "pipe-1"
    logger.info(
        "[Sprint1.3 BestFit & IdleCancel] strict_cap: req_400G=%s | req_200G=%s | req_100G=%s",
        fit_400_before,
        fit_200_before["channel_uuid"],
        fit_100_before["channel_uuid"],
    )

    p2 = gmrsa.register_big_pipe("pipe-2", "paris", "london", 400, virtual_time=5.0, status="idle")
    assert p2["status"] == "idle" and p2["hold_gen"] == 1
    bf_200 = gmrsa.select_best_fit_pipe("london", "paris", 200)
    assert bf_200 is not None and bf_200["channel_uuid"] == "pipe-1"
    logger.info(
        "[Sprint1.3 BestFit & IdleCancel] best_fit: req_200G | candidates=[pipe-1:200G:active, pipe-2:400G:idle] | selected=%s",
        bf_200["channel_uuid"],
    )

    rollback_err = _expect_raises(
        ValueError,
        gmrsa.attach_demand_to_pipes,
        [p1, p2],
        300,
        demand_uuid="d_fail",
        virtual_time=10.0,
    )
    assert p1["remaining_capacity_gbps"] == 200.0
    assert p2["remaining_capacity_gbps"] == 400.0
    assert p2["status"] == "idle" and p2["hold_gen"] == 1
    assert "d_fail" not in gmrsa._GMRSA_DEMANDS
    logger.info(
        "[Sprint1.3 BestFit & IdleCancel] atomic_rollback: req_300G on [pipe-1,pipe-2] | err=%r | "
        "pipe1_rem=%g | pipe2_rem=%g | pipe2_status=%s | pipe2_hold_gen=%d",
        rollback_err,
        p1["remaining_capacity_gbps"],
        p2["remaining_capacity_gbps"],
        p2["status"],
        p2["hold_gen"],
    )

    picked_400 = gmrsa.find_single_hop_pipe("paris", "london", 400)
    assert picked_400 is not None and picked_400["channel_uuid"] == "pipe-2"
    att2 = gmrsa.attach_demand_to_pipes(
        [picked_400],
        400,
        demand_uuid="d2",
        src="paris",
        dst="london",
        virtual_time=12.0,
        holding_time=30.0,
    )
    assert p2["status"] == "active" and p2["hold_gen"] == 2 and p2["last_idle_gen"] == 2
    assert p2["remaining_capacity_gbps"] == 0.0
    assert att2["idle_hits"] == 1 and att2["idle_power_cancelled_w"] == 45.4
    logger.info(
        "[Sprint1.3 BestFit & IdleCancel] status=PASS | pipe=pipe-2 | status: idle->%s | hold_gen: 1->%d | "
        "rem_gbps=%g | idle_hits=%d | idle_power_cancelled_w=%.2f",
        p2["status"],
        p2["hold_gen"],
        p2["remaining_capacity_gbps"],
        att2["idle_hits"],
        att2["idle_power_cancelled_w"],
    )

    # 4. Bounded Multi-Hop Virtual BFS
    gmrsa.reset_gmrsa_state()
    p_ab = gmrsa.register_big_pipe("p-ab", "amsterdam", "brussels", 400)
    gmrsa.attach_demand_to_pipes([p_ab], 200, demand_uuid="d_ab")
    p_bc = gmrsa.register_big_pipe("p-bc", "brussels", "paris", 400)
    gmrsa.attach_demand_to_pipes([p_bc], 100, demand_uuid="d_bc")
    p_cd = gmrsa.register_big_pipe("p-cd", "paris", "lyon", 400)
    gmrsa.attach_demand_to_pipes([p_cd], 200, demand_uuid="d_cd")

    chain_2_fwd = gmrsa.find_multi_hop_pipes("amsterdam", "paris", 200, max_logical_hops=2)
    chain_2_rev = gmrsa.find_multi_hop_pipes("paris", "amsterdam", 200, max_logical_hops=2)
    chain_300_fail = gmrsa.find_multi_hop_pipes("amsterdam", "paris", 300, max_logical_hops=2)
    chain_3_capped = gmrsa.find_multi_hop_pipes("amsterdam", "lyon", 200, max_logical_hops=2)
    chain_3_ok = gmrsa.find_multi_hop_pipes("amsterdam", "lyon", 200, max_logical_hops=3)
    assert chain_2_fwd is not None and [p["channel_uuid"] for p in chain_2_fwd] == ["p-ab", "p-bc"]
    assert chain_2_rev is not None and [p["channel_uuid"] for p in chain_2_rev] == ["p-bc", "p-ab"]
    assert chain_300_fail is None
    assert chain_3_capped is None
    assert chain_3_ok is not None and [p["channel_uuid"] for p in chain_3_ok] == ["p-ab", "p-bc", "p-cd"]

    att_mh = gmrsa.attach_demand_to_pipes(
        chain_3_ok,
        200,
        demand_uuid="d_ad",
        src="amsterdam",
        dst="lyon",
        provision_mode="multi_hop_groomed",
    )
    assert att_mh["logical_hops"] == 3 and att_mh["transit_gbps"] == 400.0
    assert [p_ab["remaining_capacity_gbps"], p_bc["remaining_capacity_gbps"], p_cd["remaining_capacity_gbps"]] == [
        0.0,
        100.0,
        0.0,
    ]
    gmrsa.register_big_pipe("p-ab-2", "brussels", "amsterdam", 400)
    chain_parallel = gmrsa.find_multi_hop_pipes("amsterdam", "paris", 100, max_logical_hops=2)
    assert chain_parallel is not None and [p["channel_uuid"] for p in chain_parallel] == ["p-ab-2", "p-bc"]
    assert gmrsa.find_multi_hop_pipes("amsterdam", "brussels", 100, max_logical_hops=1) is None
    logger.info(
        "[Sprint1.4 MultiHopBFS] status=PASS | 2hop_fwd=%s | 2hop_rev=%s | req_300G=%s | "
        "3hop_cap2=%s | 3hop_cap3=%s | logical_hops=%d | transit_gbps=%.1f | rem_after=%s | parallel_pick=%s",
        [p["channel_uuid"] for p in chain_2_fwd],
        [p["channel_uuid"] for p in chain_2_rev],
        chain_300_fail,
        chain_3_capped,
        [p["channel_uuid"] for p in chain_3_ok],
        att_mh["logical_hops"],
        att_mh["transit_gbps"],
        [p_ab["remaining_capacity_gbps"], p_bc["remaining_capacity_gbps"], p_cd["remaining_capacity_gbps"]],
        [p["channel_uuid"] for p in chain_parallel],
    )

    # 5. Running-Mean Hold-Off Engine
    orig_mode = parameters.hold_off_mode
    orig_idle = parameters.idle_hold_off
    orig_cold = parameters.cold_pair_threshold
    try:
        gmrsa.reset_gmrsa_state()
        parameters.idle_hold_off = 10
        parameters.cold_pair_threshold = 30.0
        parameters.hold_off_mode = "adaptive"

        gap_k0 = gmrsa.get_pair_mean_gap("london", "paris")
        tau_k0 = gmrsa.compute_hold_off("london", "paris")
        gmrsa.record_pair_arrival("london", "paris", virtual_time=5.0)
        gap_k1 = gmrsa.get_pair_mean_gap("paris", "london")
        tau_k1 = gmrsa.compute_hold_off("paris", "london")
        gmrsa.record_pair_arrival("paris", "london", virtual_time=17.0)
        gap_k2 = gmrsa.get_pair_mean_gap("london", "paris")
        tau_k2 = gmrsa.compute_hold_off("london", "paris")
        gmrsa.record_pair_arrival("london", "paris", virtual_time=35.0)
        gmrsa.record_pair_arrival("paris", "london", virtual_time=21.0)
        gap_k4 = gmrsa.get_pair_mean_gap("london", "paris")
        tau_k4 = gmrsa.compute_hold_off("london", "paris")
        assert (gap_k0, tau_k0, gap_k1, tau_k1) == (10.0, 10.0, 10.0, 10.0)
        assert (gap_k2, tau_k2, gap_k4, tau_k4) == (12.0, 12.0, 10.0, 10.0)

        parameters.hold_off_mode = "none"
        tau_none = gmrsa.compute_hold_off("london", "paris")
        parameters.hold_off_mode = "fixed"
        tau_fixed = gmrsa.compute_hold_off("london", "paris")
        parameters.idle_hold_off = 50
        tau_fixed_capped = gmrsa.compute_hold_off("london", "paris")
        parameters.idle_hold_off = 10
        assert (tau_none, tau_fixed, tau_fixed_capped) == (0.0, 10.0, 30.0)

        parameters.hold_off_mode = "adaptive"
        gmrsa.record_pair_arrival("rome", "milan", virtual_time=0.0)
        gmrsa.record_pair_arrival("milan", "rome", virtual_time=30.0)
        warm_gap = gmrsa.get_pair_mean_gap("rome", "milan")
        warm_cold = gmrsa.is_cold_pair("rome", "milan")
        warm_tau = gmrsa.compute_hold_off("rome", "milan")
        assert warm_gap == 30.0 and not warm_cold and warm_tau == 30.0

        gmrsa.record_pair_arrival("athens", "oslo", virtual_time=0.0)
        gmrsa.record_pair_arrival("oslo", "athens", virtual_time=45.0)
        cold_gap = gmrsa.get_pair_mean_gap("athens", "oslo")
        cold_flag = gmrsa.is_cold_pair("athens", "oslo")
        cold_tau = gmrsa.compute_hold_off("athens", "oslo")
        assert cold_gap == 45.0 and cold_flag and cold_tau == 0.0

        parameters.hold_off_mode = "invalid_mode"
        bad_mode_err = _expect_raises(ValueError, gmrsa.compute_hold_off, "london", "paris")
        logger.info(
            "[Sprint1.5 HoldOffEngine] status=PASS | adaptive_k0=%.2fs | adaptive_k1=%.2fs | "
            "adaptive_k2=%.2fs | adaptive_k4=%.2fs | none=%.2fs | fixed=%.2fs | fixed_cap=%.2fs | "
            "boundary(rome-milan): gap=%.2fs cold=%s tau=%.2fs | cold(athens-oslo): gap=%.2fs cold=%s tau=%.2fs | "
            "invalid_mode_err=%r",
            tau_k0,
            tau_k1,
            tau_k2,
            tau_k4,
            tau_none,
            tau_fixed,
            tau_fixed_capped,
            warm_gap,
            warm_cold,
            warm_tau,
            cold_gap,
            cold_flag,
            cold_tau,
            bad_mode_err,
        )
    finally:
        parameters.hold_off_mode = orig_mode
        parameters.idle_hold_off = orig_idle
        parameters.cold_pair_threshold = orig_cold

    # 6. Cache Summary & Reset Hook (local + live DB + Flask API)
    gmrsa.reset_gmrsa_state()
    p_r = gmrsa.register_big_pipe("p-reset", "london", "paris", 400)
    gmrsa.attach_demand_to_pipes([p_r], 100, demand_uuid="d_reset")
    gmrsa.record_pair_arrival("london", "paris", virtual_time=10.0)
    summary_before = gmrsa.get_gmrsa_cache_summary()
    assert summary_before["pairs"] == 1 and summary_before["total_pipes"] == 1
    assert summary_before["active_pipes"] == 1 and summary_before["active_demands"] == 1
    assert summary_before["pair_stats_entries"] == 1 and summary_before["bytes"] > 0

    gmrsa.reset_gmrsa_state()
    summary_after = gmrsa.get_gmrsa_cache_summary()
    assert summary_after["pairs"] == 0 and summary_after["total_pipes"] == 0
    assert summary_after["active_demands"] == 0 and summary_after["pair_stats_entries"] == 0

    p_h = gmrsa.register_big_pipe("p-hook", "london", "paris", 400)
    gmrsa.attach_demand_to_pipes([p_h], 100, demand_uuid="d_hook")
    gmrsa.record_pair_arrival("london", "paris", virtual_time=20.0)
    helpers.update_graph_from_db()
    summary_hook = gmrsa.get_gmrsa_cache_summary()
    assert summary_hook["pairs"] == 0 and summary_hook["total_pipes"] == 0
    assert summary_hook["active_demands"] == 0 and summary_hook["pair_stats_entries"] == 0

    api_res = _reset_live_topology(api_url)
    assert api_res.get("status") == "SUCCESS", f"Unexpected /api/graph/update response: {api_res}"
    logger.info(
        "[Sprint1.6 CacheSummary & ResetHook] status=PASS | before=%s | after_reset=%s | "
        "after_update_graph_from_db=%s | api_graph_update=%s",
        summary_before,
        summary_after,
        summary_hook,
        api_res,
    )

    logger.info("Sprint 1 verification result: status=PASS | checks=6/6")


def _get_active_media_channel_count() -> int:
    with db.get_db_cursor() as cur:
        cur.execute("SELECT COUNT(*) AS cnt FROM media_channels WHERE status = 'active';")
        row = cur.fetchone()
    return int(row["cnt"]) if row else 0


def _snapshot_link_state() -> Dict[str, Any]:
    graph_bms = {
        str(d["uuid"]): int(d["bitmap"])
        for _, _, _, d in helpers.TOPOLOGY_GRAPH.edges(keys=True, data=True)
    }
    return {
        "graph_bms": graph_bms,
        "link_hash_map": dict(helpers.link_hash_map),
        "db_active": _get_active_media_channel_count(),
        "cache_summary": gmrsa.get_gmrsa_cache_summary(),
    }


def _set_pair_bitmaps(u: str, v: str, bitmaps: list[int]) -> list[tuple[str, tuple[str, str], int]]:
    saved: list[tuple[str, tuple[str, str], int]] = []
    edges = list(helpers.TOPOLOGY_GRAPH[u][v].values())
    for idx, edge_data in enumerate(edges):
        l_id = str(edge_data["uuid"])
        l_key = edge_data["link_key"]
        saved.append((l_id, l_key, int(edge_data["bitmap"])))
        new_bm = int(bitmaps[idx]) if idx < len(bitmaps) else 0
        edge_data["bitmap"] = new_bm
        edge_data["slots"] = new_bm.bit_count()
        helpers.link_hash_map[l_key] = new_bm
    return saved


def _restore_pair_bitmaps(saved: list[tuple[str, tuple[str, str], int]]) -> None:
    by_id = {
        str(d["uuid"]): d
        for _, _, _, d in helpers.TOPOLOGY_GRAPH.edges(keys=True, data=True)
    }
    for l_id, l_key, old_bm in saved:
        edge_data = by_id[l_id]
        edge_data["bitmap"] = old_bm
        edge_data["slots"] = old_bm.bit_count()
        helpers.link_hash_map[l_key] = old_bm


def run_sprint2(api_url: str) -> None:
    logger.info("=== Sprint 2 Verification: Big-Pipe Probe, Hybrid Partial Stitching & 5-Step Provisioning ===")

    def _reset_all() -> None:
        _reset_live_topology(api_url)
        helpers.update_graph_from_db()

    # 1. Step 4: Warm sub-rate promotion, cold sub-rate skip, & cold full-rate big-pipe
    _reset_all()
    warm_res = gmrsa.provision_gmrsa("london", "paris", 100, virtual_time=0.0, holding_time=60.0)
    assert warm_res["status"] == "SUCCESS"
    assert warm_res["provision_mode"] == "new_big_pipe"
    assert warm_res["qot"]["selected_mode"]["format"] == "400G-E-65"
    assert warm_res["new_pipes"][0]["remaining_capacity_gbps"] == 300.0
    assert warm_res["physical_delta"] == {"pluggable_count": 2, "lightpath_power_w": 45.4, "occupied_fsus": 6}
    assert warm_res["delivered_bitrate_gbps"] == 100.0

    # Cold pair: madrid <-> barcelona (mean_gap = 45.0s > 30.0s) skips sub-rate promotion
    gmrsa.record_pair_arrival("madrid", "barcelona", virtual_time=0.0)
    cold_sub = gmrsa.provision_gmrsa("madrid", "barcelona", 100, virtual_time=45.0, holding_time=60.0)
    assert cold_sub["status"] == "SUCCESS"
    assert cold_sub["provision_mode"] == "fallback"
    assert cold_sub["qot"]["selected_mode"]["format"] == "100G-O-31.5"
    assert cold_sub["new_pipes"] == [] and cold_sub["reused_pipes"] == []
    assert cold_sub["physical_delta"]["pluggable_count"] == 2
    assert cold_sub["physical_delta"]["lightpath_power_w"] == 37.2
    assert cold_sub["physical_delta"]["occupied_fsus"] == 3
    assert gmrsa.pair_key("madrid", "barcelona") not in gmrsa._GMRSA_CACHE

    # Cold pair full-rate 400G: berlin <-> hamburg still opens direct 400G big pipe
    gmrsa.record_pair_arrival("berlin", "hamburg", virtual_time=0.0)
    cold_full = gmrsa.provision_gmrsa("berlin", "hamburg", 400, virtual_time=45.0, holding_time=60.0)
    assert cold_full["status"] == "SUCCESS"
    assert cold_full["provision_mode"] == "new_big_pipe"
    assert cold_full["qot"]["selected_mode"]["format"] == "400G-E-65"
    assert cold_full["new_pipes"][0]["remaining_capacity_gbps"] == 0.0
    logger.info(
        "[Sprint2.1 Step4 WarmPromotion & ColdSkip] status=PASS | warm_100G=%s/%s(rem=300,fsus=%d,power=%.1f) | "
        "cold_100G=%s/%s(fsus=%d,power=%.1f) | cold_400G=%s/%s",
        warm_res["provision_mode"],
        warm_res["qot"]["selected_mode"]["format"],
        warm_res["physical_delta"]["occupied_fsus"],
        warm_res["physical_delta"]["lightpath_power_w"],
        cold_sub["provision_mode"],
        cold_sub["qot"]["selected_mode"]["format"],
        cold_sub["physical_delta"]["occupied_fsus"],
        cold_sub["physical_delta"]["lightpath_power_w"],
        cold_full["provision_mode"],
        cold_full["qot"]["selected_mode"]["format"],
    )

    # 2. Step 1: Bidirectional single-hop grooming
    sh_res = gmrsa.provision_gmrsa("paris", "london", 200, virtual_time=12.0, holding_time=45.0)
    assert sh_res["status"] == "SUCCESS"
    assert sh_res["provision_mode"] == "single_hop_groomed"
    assert sh_res["physical_delta"] == {"pluggable_count": 0, "lightpath_power_w": 0.0, "occupied_fsus": 0}
    assert sh_res["logical_hops"] == 1 and sh_res["transit_gbps"] == 0.0
    assert sh_res["reused_pipes"][0]["remaining_capacity_gbps"] == 100.0
    logger.info(
        "[Sprint2.2 Step1 SingleHopGrooming] status=PASS | rev(paris->london 200G) | mode=%s | "
        "delta=%s | rem_gbps=%g | logical_hops=%d | transit_gbps=%g",
        sh_res["provision_mode"],
        sh_res["physical_delta"],
        sh_res["reused_pipes"][0]["remaining_capacity_gbps"],
        sh_res["logical_hops"],
        sh_res["transit_gbps"],
    )

    # 3. Step 3: Hybrid Partial Stitching (reuse held london-paris idle pipe + bridge paris-milan)
    _reset_all()
    seed_lp = gmrsa.provision_gmrsa("london", "paris", 400, virtual_time=0.0, holding_time=10.0)
    assert seed_lp["status"] == "SUCCESS" and seed_lp["provision_mode"] == "new_big_pipe"
    lp_uuid = seed_lp["new_pipes"][0]["channel_uuid"]
    lp_pipe = gmrsa._GMRSA_PIPES_BY_UUID[lp_uuid]
    # Simulate pipe placed into idle hold-off (0 active demands, hold_gen=1, remaining=400G)
    lp_pipe["demands"].clear()
    lp_pipe["remaining_capacity_gbps"] = 400.0
    lp_pipe["status"] = "idle"
    lp_pipe["hold_gen"] = 1
    lp_pipe["last_idle_gen"] = 1

    stitch_res = gmrsa.provision_gmrsa("london", "milan", 200, virtual_time=10.0, holding_time=60.0)
    assert stitch_res["status"] == "SUCCESS"
    assert stitch_res["provision_mode"] == "hybrid_stitched"
    assert len(stitch_res["reused_pipes"]) == 1
    assert len(stitch_res["new_pipes"]) == 1
    assert stitch_res["reused_pipes"][0]["channel_uuid"] == lp_uuid
    assert stitch_res["idle_hits"] == 1
    assert stitch_res["idle_power_cancelled_w"] == 45.4
    assert lp_pipe["status"] == "active" and lp_pipe["hold_gen"] == 2
    assert stitch_res["logical_hops"] == 2
    assert stitch_res["transit_gbps"] == 200.0
    assert stitch_res["physical_delta"] == {"pluggable_count": 2, "lightpath_power_w": 45.4, "occupied_fsus": 18}
    assert stitch_res["new_pipes"][0]["pair"] == ["milan", "paris"]
    assert stitch_res["new_pipes"][0]["remaining_capacity_gbps"] == 200.0
    logger.info(
        "[Sprint2.3 Step3 HybridPartialStitching] status=PASS | mode=%s | reused=%s(idle_hits=%d,gen=%d) | "
        "new=%s(rem=%g) | delta=%s | logical_hops=%d | transit_gbps=%g",
        stitch_res["provision_mode"],
        stitch_res["reused_pipes"][0]["pair"],
        stitch_res["idle_hits"],
        lp_pipe["hold_gen"],
        stitch_res["new_pipes"][0]["pair"],
        stitch_res["new_pipes"][0]["remaining_capacity_gbps"],
        stitch_res["physical_delta"],
        stitch_res["logical_hops"],
        stitch_res["transit_gbps"],
    )

    # 4. Step 2: Full Multi-Hop Grooming across (milan, paris) + (paris, london)
    mh_res = gmrsa.provision_gmrsa("milan", "london", 200, virtual_time=15.0, holding_time=60.0)
    assert mh_res["status"] == "SUCCESS"
    assert mh_res["provision_mode"] == "multi_hop_groomed"
    assert mh_res["physical_delta"] == {"pluggable_count": 0, "lightpath_power_w": 0.0, "occupied_fsus": 0}
    assert mh_res["logical_hops"] == 2
    assert mh_res["transit_gbps"] == 200.0
    assert all(p["remaining_capacity_gbps"] == 0.0 for p in mh_res["reused_pipes"])
    logger.info(
        "[Sprint2.4 Step2 MultiHopGrooming] status=PASS | rev(milan->london 200G) | mode=%s | "
        "delta=%s | logical_hops=%d | transit_gbps=%g | rems=%s",
        mh_res["provision_mode"],
        mh_res["physical_delta"],
        mh_res["logical_hops"],
        mh_res["transit_gbps"],
        [p["remaining_capacity_gbps"] for p in mh_res["reused_pipes"]],
    )

    # 5. Step 5: Long-haul fallback (no splitting from scratch when 0 pipes exist)
    _reset_all()
    fb_res = gmrsa.provision_gmrsa("london", "milan", 400, virtual_time=0.0, holding_time=60.0)
    assert fb_res["status"] == "SUCCESS"
    assert fb_res["provision_mode"] == "fallback"
    assert fb_res["qot"]["selected_mode"]["format"] == "200G-E-60"
    assert fb_res["physical_delta"] == {"pluggable_count": 4, "lightpath_power_w": 86.0, "occupied_fsus": 48}
    assert fb_res["reused_pipes"] == [] and fb_res["new_pipes"] == []
    assert gmrsa._GMRSA_CACHE == {}
    logger.info(
        "[Sprint2.5 Step5 LongHaulFallback] status=PASS | london->milan 400G | mode=%s/%s | "
        "delta=%s | gmrsa_cache_empty=True",
        fb_res["provision_mode"],
        fb_res["qot"]["selected_mode"]["format"],
        fb_res["physical_delta"],
    )

    # 6. Atomic Rollback in Step 3 (QoT gap failure AND spectrum gap failure)
    _reset_all()
    gmrsa.register_big_pipe("seed-ps", "paris", "strasbourg", 400, virtual_time=0.0, status="active")
    snap_qot = _snapshot_link_state()
    sh_athens, cands_athens = helpers.get_sorted_node_candidates("london", "athens")
    fail_qot_stitch = gmrsa.try_hybrid_partial_stitching(
        src="london",
        dst="athens",
        bitrate_gbps=400,
        shortest_hops=sh_athens,
        node_candidates=cands_athens,
        eligible_caps=[400],
        virtual_time=1.0,
    )
    assert fail_qot_stitch is None
    assert _snapshot_link_state() == snap_qot, "QoT stitch failure mutated network/DB/cache state!"

    # Spectrum failure: mask all strasbourg<->zurich fibers to 0, then attempt london->zurich: 200G
    saved_sz = _set_pair_bitmaps("strasbourg", "zurich", [0, 0, 0])
    try:
        snap_spec = _snapshot_link_state()
        sh_zur, cands_zur = helpers.get_sorted_node_candidates("london", "zurich")
        fail_spec_stitch = gmrsa.try_hybrid_partial_stitching(
            src="london",
            dst="zurich",
            bitrate_gbps=200,
            shortest_hops=sh_zur,
            node_candidates=cands_zur,
            eligible_caps=[400],
            virtual_time=2.0,
        )
        assert fail_spec_stitch is None
        assert _snapshot_link_state() == snap_spec, "Spectrum stitch failure mutated network/DB/cache state!"
    finally:
        _restore_pair_bitmaps(saved_sz)
    logger.info(
        "[Sprint2.6 AtomicRollback] status=PASS | qot_fail(london->athens 400G)=None | "
        "spec_fail(london->zurich 200G)=None | db_active_before_after=%d/%d | graph_and_cache_unchanged=True",
        snap_qot["db_active"],
        _get_active_media_channel_count(),
    )

    # 7. Shared staged_bitmaps collision prevention across two segments sharing a physical link
    _reset_all()
    top_12_mask = ((1 << 12) - 1) << (enums.slots - 12)
    saved_lp = _set_pair_bitmaps("london", "paris", [top_12_mask, 0, 0])
    try:
        _, lp_cands = helpers.get_sorted_node_candidates("london", "paris")
        shared_staged: Dict[str, int] = {}
        seg1 = qot.evaluate_big_pipe_segment_qot(
            node_candidates=lp_cands,
            spectrum_checker=helpers.expand_node_to_parallel_for_spectrum_check,
            slot_stager=helpers.stage_path_slot_block,
            requested_bit_rate=200e9,
            eligible_capacities_gbps=[400],
            staged_bitmaps=shared_staged,
        )
        seg2 = qot.evaluate_big_pipe_segment_qot(
            node_candidates=lp_cands,
            spectrum_checker=helpers.expand_node_to_parallel_for_spectrum_check,
            slot_stager=helpers.stage_path_slot_block,
            requested_bit_rate=200e9,
            eligible_capacities_gbps=[400],
            staged_bitmaps=shared_staged,
        )
        seg3 = qot.evaluate_big_pipe_segment_qot(
            node_candidates=lp_cands,
            spectrum_checker=helpers.expand_node_to_parallel_for_spectrum_check,
            slot_stager=helpers.stage_path_slot_block,
            requested_bit_rate=200e9,
            eligible_capacities_gbps=[400],
            staged_bitmaps=shared_staged,
        )
        assert seg1.get("is_feasible") and seg1["spectrum_allocation"]["starting_index"] == 0
        assert seg2.get("is_feasible") and seg2["spectrum_allocation"]["starting_index"] == 6
        assert not seg3.get("is_feasible") and seg3.get("blocking_reason") == "spectrum"
        # Underlying DB/hash_map must remain completely untouched (check-only)
        assert _get_active_media_channel_count() == 0
        logger.info(
            "[Sprint2.7 SharedStagedBitmaps] status=PASS | seg1_start=%d | seg2_start=%d | "
            "seg3_reason=%s | db_active=0",
            seg1["spectrum_allocation"]["starting_index"],
            seg2["spectrum_allocation"]["starting_index"],
            seg3.get("blocking_reason"),
        )
    finally:
        _restore_pair_bitmaps(saved_lp)

    _reset_all()
    logger.info("Sprint 2 verification result: status=PASS | checks=7/7")


def _get_json(url: str, timeout: int = 30) -> Dict[str, Any]:
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/json"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {err.code} on {url}: {raw}") from err
    except urllib.error.URLError as err:
        raise RuntimeError(f"Connection failed on {url}: {err.reason}") from err


def _get_edge_fsus(api_url: str, u: str, v: str) -> tuple[int, int]:
    topo = _get_json(f"{api_url.rstrip('/')}/api/topology")
    key = "--".join(sorted((u, v)))
    for edge in topo.get("edges", []):
        if edge.get("id") == key:
            return int(edge["available_fsus"]), int(edge["total_fsus"])
    raise AssertionError(f"Edge '{key}' not found in /api/topology")


def _all_edges_full_free(api_url: str) -> bool:
    topo = _get_json(f"{api_url.rstrip('/')}/api/topology")
    return all(
        int(e["available_fsus"]) == int(e["total_fsus"])
        for e in topo.get("edges", [])
    )


def run_sprint3(api_url: str) -> None:
    logger.info("=== Sprint 3 Verification: Two-Event Teardown Lifecycle & Flask API Integration ===")
    base = api_url.rstrip("/")

    # 1. Reset DB & _GMRSA_CACHE via API
    rst = _reset_live_topology(base)
    assert rst.get("status") == "SUCCESS"
    cs0 = _post_json(f"{base}/api/cache/stats", {"erlang": 0})
    g0 = cs0["caches"]["_GMRSA_CACHE"]
    assert g0["total_pipes"] == 0 and g0["active_pipes"] == 0 and g0["idle_pipes"] == 0
    logger.info(
        "[Sprint3.1 ResetAndCacheStats] status=PASS | edges=%d | gmrsa_cache=%s",
        rst["edges"],
        g0,
    )

    # 2. A->C: 100G at t=0.0 opens 400G big pipe via HTTP /api/provision
    r1 = _post_json(
        f"{base}/api/provision",
        {"src": "london", "dst": "paris", "bitrate": 100, "virtual_time": 0.0, "holding_time": 30.0},
    )
    assert r1["status"] == "SUCCESS"
    assert r1["gmrsa"]["provision_mode"] == "new_big_pipe"
    assert r1["gmrsa"]["physical_delta"] == {"pluggable_count": 2, "lightpath_power_w": 45.4, "occupied_fsus": 6}
    assert float(r1["algo_time_ms"]) > 0.0
    d1_uuid = r1["gmrsa"]["demand_uuid"]
    pipe_uuid = r1["gmrsa"]["new_pipes"][0]["channel_uuid"]
    logger.info(
        "[Sprint3.2 ProvisionBigPipe] status=PASS | mode=%s | pipe=%s | d1=%s | delta=%s | algo_ms=%.3f",
        r1["gmrsa"]["provision_mode"],
        pipe_uuid,
        d1_uuid,
        r1["gmrsa"]["physical_delta"],
        r1["algo_time_ms"],
    )

    # 3. C->A: 200G at t=12.0 grooms bidirectionally into same pipe
    r2 = _post_json(
        f"{base}/api/provision",
        {"src": "paris", "dst": "london", "bitrate": 200, "virtual_time": 12.0, "holding_time": 45.0},
    )
    assert r2["status"] == "SUCCESS"
    assert r2["gmrsa"]["provision_mode"] == "single_hop_groomed"
    assert r2["gmrsa"]["physical_delta"] == {"pluggable_count": 0, "lightpath_power_w": 0.0, "occupied_fsus": 0}
    assert r2["spectrum_assignment"]["occupied_fsus"] == 0
    assert r2["spectrum_assignment"]["pluggable_count"] == 0
    assert r2["spectrum_assignment"]["reused_virtual_pipe"] is True
    assert r2["gmrsa"]["reused_pipes"][0]["channel_uuid"] == pipe_uuid
    d2_uuid = r2["gmrsa"]["demand_uuid"]
    logger.info(
        "[Sprint3.3 BidirectionalGroom] status=PASS | mode=%s | d2=%s | delta=%s | sa_fsus=%d | algo_ms=%.3f",
        r2["gmrsa"]["provision_mode"],
        d2_uuid,
        r2["gmrsa"]["physical_delta"],
        r2["spectrum_assignment"]["occupied_fsus"],
        r2["algo_time_ms"],
    )

    # 4. DEMAND_END of d1 (100G) at t=30.0 -> pipe stays active
    td1 = _post_json(
        f"{base}/api/teardown",
        {"uuid": d1_uuid, "event_type": "demand", "virtual_time": 30.0},
    )
    assert td1["status"] == "SUCCESS" and td1["released"] is True
    assert td1["released_pipes"] == [] and td1["scheduled_holdoffs"] == []
    assert td1["idle_power_added_w"] == 0.0
    logger.info(
        "[Sprint3.4 DemandEndStaysActive] status=PASS | d1=%s | released=%d | holdoffs=%d | idle_added_w=%.2f",
        d1_uuid,
        len(td1["released_pipes"]),
        len(td1["scheduled_holdoffs"]),
        td1["idle_power_added_w"],
    )

    # 5. DEMAND_END of d2 (200G) at t=57.0 -> pipe enters idle hold-off (hold_gen=1, mean_gap=12.0s)
    td2 = _post_json(
        f"{base}/api/teardown",
        {"uuid": d2_uuid, "event_type": "demand", "virtual_time": 57.0},
    )
    assert td2["status"] == "SUCCESS" and td2["released"] is True
    assert td2["released_pipes"] == []
    assert len(td2["scheduled_holdoffs"]) == 1
    ho1 = td2["scheduled_holdoffs"][0]
    assert ho1["channel_uuid"] == pipe_uuid and ho1["hold_gen"] == 1
    assert abs(ho1["teardown_time"] - 69.0) < 1e-6
    assert td2["idle_power_added_w"] == 45.4
    cs_idle = _post_json(f"{base}/api/cache/stats", {"erlang": 0})["caches"]["_GMRSA_CACHE"]
    assert cs_idle["active_pipes"] == 0 and cs_idle["idle_pipes"] == 1
    logger.info(
        "[Sprint3.5 EnterIdleHoldOff] status=PASS | pipe=%s | hold_gen=%d | teardown_t=%.2f | idle_added_w=%.2f | cache_idle=%d",
        pipe_uuid,
        ho1["hold_gen"],
        ho1["teardown_time"],
        td2["idle_power_added_w"],
        cs_idle["idle_pipes"],
    )

    # 6. Reuse idle pipe at t=60.0 (london -> paris: 400G) -> idle_hits=1, hold_gen=2
    r3 = _post_json(
        f"{base}/api/provision",
        {"src": "london", "dst": "paris", "bitrate": 400, "virtual_time": 60.0, "holding_time": 30.0},
    )
    assert r3["status"] == "SUCCESS"
    assert r3["gmrsa"]["provision_mode"] == "single_hop_groomed"
    assert r3["gmrsa"]["idle_hits"] == 1
    assert r3["gmrsa"]["idle_power_cancelled_w"] == 45.4
    assert r3["gmrsa"]["reused_pipes"][0]["hold_gen"] == 2
    d3_uuid = r3["gmrsa"]["demand_uuid"]
    logger.info(
        "[Sprint3.6 IdlePipeReuseHit] status=PASS | d3=%s | idle_hits=%d | idle_cancelled_w=%.2f | new_hold_gen=%d",
        d3_uuid,
        r3["gmrsa"]["idle_hits"],
        r3["gmrsa"]["idle_power_cancelled_w"],
        r3["gmrsa"]["reused_pipes"][0]["hold_gen"],
    )

    # 7. Stale PIPE_TEARDOWN(hold_gen=1) at t=69.0 -> HTTP 200 skipped_reused=True, FSUs still locked
    lp_avail_before, lp_total = _get_edge_fsus(base, "london", "paris")
    assert lp_avail_before == lp_total - 6
    td_stale = _post_json(
        f"{base}/api/teardown",
        {"uuid": pipe_uuid, "event_type": "pipe", "hold_gen": 1, "virtual_time": 69.0},
    )
    assert td_stale["status"] == "SUCCESS"
    assert td_stale["released"] is False and td_stale["skipped_reused"] is True
    lp_avail_after, _ = _get_edge_fsus(base, "london", "paris")
    assert lp_avail_after == lp_avail_before
    logger.info(
        "[Sprint3.7 StalePipeTeardownIgnored] status=PASS | req_gen=1 | skipped_reused=%s | lp_fsus=%d/%d",
        td_stale["skipped_reused"],
        lp_avail_after,
        lp_total,
    )

    # 8. DEMAND_END of d3 (400G) at t=90.0 + matching PIPE_TEARDOWN(hold_gen=2) -> 100% spectrum & DB freed
    td3 = _post_json(
        f"{base}/api/teardown",
        {"uuid": d3_uuid, "event_type": "demand", "virtual_time": 90.0},
    )
    assert td3["status"] == "SUCCESS" and len(td3["scheduled_holdoffs"]) == 1
    ho2 = td3["scheduled_holdoffs"][0]
    assert ho2["hold_gen"] == 2 and abs(ho2["teardown_time"] - 120.0) < 1e-6
    td_exp = _post_json(
        f"{base}/api/teardown",
        {"uuid": pipe_uuid, "event_type": "pipe", "hold_gen": 2, "virtual_time": 120.0},
    )
    assert td_exp["status"] == "SUCCESS" and td_exp["released"] is True
    assert td_exp["skipped_reused"] is False
    assert td_exp["idle_power_removed_w"] == 45.4
    assert _all_edges_full_free(base)
    assert _get_active_media_channel_count() == 0
    logger.info(
        "[Sprint3.8 MatchingPipeTeardown] status=PASS | hold_gen=%d | teardown_t=%.2f | "
        "idle_removed_w=%.2f | all_fsus_free=True | db_active=0",
        ho2["hold_gen"],
        ho2["teardown_time"],
        td_exp["idle_power_removed_w"],
    )

    # 9. Cold-pair immediate teardown + Step 5 fallback immediate teardown
    r_cold1 = _post_json(
        f"{base}/api/provision",
        {"src": "berlin", "dst": "hamburg", "bitrate": 400, "virtual_time": 0.0, "holding_time": 10.0},
    )
    td_c1 = _post_json(
        f"{base}/api/teardown",
        {"uuid": r_cold1["gmrsa"]["demand_uuid"], "event_type": "demand", "virtual_time": 10.0},
    )
    # Force expire first episode so pair stats have 2 arrivals with gap 45.0s > 30.0s
    if td_c1["scheduled_holdoffs"]:
        ho_c = td_c1["scheduled_holdoffs"][0]
        _post_json(
            f"{base}/api/teardown",
            {"uuid": ho_c["channel_uuid"], "event_type": "pipe", "hold_gen": ho_c["hold_gen"], "virtual_time": ho_c["teardown_time"]},
        )
    r_cold2 = _post_json(
        f"{base}/api/provision",
        {"src": "hamburg", "dst": "berlin", "bitrate": 400, "virtual_time": 45.0, "holding_time": 15.0},
    )
    assert r_cold2["status"] == "SUCCESS" and r_cold2["gmrsa"]["provision_mode"] == "new_big_pipe"
    td_cold = _post_json(
        f"{base}/api/teardown",
        {"uuid": r_cold2["gmrsa"]["demand_uuid"], "event_type": "demand", "virtual_time": 60.0},
    )
    assert td_cold["status"] == "SUCCESS" and td_cold["released"] is True
    assert td_cold["scheduled_holdoffs"] == [] and len(td_cold["released_pipes"]) == 1
    assert td_cold["idle_power_added_w"] == 0.0

    r_fb = _post_json(
        f"{base}/api/provision",
        {"src": "london", "dst": "milan", "bitrate": 400, "virtual_time": 0.0, "holding_time": 20.0},
    )
    assert r_fb["status"] == "SUCCESS" and r_fb["gmrsa"]["provision_mode"] == "fallback"
    td_fb = _post_json(
        f"{base}/api/teardown",
        {"uuid": r_fb["gmrsa"]["demand_uuid"], "event_type": "demand", "virtual_time": 20.0},
    )
    assert td_fb["status"] == "SUCCESS" and td_fb["released"] is True
    assert td_fb["scheduled_holdoffs"] == [] and len(td_fb["released_pipes"]) == 1
    assert td_fb["released_pipes"][0]["pluggable_count"] == 4
    assert td_fb["released_pipes"][0]["lightpath_power_w"] == 86.0
    assert td_fb["released_pipes"][0]["occupied_fsus"] == 48
    assert _all_edges_full_free(base)
    assert _get_active_media_channel_count() == 0
    logger.info(
        "[Sprint3.9 ColdAndFallbackImmediateTeardown] status=PASS | cold_holdoffs=0 | "
        "fb_released=%s | all_fsus_free=True | db_active=0",
        td_fb["released_pipes"][0],
    )

    _reset_live_topology(base)
    logger.info("Sprint 3 verification result: status=PASS | checks=9/9")


def run_sprint4(api_url: str) -> None:
    logger.info("=== Sprint 4 Verification: Continuous-Time Integrator O(t) vs D(t) & 'gmrsa' Reporting ===")
    base = api_url.rstrip("/")

    # 1. Exact analytical timeline integrator test
    trans_acc = sim_helpers._new_window_acc()
    steady_acc = sim_helpers._new_window_acc()
    # t=0..10: 100G in 400G pipe (45.4 W, 100 Gbps, 0 W idle, 0 Gbps transit, 12 FSUs)
    sim_helpers._advance_integrator(
        0.0, 10.0, 0.0, 2, 45.4, 100.0, 12, trans_acc, steady_acc,
        active_idle_power_w=0.0, active_transit_gbps=0.0,
    )
    # t=10..20: +200G 2-hop multi-hop groomed (L_d=2 -> 200 Gbps transit, 300 Gbps useful)
    sim_helpers._advance_integrator(
        10.0, 20.0, 0.0, 2, 45.4, 300.0, 12, trans_acc, steady_acc,
        active_idle_power_w=0.0, active_transit_gbps=200.0,
    )
    # t=20..30: idle hold-off (45.4 W lit, 45.4 W idle, 0 Gbps useful, 0 Gbps transit)
    sim_helpers._advance_integrator(
        20.0, 30.0, 0.0, 2, 45.4, 0.0, 12, trans_acc, steady_acc,
        active_idle_power_w=45.4, active_transit_gbps=0.0,
    )
    s = sim_helpers._summarize_window(steady_acc, 30.0, 47232)
    rp = s["resources_and_power"]
    sp = s["spectrum"]
    assert rp["total_energy_j"] == 1362.0
    assert s["idle_energy_j"] == 454.0
    assert s["idle_energy_pct"] == 33.33
    assert rp["total_data_gbit"] == 4000.0
    assert s["total_transit_gbit"] == 2000.0
    assert s["avg_transit_gbps"] == 66.67
    assert rp["energy_per_bit_w_per_gbps"] == 0.3405
    assert sp["avg_occupied_fsus"] == 12.0
    assert sp["occupied_fsus_per_gbps"] == 0.09

    # Also verify clipping across t0=15.0 (splits t=10..20 cleanly in half)
    t_clip = sim_helpers._new_window_acc()
    s_clip = sim_helpers._new_window_acc()
    sim_helpers._advance_integrator(
        10.0, 20.0, 15.0, 2, 45.4, 300.0, 12, t_clip, s_clip,
        active_idle_power_w=0.0, active_transit_gbps=200.0,
    )
    assert t_clip["transit_gbit"] == 1000.0 and s_clip["transit_gbit"] == 1000.0
    assert t_clip["data_gbit"] == 1500.0 and s_clip["data_gbit"] == 1500.0
    logger.info(
        "[Sprint4.1 AnalyticalTimelineIntegrator] status=PASS | energy_j=%.1f | idle_j=%.1f | "
        "idle_pct=%.2f | data_gbit=%.1f | transit_gbit=%.1f | avg_transit_gbps=%.2f | "
        "e_bit=%.4f | avg_fsus=%.1f | fsus_per_gbps=%.2f",
        rp["total_energy_j"],
        s["idle_energy_j"],
        s["idle_energy_pct"],
        rp["total_data_gbit"],
        s["total_transit_gbit"],
        s["avg_transit_gbps"],
        rp["energy_per_bit_w_per_gbps"],
        sp["avg_occupied_fsus"],
        sp["occupied_fsus_per_gbps"],
    )

    # 2. Gravity sampling & BBP / per-bitrate unit assertions
    nodes = list(parameters.nodes)
    weights = dict(parameters.node_weights)
    pairs, cum_w = sim_helpers._build_gravity_sampler(nodes, weights)
    total_w = cum_w[-1]
    theo: Dict[tuple[str, str], float] = {}
    prev_w = 0.0
    for (u, v), cw in zip(pairs, cum_w):
        k = (u, v) if u < v else (v, u)
        theo[k] = (cw - prev_w) / total_w
        prev_w = cw

    rng = random.Random(42)
    counts: collections.Counter[tuple[str, str]] = collections.Counter()
    n_samples = 100_000
    for _ in range(n_samples):
        u, v = sim_helpers._sample_src_dst(nodes, "gravity", rng, pairs, cum_w)
        assert u != v
        counts[(u, v) if u < v else (v, u)] += 1
    max_err = max(abs(counts[k] / n_samples - theo[k]) for k in theo)
    ratio = counts[("london", "paris")] / max(counts[("strasbourg", "zagreb")], 1)
    assert max_err < 0.003 and ratio > 100.0

    bp, bbp, per_br = sim_helpers._compute_blocking_metrics(
        steady_requests=10,
        failed=2,
        offered_bitrate_gbps=1600.0,
        blocked_bitrate_gbps=800.0,
        per_bitrate_counts={
            "100G": {"requests": 8, "blocked": 0},
            "200G": {"requests": 0, "blocked": 0},
            "400G": {"requests": 2, "blocked": 2},
        },
    )
    assert bp == 0.2 and bbp == 0.5
    assert per_br["100G"]["blocking_probability"] == 0.0
    assert per_br["400G"]["blocking_probability"] == 1.0
    logger.info(
        "[Sprint4.2 GravityAndBBPAssertions] status=PASS | gravity_max_err=%.5f | lp_sz_ratio=%.1fx | "
        "bp=%.2f | bbp=%.2f | bp_100G=%.2f | bp_400G=%.2f",
        max_err,
        ratio,
        bp,
        bbp,
        per_br["100G"]["blocking_probability"],
        per_br["400G"]["blocking_probability"],
    )

    # 3. Live 500-request Erlang smoke simulation (mixed 100G/200G/400G at load=1500)
    orig_trans = parameters.transient_phase_duration
    orig_min = getattr(parameters, "min_requests", 1000)
    orig_pct = dict(parameters.bit_rate_percentage)
    tmp_file = Path(tempfile.gettempdir()) / "_qot_gmrsa_sprint4_smoke.txt"
    try:
        parameters.transient_phase_duration = 10
        parameters.min_requests = 500
        parameters.bit_rate_percentage = {"100": 40, "200": 40, "400": 20}
        tmp_file.write_text("", encoding="utf-8")

        _reset_live_topology(base)
        sim_helpers.write_erlang_header(tmp_file, 1500)
        stats = sim_helpers.run_erlang_simulation(1500, output_path=tmp_file, max_requests=500)
        sim_helpers.write_erlang_result(tmp_file, stats)

        raw = tmp_file.read_text(encoding="utf-8")
        assert "blocked_requests_qot=" in raw
        assert "blocked_requests_path=" not in raw
        assert "blocked_due_to_path" not in raw

        rec = json.loads(raw[raw.index("{") : raw.rindex("}") + 1])
        required_top = {
            "bitrate", "traffic_profile", "random_seed", "load", "transient_requests",
            "steady_requests", "successful_requests", "blocked_requests", "blocked_due_to_qot",
            "blocked_due_to_spectrum", "blocking_probability", "bandwidth_blocking_probability",
            "per_bitrate_blocking", "relative_ci", "stop_reason", "execution_time_sec",
            "avg_execution_time_ms", "avg_algo_time_ms", "steady_window_s",
            "resources_and_power", "spectrum", "gmrsa",
        }
        missing_top = required_top - set(rec.keys())
        assert not missing_top, f"Missing top-level keys: {sorted(missing_top)}"

        gm = rec["gmrsa"]
        required_gm = {
            "single_hop_groomed", "multi_hop_groomed", "hybrid_stitched", "new_big_pipe",
            "fallback", "optical_pipe_setups", "setups_per_accepted_demand",
            "idle_pipe_hits", "idle_pipe_timeouts", "idle_energy_pct",
            "total_transit_gbit", "avg_transit_gbps",
        }
        missing_gm = required_gm - set(gm.keys())
        assert not missing_gm, f"Missing gmrsa keys: {sorted(missing_gm)}"

        mode_sum = (
            gm["single_hop_groomed"]
            + gm["multi_hop_groomed"]
            + gm["hybrid_stitched"]
            + gm["new_big_pipe"]
            + gm["fallback"]
        )
        assert mode_sum == rec["successful_requests"], (
            f"Mode sum mismatch: {mode_sum} != {rec['successful_requests']}"
        )
        assert 0.0 <= gm["idle_energy_pct"] <= 100.0
        assert rec["resources_and_power"]["avg_power_w"] > 0.0
        assert rec["spectrum"]["avg_occupied_fsus"] > 0.0
        assert rec["steady_requests"] == 500
        assert rec["avg_algo_time_ms"] > 0.0
    finally:
        parameters.transient_phase_duration = orig_trans
        parameters.min_requests = orig_min
        parameters.bit_rate_percentage = orig_pct
        if tmp_file.exists():
            tmp_file.unlink()
        _reset_live_topology(base)

    assert _all_edges_full_free(base)
    assert _get_active_media_channel_count() == 0
    logger.info(
        "[Sprint4.3 LiveErlangSmokeSimulation] status=PASS | load=1500 | steady=%d | ok=%d | "
        "bp=%.4f | bbp=%.4f | algo_ms=%.3f | avg_power_w=%.2f | avg_fsus=%.2f | "
        "idle_e=%.2f%% | transit_gbps=%.2f | modes(sh=%d,mh=%d,hs=%d,bp=%d,fb=%d) | "
        "setups=%d | hits=%d | timeouts=%d | all_fsus_free=True | db_active=0",
        rec["steady_requests"],
        rec["successful_requests"],
        rec["blocking_probability"],
        rec["bandwidth_blocking_probability"],
        rec["avg_algo_time_ms"],
        rec["resources_and_power"]["avg_power_w"],
        rec["spectrum"]["avg_occupied_fsus"],
        gm["idle_energy_pct"],
        gm["avg_transit_gbps"],
        gm["single_hop_groomed"],
        gm["multi_hop_groomed"],
        gm["hybrid_stitched"],
        gm["new_big_pipe"],
        gm["fallback"],
        gm["optical_pipe_setups"],
        gm["idle_pipe_hits"],
        gm["idle_pipe_timeouts"],
    )

    logger.info("Sprint 4 verification result: status=PASS | checks=3/3")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--sprint",
        type=str,
        choices=["all", "1", "2", "3", "4"],
        default="all",
    )
    parser.add_argument(
        "--api-url",
        type=str,
        default="http://localhost:5000",
    )
    args = parser.parse_args()

    try:
        if args.sprint in ("all", "1"):
            run_sprint1(args.api_url)
        if args.sprint in ("all", "2"):
            run_sprint2(args.api_url)
        if args.sprint in ("all", "3"):
            run_sprint3(args.api_url)
        if args.sprint in ("all", "4"):
            run_sprint4(args.api_url)
    except Exception as exc:
        logger.error("Verification failed: status=FAIL | error=%s", exc)
        sys.exit(1)

    sys.exit(0)


if __name__ == "__main__":
    main()
