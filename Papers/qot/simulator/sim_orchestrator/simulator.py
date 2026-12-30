# run: nohup python sim_orchestrator/simulator.py --output=base_case.txt > /dev/null 2>&1 &

import argparse
import logging
import parameters
from helpers import (
    init_result_file,
    log_cache_stats,
    reset_topology,
    run_erlang_simulation,
    write_erlang_header,
    write_erlang_result,
)

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] [%(levelname)s] [%(name)s]: %(message)s",
)
logger = logging.getLogger("simulator.py")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=str, default="base_case.txt")
    parser.add_argument(
        "--max-requests",
        type=int,
        default=getattr(parameters, "max_requests", None),
    )
    args = parser.parse_args()
    max_requests = args.max_requests

    logger.info(
        "Simulation Parameters: trx=%s, erlangs=%s, nodes=%d, bit_rates=%s, bit_rate_percentage=%s, traffic_profile=%s, random_seed=%s, pipe_caps=%s, multi_hop=%s, hybrid_stitch=%s, hold_off=%s(%ss, cold=%ss), transient=%ss, holding_time=%ss, ci_threshold=%s, z=%s, max_requests=%s",
        parameters.terminal_device,
        parameters.erlangs,
        len(parameters.nodes),
        parameters.bit_rates,
        parameters.bit_rate_percentage,
        getattr(parameters, "traffic_profile", "uniform"),
        getattr(parameters, "random_seed", 42),
        getattr(parameters, "grooming_pipe_capacities", [400]),
        getattr(parameters, "enable_multi_hop", True),
        getattr(parameters, "enable_hybrid_stitching", True),
        getattr(parameters, "hold_off_mode", "adaptive"),
        getattr(parameters, "idle_hold_off", 10),
        getattr(parameters, "cold_pair_threshold", 30.0),
        parameters.transient_phase_duration,
        parameters.initial_holding_time,
        parameters.ci_threshold,
        parameters.z,
        max_requests,
    )

    output_path = init_result_file(args.output)

    try:
        reset_topology()
        for idx, erlang in enumerate(parameters.erlangs):
            write_erlang_header(output_path, erlang)
            stats = run_erlang_simulation(
                erlang,
                output_path=output_path,
                max_requests=max_requests,
            )
            write_erlang_result(output_path, stats)
            log_cache_stats(erlang)
            rp = stats["resources_and_power"]
            sp = stats["spectrum"]
            gm = stats.get("gmrsa") or {}
            logger.info(
                "Erlang %s: stop=%s, provisioned=%d, failed=%d, blocking_prob=%.4f, bbp=%.4f, ci=%s, time=%.2fs, avg=%.3fms, algo_avg=%.3fms, avg_plugs=%.2f, avg_power_w=%.2f, e_bit=%.6f, fsu_occ=%.4f%%, idle_e=%.2f%%",
                erlang,
                stats["stop_reason"],
                stats["provisioned"],
                stats["failed"],
                stats["blocking_probability"],
                stats["bandwidth_blocking_probability"],
                stats["relative_ci"],
                stats["execution_time_sec"],
                stats["avg_execution_time_ms"],
                stats["avg_algo_time_ms"],
                rp["avg_pluggables"],
                rp["avg_power_w"],
                rp["energy_per_bit_w_per_gbps"],
                sp["avg_fsu_occupancy_pct"],
                float(gm.get("idle_energy_pct", 0.0)),
            )
            if idx < len(parameters.erlangs) - 1:
                reset_topology()
    except Exception as err:
        with open(output_path, "a", encoding="utf-8") as f:
            f.write(f"[ERROR] {err}\n")
        raise
    finally:
        reset_topology()


if __name__ == "__main__":
    main()
