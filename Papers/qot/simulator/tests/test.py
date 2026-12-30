# python tests/test.py --src=london --dst=milan --bitrate=400
# python tests/test.py --src=london --dst=paris --bitrate=100 --virtual-time=0
# python tests/test.py --gmrsa-suite
import argparse
import json
import logging
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from dotenv import load_dotenv

SIM_ROOT = Path(__file__).resolve().parent.parent
if str(SIM_ROOT) not in sys.path:
    sys.path.insert(0, str(SIM_ROOT))

load_dotenv(SIM_ROOT / ".env")
if os.getenv("POSTGRES_HOST") == "db" and not Path("/.dockerenv").exists():
    os.environ["POSTGRES_HOST"] = "localhost"

from app import db, enums  # noqa: E402

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] [%(name)s]: %(message)s",
)
logger = logging.getLogger("test.py")


def _http_json(
    method: str,
    url: str,
    payload: Optional[Dict[str, Any]] = None,
    timeout: int = 30,
) -> Dict[str, Any]:
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        url,
        data=body,
        headers=headers,
        method=method,
    )
    with urllib.request.urlopen(request, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _post_json(
    url: str,
    payload: Optional[Dict[str, Any]] = None,
    timeout: int = 30,
) -> Dict[str, Any]:
    return _http_json("POST", url, payload if payload is not None else {}, timeout=timeout)


def _get_json(url: str, timeout: int = 30) -> Dict[str, Any]:
    return _http_json("GET", url, None, timeout=timeout)


def _reset_topology(api_url: str) -> Dict[str, Any]:
    full_bitmap = (1 << enums.slots) - 1
    with db.get_db_cursor(commit=True) as cur:
        cur.execute("TRUNCATE TABLE media_channels RESTART IDENTITY CASCADE;")
        cur.execute("UPDATE links SET bitmap = %s;", (full_bitmap,))
    return _post_json(f"{api_url.rstrip('/')}/api/graph/update")


def _get_active_media_channel_count() -> int:
    with db.get_db_cursor(commit=False) as cur:
        cur.execute("SELECT COUNT(*) AS active_count FROM media_channels WHERE status = 'active';")
        row = cur.fetchone()
        return int(row["active_count"]) if row else 0


def _get_link_free_counts() -> Tuple[int, int, int]:
    """Return (total_fibers, fully_free_fibers, slots_per_fiber)."""
    full_bitmap = (1 << enums.slots) - 1
    with db.get_db_cursor(commit=False) as cur:
        cur.execute(
            "SELECT COUNT(*) AS total_fibers, "
            "SUM(CASE WHEN bitmap = %s THEN 1 ELSE 0 END) AS free_fibers "
            "FROM links;",
            (full_bitmap,),
        )
        row = cur.fetchone() or {}
    return int(row.get("total_fibers") or 0), int(row.get("free_fibers") or 0), int(enums.slots)


def _get_edge_fsus(api_url: str, u: str, v: str) -> Tuple[int, int]:
    topo = _get_json(f"{api_url.rstrip('/')}/api/topology")
    edge_id = "--".join(sorted((u, v)))
    for edge in topo.get("edges", []):
        if edge.get("id") == edge_id:
            return int(edge["available_fsus"]), int(edge["total_fsus"])
    raise AssertionError(f"Edge '{edge_id}' not found in /api/topology")


def _get_gmrsa_cache(api_url: str) -> Dict[str, Any]:
    cs = _post_json(f"{api_url.rstrip('/')}/api/cache/stats", {"erlang": 0})
    return cs["caches"]["_GMRSA_CACHE"]


def _provision(
    api_url: str,
    src: str,
    dst: str,
    bitrate: float,
    virtual_time: float = 0.0,
    holding_time: Optional[float] = None,
) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "src": src,
        "dst": dst,
        "bitrate": bitrate,
        "virtual_time": virtual_time,
    }
    if holding_time is not None:
        payload["holding_time"] = holding_time
    return _post_json(f"{api_url.rstrip('/')}/api/provision", payload)


def _teardown(
    api_url: str,
    target_uuid: str,
    event_type: str = "demand",
    virtual_time: float = 0.0,
    hold_gen: Optional[int] = None,
) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "uuid": target_uuid,
        "event_type": event_type,
        "virtual_time": virtual_time,
    }
    if hold_gen is not None:
        payload["hold_gen"] = hold_gen
    return _post_json(f"{api_url.rstrip('/')}/api/teardown", payload)


def _assert_delta(res: Dict[str, Any], plugs: int, power_w: float, fsus: int) -> None:
    pd = res["gmrsa"]["physical_delta"]
    assert int(pd["pluggable_count"]) == plugs, f"Expected plugs={plugs}, got {pd}"
    assert abs(float(pd["lightpath_power_w"]) - power_w) < 1e-6, f"Expected power_w={power_w}, got {pd}"
    assert int(pd["occupied_fsus"]) == fsus, f"Expected fsus={fsus}, got {pd}"


def run_simulation(
    src: str,
    dst: str,
    bitrate: float,
    virtual_time: float = 0.0,
    api_url: str = "http://localhost:5000",
) -> Dict[str, Any]:
    url = f"{api_url.rstrip('/')}/api/provision"
    payload = {
        "src": src,
        "dst": dst,
        "bitrate": bitrate,
        "virtual_time": virtual_time,
    }

    try:
        return _post_json(url, payload)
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


def run_gmrsa_suite(api_url: str) -> None:
    """Verify all 7 GMRSA pillars end-to-end over live HTTP APIs and reset DB afterward."""
    base = api_url.rstrip("/")
    passed_pillars: List[str] = []
    logger.info("=== GMRSA 7-Pillar Suite Start: api_url=%s ===", base)

    try:
        # ------------------------------------------------------------------
        # Pillar 1: Step 4 — Big-Virtual-Pipe Promotion
        # ------------------------------------------------------------------
        rst = _reset_topology(base)
        assert rst.get("status") == "SUCCESS"
        r1 = _provision(base, "london", "paris", 100, virtual_time=0.0)
        assert r1["status"] == "SUCCESS"
        assert r1["gmrsa"]["provision_mode"] == "new_big_pipe"
        assert r1["qot"]["selected_mode"]["format"] == "400G-E-65"
        assert float(r1["demand"]["delivered_bitrate_gbps"]) == 100.0
        _assert_delta(r1, plugs=2, power_w=45.4, fsus=6)
        pipe1 = r1["gmrsa"]["new_pipes"][0]
        pipe1_uuid = pipe1["channel_uuid"]
        assert float(pipe1["total_capacity_gbps"]) == 400.0
        assert float(pipe1["remaining_capacity_gbps"]) == 300.0
        passed_pillars.append("1_big_pipe_promotion")
        logger.info(
            "[Pillar1 BigPipePromotion] status=PASS | gmrsa_mode=%s | mode=%s | pipe=%s | rem_gbps=%.1f | "
            "delivered_gbps=%.1f | physical_delta=(plugs=2,power_w=45.40,fsus=6)",
            r1["gmrsa"]["provision_mode"],
            r1["qot"]["selected_mode"]["format"],
            pipe1_uuid,
            pipe1["remaining_capacity_gbps"],
            r1["demand"]["delivered_bitrate_gbps"],
        )

        # ------------------------------------------------------------------
        # Pillar 2: Step 1 — Bidirectional Single-Hop Grooming
        # ------------------------------------------------------------------
        r2 = _provision(base, "paris", "london", 200, virtual_time=5.0)
        assert r2["status"] == "SUCCESS"
        assert r2["gmrsa"]["provision_mode"] == "single_hop_groomed"
        _assert_delta(r2, plugs=0, power_w=0.0, fsus=0)
        assert r2["gmrsa"]["reused_pipes"][0]["channel_uuid"] == pipe1_uuid
        assert float(r2["gmrsa"]["reused_pipes"][0]["remaining_capacity_gbps"]) == 100.0
        assert int(r2["gmrsa"]["logical_hops"]) == 1
        assert float(r2["gmrsa"]["transit_gbps"]) == 0.0
        passed_pillars.append("2_bidirectional_single_hop")
        logger.info(
            "[Pillar2 BidirectionalSingleHop] status=PASS | gmrsa_mode=%s | pipe=%s | rem_gbps=%.1f | "
            "logical_hops=%d | transit_gbps=%.1f | physical_delta=(plugs=0,power_w=0.00,fsus=0)",
            r2["gmrsa"]["provision_mode"],
            pipe1_uuid,
            r2["gmrsa"]["reused_pipes"][0]["remaining_capacity_gbps"],
            r2["gmrsa"]["logical_hops"],
            r2["gmrsa"]["transit_gbps"],
        )

        # ------------------------------------------------------------------
        # Pillar 3: Strict Capacity + Best-Fit Selection
        # ------------------------------------------------------------------
        r3 = _provision(base, "london", "paris", 400, virtual_time=10.0)
        assert r3["status"] == "SUCCESS"
        assert r3["gmrsa"]["provision_mode"] == "new_big_pipe"
        assert r3["qot"]["selected_mode"]["format"] == "400G-E-65"
        _assert_delta(r3, plugs=2, power_w=45.4, fsus=6)
        pipe2 = r3["gmrsa"]["new_pipes"][0]
        pipe2_uuid = pipe2["channel_uuid"]
        d3_uuid = r3["gmrsa"]["demand_uuid"]
        assert pipe2_uuid != pipe1_uuid
        assert float(pipe2["remaining_capacity_gbps"]) == 0.0

        td3 = _teardown(base, d3_uuid, event_type="demand", virtual_time=15.0)
        assert td3["status"] == "SUCCESS" and td3["released"] is True
        assert td3["released_pipes"] == []
        assert len(td3["scheduled_holdoffs"]) == 1
        assert td3["scheduled_holdoffs"][0]["channel_uuid"] == pipe2_uuid
        cache_p3 = _get_gmrsa_cache(base)
        assert cache_p3["active_pipes"] == 1 and cache_p3["idle_pipes"] == 1

        r4 = _provision(base, "paris", "london", 100, virtual_time=16.0)
        assert r4["status"] == "SUCCESS"
        assert r4["gmrsa"]["provision_mode"] == "single_hop_groomed"
        assert r4["gmrsa"]["reused_pipes"][0]["channel_uuid"] == pipe1_uuid
        assert int(r4["gmrsa"]["idle_hits"]) == 0
        assert float(r4["gmrsa"]["reused_pipes"][0]["remaining_capacity_gbps"]) == 0.0
        _assert_delta(r4, plugs=0, power_w=0.0, fsus=0)
        passed_pillars.append("3_strict_capacity_best_fit")
        logger.info(
            "[Pillar3 StrictCapacityBestFit] status=PASS | pipe1=%s | pipe2=%s | "
            "rejected_400G_on_pipe1=True | picked_pipe=%s | idle_hits=%d | pipe1_rem_gbps=%.1f",
            pipe1_uuid,
            pipe2_uuid,
            r4["gmrsa"]["reused_pipes"][0]["channel_uuid"],
            r4["gmrsa"]["idle_hits"],
            r4["gmrsa"]["reused_pipes"][0]["remaining_capacity_gbps"],
        )

        # ------------------------------------------------------------------
        # Pillar 4: Step 2 — Full Multi-Hop Grooming & Atomic Teardown
        # ------------------------------------------------------------------
        _reset_topology(base)
        p_ab = _provision(base, "amsterdam", "brussels", 100, virtual_time=0.0)
        p_bc = _provision(base, "brussels", "paris", 100, virtual_time=1.0)
        assert p_ab["gmrsa"]["provision_mode"] == "new_big_pipe"
        assert p_bc["gmrsa"]["provision_mode"] == "new_big_pipe"
        ab_uuid = p_ab["gmrsa"]["new_pipes"][0]["channel_uuid"]
        bc_uuid = p_bc["gmrsa"]["new_pipes"][0]["channel_uuid"]

        r_mh = _provision(base, "amsterdam", "paris", 200, virtual_time=5.0)
        assert r_mh["status"] == "SUCCESS"
        assert r_mh["gmrsa"]["provision_mode"] == "multi_hop_groomed"
        _assert_delta(r_mh, plugs=0, power_w=0.0, fsus=0)
        assert int(r_mh["gmrsa"]["logical_hops"]) == 2
        assert abs(float(r_mh["gmrsa"]["transit_gbps"]) - 200.0) < 1e-6
        mh_rems = {p["channel_uuid"]: float(p["remaining_capacity_gbps"]) for p in r_mh["gmrsa"]["reused_pipes"]}
        assert mh_rems == {ab_uuid: 100.0, bc_uuid: 100.0}
        d_mh_uuid = r_mh["gmrsa"]["demand_uuid"]

        td_mh = _teardown(base, d_mh_uuid, event_type="demand", virtual_time=10.0)
        assert td_mh["status"] == "SUCCESS" and td_mh["released"] is True
        assert td_mh["released_pipes"] == [] and td_mh["scheduled_holdoffs"] == []

        r_mh_rev = _provision(base, "paris", "amsterdam", 200, virtual_time=12.0)
        assert r_mh_rev["status"] == "SUCCESS"
        assert r_mh_rev["gmrsa"]["provision_mode"] == "multi_hop_groomed"
        _assert_delta(r_mh_rev, plugs=0, power_w=0.0, fsus=0)
        assert int(r_mh_rev["gmrsa"]["logical_hops"]) == 2
        assert abs(float(r_mh_rev["gmrsa"]["transit_gbps"]) - 200.0) < 1e-6
        mh_rev_rems = {p["channel_uuid"]: float(p["remaining_capacity_gbps"]) for p in r_mh_rev["gmrsa"]["reused_pipes"]}
        assert mh_rev_rems == {ab_uuid: 100.0, bc_uuid: 100.0}
        passed_pillars.append("4_multi_hop_atomic_teardown")
        logger.info(
            "[Pillar4 MultiHopAtomicTeardown] status=PASS | gmrsa_mode=%s | logical_hops=%d | "
            "transit_gbps=%.1f | restored_and_reused_reverse=True | pipe_rems=%s",
            r_mh["gmrsa"]["provision_mode"],
            r_mh["gmrsa"]["logical_hops"],
            r_mh["gmrsa"]["transit_gbps"],
            mh_rev_rems,
        )

        # ------------------------------------------------------------------
        # Pillar 5: Step 3 — Hybrid Partial Stitching
        # ------------------------------------------------------------------
        _reset_topology(base)
        p_lp = _provision(base, "london", "paris", 100, virtual_time=0.0)
        assert p_lp["gmrsa"]["provision_mode"] == "new_big_pipe"
        lp_uuid = p_lp["gmrsa"]["new_pipes"][0]["channel_uuid"]

        r_hs = _provision(base, "london", "milan", 200, virtual_time=5.0)
        assert r_hs["status"] == "SUCCESS"
        assert r_hs["gmrsa"]["provision_mode"] == "hybrid_stitched"
        assert float(r_hs["demand"]["delivered_bitrate_gbps"]) == 200.0
        assert [p["channel_uuid"] for p in r_hs["gmrsa"]["reused_pipes"]] == [lp_uuid]
        assert len(r_hs["gmrsa"]["new_pipes"]) == 1
        bridge = r_hs["gmrsa"]["new_pipes"][0]
        assert bridge["pair"] == ["milan", "paris"]
        assert bridge["mode_format"] == "400G-E-65"
        assert int(bridge["occupied_fsus"]) == 18
        assert int(r_hs["paths"][0]["hops_count"]) == 3
        _assert_delta(r_hs, plugs=2, power_w=45.4, fsus=18)
        passed_pillars.append("5_hybrid_partial_stitching")
        logger.info(
            "[Pillar5 HybridPartialStitching] status=PASS | gmrsa_mode=%s | reused=%s | bridge_pair=%s | "
            "bridge_mode=%s | bridge_hops=%d | delivered_gbps=%.1f | physical_delta=(plugs=2,power_w=45.40,fsus=18)",
            r_hs["gmrsa"]["provision_mode"],
            lp_uuid,
            bridge["pair"],
            bridge["mode_format"],
            r_hs["paths"][0]["hops_count"],
            r_hs["demand"]["delivered_bitrate_gbps"],
        )

        # ------------------------------------------------------------------
        # Pillar 6: Step 5 — Fallback (Non-Pipe)
        # ------------------------------------------------------------------
        _reset_topology(base)
        r_fb = _provision(base, "london", "milan", 400, virtual_time=0.0)
        assert r_fb["status"] == "SUCCESS"
        assert r_fb["gmrsa"]["provision_mode"] == "fallback"
        assert r_fb["qot"]["selected_mode"]["format"] == "200G-E-60"
        assert len(r_fb["paths"]) == 2
        _assert_delta(r_fb, plugs=4, power_w=86.0, fsus=48)
        cache_fb = _get_gmrsa_cache(base)
        assert cache_fb["total_pipes"] == 0, f"Fallback registered a pipe: {cache_fb}"

        td_fb = _teardown(base, r_fb["channel_uuid"], event_type="demand", virtual_time=10.0)
        assert td_fb["status"] == "SUCCESS" and td_fb["released"] is True
        assert td_fb["scheduled_holdoffs"] == []
        tot_f, free_f, slots_f = _get_link_free_counts()
        db_active_fb = _get_active_media_channel_count()
        assert tot_f == free_f == 123 and slots_f == 384 and db_active_fb == 0
        passed_pillars.append("6_fallback_non_pipe")
        logger.info(
            "[Pillar6 FallbackNonPipe] status=PASS | gmrsa_mode=%s | mode=%s | paths=%d | "
            "physical_delta=(plugs=4,power_w=86.00,fsus=48) | total_pipes=%d | free_fibers=%d/%d | "
            "slots_per_fiber=%d | db_active=%d",
            r_fb["gmrsa"]["provision_mode"],
            r_fb["qot"]["selected_mode"]["format"],
            len(r_fb["paths"]),
            cache_fb["total_pipes"],
            free_f,
            tot_f,
            slots_f,
            db_active_fb,
        )

        # ------------------------------------------------------------------
        # Pillar 7: Adaptive Idle Hold-Off Lifecycle (Warm + Stale + Cold)
        # ------------------------------------------------------------------
        _reset_topology(base)
        w1 = _provision(base, "london", "paris", 100, virtual_time=0.0, holding_time=30.0)
        assert w1["gmrsa"]["provision_mode"] == "new_big_pipe"
        w_pipe_uuid = w1["gmrsa"]["new_pipes"][0]["channel_uuid"]
        w_d1 = w1["gmrsa"]["demand_uuid"]

        w2 = _provision(base, "paris", "london", 200, virtual_time=12.0, holding_time=45.0)
        assert w2["gmrsa"]["provision_mode"] == "single_hop_groomed"
        w_d2 = w2["gmrsa"]["demand_uuid"]

        td_w1 = _teardown(base, w_d1, event_type="demand", virtual_time=30.0)
        assert td_w1["released"] is True and td_w1["released_pipes"] == [] and td_w1["scheduled_holdoffs"] == []

        td_w2 = _teardown(base, w_d2, event_type="demand", virtual_time=57.0)
        assert td_w2["released"] is True and td_w2["released_pipes"] == []
        assert len(td_w2["scheduled_holdoffs"]) == 1
        ho1 = td_w2["scheduled_holdoffs"][0]
        assert ho1["channel_uuid"] == w_pipe_uuid and ho1["hold_gen"] == 1
        assert abs(float(ho1["teardown_time"]) - 69.0) < 1e-6

        w3 = _provision(base, "london", "paris", 400, virtual_time=60.0, holding_time=30.0)
        assert w3["gmrsa"]["provision_mode"] == "single_hop_groomed"
        assert int(w3["gmrsa"]["idle_hits"]) == 1
        assert int(w3["gmrsa"]["reused_pipes"][0]["hold_gen"]) == 2
        w_d3 = w3["gmrsa"]["demand_uuid"]

        stale_td = _teardown(base, w_pipe_uuid, event_type="pipe", hold_gen=1, virtual_time=69.0)
        assert stale_td["status"] == "SUCCESS"
        assert stale_td["released"] is False and stale_td["skipped_reused"] is True
        lp_avail, lp_tot = _get_edge_fsus(base, "london", "paris")
        assert lp_avail < lp_tot, f"Stale teardown cleared active bitmaps: {lp_avail}/{lp_tot}"

        td_w3 = _teardown(base, w_d3, event_type="demand", virtual_time=90.0)
        assert td_w3["released"] is True and td_w3["released_pipes"] == []
        assert len(td_w3["scheduled_holdoffs"]) == 1
        ho2 = td_w3["scheduled_holdoffs"][0]
        assert ho2["channel_uuid"] == w_pipe_uuid and ho2["hold_gen"] == 2
        assert abs(float(ho2["teardown_time"]) - 120.0) < 1e-6

        final_td = _teardown(base, w_pipe_uuid, event_type="pipe", hold_gen=2, virtual_time=120.0)
        assert final_td["status"] == "SUCCESS" and final_td["released"] is True
        assert final_td["skipped_reused"] is False
        assert len(final_td["released_pipes"]) == 1
        tot_w, free_w, slots_w = _get_link_free_counts()
        assert tot_w == free_w == 123 and slots_w == 384 and _get_active_media_channel_count() == 0

        # Cold pair: berlin<->hamburg with 45.0s inter-arrival gap (> 30.0s threshold)
        c1 = _provision(base, "berlin", "hamburg", 100, virtual_time=0.0)
        assert c1["gmrsa"]["provision_mode"] == "new_big_pipe"
        c_d1 = c1["gmrsa"]["demand_uuid"]
        c2 = _provision(base, "hamburg", "berlin", 100, virtual_time=45.0)
        assert c2["gmrsa"]["provision_mode"] == "single_hop_groomed"
        c_d2 = c2["gmrsa"]["demand_uuid"]

        td_c1 = _teardown(base, c_d1, event_type="demand", virtual_time=60.0)
        assert td_c1["released"] is True and td_c1["released_pipes"] == [] and td_c1["scheduled_holdoffs"] == []
        td_c2 = _teardown(base, c_d2, event_type="demand", virtual_time=75.0)
        assert td_c2["released"] is True and td_c2["scheduled_holdoffs"] == []
        assert len(td_c2["released_pipes"]) == 1
        tot_c, free_c, slots_c = _get_link_free_counts()
        db_active_c = _get_active_media_channel_count()
        assert tot_c == free_c == 123 and slots_c == 384 and db_active_c == 0
        passed_pillars.append("7_adaptive_idle_hold_off")
        logger.info(
            "[Pillar7 AdaptiveIdleHoldOff] status=PASS | warm_ho1=(gen=%d,t=%.1f) | "
            "reuse_idle_hits=%d | reuse_gen=%d | stale_skipped=%s | warm_ho2=(gen=%d,t=%.1f) | "
            "cold_pair_gap=45.0s | cold_holdoffs=0 | free_fibers=%d/%d | slots_per_fiber=%d | db_active=%d",
            ho1["hold_gen"],
            ho1["teardown_time"],
            w3["gmrsa"]["idle_hits"],
            w3["gmrsa"]["reused_pipes"][0]["hold_gen"],
            stale_td["skipped_reused"],
            ho2["hold_gen"],
            ho2["teardown_time"],
            free_c,
            tot_c,
            slots_c,
            db_active_c,
        )

        logger.info(
            "GMRSA 7-pillar suite result: status=PASS | pillars=%d/7 | passed=%s",
            len(passed_pillars),
            passed_pillars,
        )
    finally:
        rst_final = _reset_topology(base)
        tot_fin, free_fin, slots_fin = _get_link_free_counts()
        db_fin = _get_active_media_channel_count()
        logger.info(
            "GMRSA suite cleanup: reset_status=%s | edges=%s | free_fibers=%d/%d | slots_per_fiber=%d | db_active=%d",
            rst_final.get("status"),
            rst_final.get("edges"),
            free_fin,
            tot_fin,
            slots_fin,
            db_fin,
        )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--src", type=str)
    parser.add_argument("--dst", type=str)
    parser.add_argument("--bitrate", type=float)
    parser.add_argument("--virtual-time", type=float, default=0.0)
    parser.add_argument("--gmrsa-suite", action="store_true")
    parser.add_argument("--api-url", type=str, default="http://localhost:5000")

    args = parser.parse_args()

    if args.gmrsa_suite:
        run_gmrsa_suite(args.api_url)
        sys.exit(0)

    if not args.src or not args.dst or args.bitrate is None:
        parser.error("--src, --dst, and --bitrate are required unless --gmrsa-suite is set.")

    logger.info(
        "Request: src=%s | dst=%s | bitrate=%sG | virtual_time=%s",
        args.src,
        args.dst,
        args.bitrate,
        args.virtual_time,
    )
    result = run_simulation(
        args.src,
        args.dst,
        args.bitrate,
        virtual_time=args.virtual_time,
        api_url=args.api_url,
    )

    status = result.get("status", "FAILED")
    qot = result.get("qot") or {}
    sa = result.get("spectrum_assignment") or {}
    resources = result.get("resources") or {}
    gmrsa_info = result.get("gmrsa") or {}
    gmrsa_mode = gmrsa_info.get("provision_mode")
    pd = gmrsa_info.get("physical_delta") or {}
    pd_plugs = int(pd.get("pluggable_count", 0))
    pd_power_w = float(pd.get("lightpath_power_w", 0.0))
    pd_fsus = int(pd.get("occupied_fsus", 0))
    mode_fmt = (qot.get("selected_mode") or {}).get("format", "N/A")
    mode_br = (qot.get("selected_mode") or {}).get("achieved_bit_rate_gbps", 0)
    paths_count = len(result.get("paths") or [])
    total_slots = sa.get("total_slots", 0)
    occupied_fsus = sa.get("occupied_fsus", resources.get("occupied_fsus", 0))
    plugs = sa.get("pluggable_count", resources.get("pluggable_count", 0))
    power_w = float(sa.get("lightpath_power_w", resources.get("lightpath_power_w", 0.0)))
    ch_uuid = result.get("channel_uuid")

    if status == "SUCCESS":
        logger.info(
            "Result: status=%s | gmrsa_mode=%s | mode=%s (%sG) | paths=%d | total_slots=%d | "
            "occupied_fsus=%d | plugs=%d | power_w=%.2f | physical_delta=(plugs=%d,power_w=%.2f,fsus=%d) | uuid=%s",
            status,
            gmrsa_mode,
            mode_fmt,
            mode_br,
            paths_count,
            total_slots,
            occupied_fsus,
            plugs,
            power_w,
            pd_plugs,
            pd_power_w,
            pd_fsus,
            ch_uuid,
        )
    else:
        err_reason = result.get("error") or qot.get("error") or sa.get("error") or "Blocked"
        logger.info(
            "Result: status=%s | gmrsa_mode=%s | reason=%s | uuid=%s",
            status,
            gmrsa_mode,
            err_reason,
            ch_uuid,
        )

    sys.exit(0 if status == "SUCCESS" else 1)


if __name__ == "__main__":
    main()
