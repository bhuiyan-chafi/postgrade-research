# run: nohup python sim_orchestrator/simulator.py --network-load=50 --test-case=economic > /dev/null 2>&1 &

import argparse
import logging
import parameters
from helpers import (
    init_result_file,
    reset_topology,
    run_erlang_simulation,
    set_network_load,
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
    parser.add_argument("--network-load", type=float, required=True)
    parser.add_argument(
        "--test-case",
        type=str,
        required=True,
        choices=list(parameters.test_cases.keys()),
    )
    args = parser.parse_args()

    if not (0.0 <= args.network_load <= 100.0):
        parser.error("--network-load must be between 0 and 100.")

    parameters.initial_load = (
        int(args.network_load)
        if args.network_load.is_integer()
        else args.network_load
    )
    test_case = parameters.test_cases[args.test_case]

    logger.info(
        "Simulation Parameters: test_case=%s, initial_load=%s%%, erlangs=%s, nodes=%d, bit_rates=%s, bit_rate_percentage=%s, number_of_requests=%d, holding_time=%s",
        test_case,
        parameters.initial_load,
        parameters.erlangs,
        len(parameters.nodes),
        parameters.bit_rates,
        parameters.bit_rate_percentage,
        parameters.number_of_requests,
        parameters.holding_time,
    )

    output_path = init_result_file(test_case, parameters.initial_load)

    try:
        set_network_load()
        for idx, erlang in enumerate(parameters.erlangs):
            write_erlang_header(output_path, erlang)
            stats = run_erlang_simulation(
                erlang,
                test_case=test_case,
                output_path=output_path,
            )
            write_erlang_result(output_path, stats)
            logger.info(
                "Erlang %s: provisioned=%d, failed=%d",
                erlang,
                stats["provisioned"],
                stats["failed"],
            )
            if idx < len(parameters.erlangs) - 1:
                reset_topology(apply_initial_load=True)
    except Exception as err:
        with open(output_path, "a", encoding="utf-8") as f:
            f.write(f"[ERROR] {err}\n")
        raise
    finally:
        reset_topology(apply_initial_load=False)


if __name__ == "__main__":
    main()
