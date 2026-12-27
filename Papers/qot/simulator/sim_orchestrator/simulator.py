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
    args = parser.parse_args()

    logger.info(
        "Simulation Parameters: trx=%s, erlangs=%s, nodes=%d, bit_rates=%s, bit_rate_percentage=%s, transient=%ss, holding_time=%ss, ci_threshold=%s, z=%s",
        parameters.terminal_device,
        parameters.erlangs,
        len(parameters.nodes),
        parameters.bit_rates,
        parameters.bit_rate_percentage,
        parameters.transient_phase_duration,
        parameters.initial_holding_time,
        parameters.ci_threshold,
        parameters.z,
    )

    output_path = init_result_file(args.output)

    try:
        reset_topology()
        for idx, erlang in enumerate(parameters.erlangs):
            write_erlang_header(output_path, erlang)
            stats = run_erlang_simulation(
                erlang,
                output_path=output_path,
            )
            write_erlang_result(output_path, stats)
            log_cache_stats(erlang)
            rp = stats["resources_and_power"]
            sp = stats["spectrum"]
            logger.info(
                "Erlang %s: provisioned=%d, failed=%d, blocking_prob=%.4f, ci=%s, time=%.2fs, avg=%.3fms, avg_plugs=%.2f, avg_power_w=%.2f, e_bit=%.6f, fsu_occ=%.4f%%",
                erlang,
                stats["provisioned"],
                stats["failed"],
                stats["blocking_probability"],
                stats["relative_ci"],
                stats["execution_time_sec"],
                stats["avg_execution_time_ms"],
                rp["avg_pluggables"],
                rp["avg_power_w"],
                rp["energy_per_bit_w_per_gbps"],
                sp["avg_fsu_occupancy_pct"],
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
