"""
simulator.py
Main processing unit for translating TFS topologies and running
physics-based GNPy optical path simulations (QoT / GSNR estimation).
"""

import argparse
import json
import logging
import os
import sys
from copy import deepcopy
from pathlib import Path
from typing import Optional, Any, Dict, List

from gnpy_tools import topology_parser, build_service_request
# Ensure local directory is on python path
sys.path.insert(0, str(Path(__file__).parent.resolve()))


try:
    from gnpy.core.utils import dbm2watt
    from gnpy.tools.json_io import DEFAULT_EQPT_CONFIG, load_equipments_and_configs, network_from_json
    from gnpy.tools.worker_utils import (
        add_missing_elements_in_network,
        design_network,
        designed_network,
        transmission_simulation,
    )
    from gnpy.topology.request import (
        PathRequest,
        compute_constrained_path,
        propagate_and_optimize_mode,
    )
except ImportError as err:
    logging.basicConfig(level=logging.INFO,
                        format="[%(levelname)s] [%(name)s]: %(message)s")
    logging.getLogger("GNPyMain").error(
        "Failed to import GNPy modules: %s", err)
    logging.getLogger("GNPyMain").error(
        "Please run within the Python virtual environment where GNPy is installed (e.g. pyenv activate gnpy)."
    )
    raise


# Configure main logger
logging.basicConfig(level=logging.INFO,
                    format="[%(levelname)s] [%(name)s]: %(message)s")
logger = logging.getLogger("GNPyMain")


def read_topology(filepath: str = "2-hop-100KM.json") -> dict:
    """Read TFS topology JSON from disk and load it into memory.

    Args:
        filepath (str): Path to the TFS topology JSON file. Defaults to '2-hop-100KM.json'.

    Returns:
        dict: In-memory dictionary of the loaded TFS topology.
    """
    base_dir = Path(__file__).parent.resolve()
    p = Path(filepath)
    if p.is_file():
        target_path = p.resolve()
    elif (base_dir / filepath).is_file():
        target_path = (base_dir / filepath).resolve()
    else:
        target_path = (
            base_dir / filepath).resolve() if not os.path.isabs(filepath) else p

    logger.info("Loading TFS topology from: %s", target_path)
    if not target_path.exists():
        raise FileNotFoundError(f"Topology file not found at: {target_path}")

    with open(target_path, "r", encoding="utf-8") as f:
        tfs_topology = json.load(f)

    logger.info(
        "Successfully loaded '%s' into memory. Links count: %d",
        target_path.name,
        len(tfs_topology.get("optical_links", []))
    )
    return tfs_topology


def process_optimal_path(
    gnpy_topology: dict,
    source: str = "T1",
    destination: str = "T2",
    bit_rate: float = 800e9,               # Default: 800 Gbps
    band: str = "C",
    slot_granularity: float = 12.5e9,      # 12.5 GHz flex-grid base slice
    power_dbm: float = 0.0,
    itu_n: Optional[int] = None,           # None = unassigned (dynamic RSA)
    # None = dynamically auto-computed from chosen mode
    itu_m: Optional[int] = None,
    baud_rate: Optional[float] = None,     # None = auto-select optimal mode
    trx_mode: Optional[str] = None,        # None = auto-select optimal mode
    service_req: Any = None
) -> dict:
    """Process optimal optical path calculation and QoT evaluation using GNPy.

    Performs dynamic mode optimization or forced forward simulation for an
    optical demand across the provided topology graph. Evaluates GSNR, OSNR,
    and flex-grid spectrum allocation.

    Args:
        gnpy_topology (dict): Translated GNPy topology dictionary containing
            elements and connections.
        source (str): Source transponder node UID (default 'T1').
        destination (str): Destination transponder node UID (default 'T2').
        bit_rate (float): Target service bitrate in bps (default 800e9 = 800 Gbps).
        band (str): Optical transmission band, e.g. 'C', 'L', or 'S' (default 'C').
        slot_granularity (float): Base flex-grid slot slice width in Hz (default 12.5e9).
        power_dbm (float): Optical channel launch power in dBm (default 0.0 dBm).
        itu_n (int, optional): Fixed ITU grid channel center slot index N.
            Defaults to None for dynamic assignment.
        itu_m (int, optional): Fixed ITU flex-grid width in slot slices M.
            Defaults to None to compute automatically from the chosen mode.
        baud_rate (float, optional): Fixed symbol rate in Baud. Forces forward simulation.
        trx_mode (str, optional): Fixed transponder format / mode name.
            Forces forward simulation.
        service_req (Any, optional): Pre-constructed GNPy PathRequest object.
            Defaults to None.

    Returns:
        dict: Simulation results including optimal path, chosen mode, SNR margin,
            final GSNR, and flex-grid slot assignment details.
    """
    logger.info("Initializing GNPy optical simulation engine...")

    # 1. Load equipment library
    local_test_eqpt = Path(__file__).parent / "eqpt_config.json"
    if local_test_eqpt.exists():
        equipment_file = local_test_eqpt
    elif DEFAULT_EQPT_CONFIG.exists():
        equipment_file = DEFAULT_EQPT_CONFIG
    else:
        local_eqpt = Path(__file__).parent.parent / "oopt-gnpy" / \
            "gnpy" / "example-data" / "eqpt_config.json"
        equipment_file = local_eqpt if local_eqpt.exists() else DEFAULT_EQPT_CONFIG

    logger.info("Using equipment configuration: %s", equipment_file)
    equipment = load_equipments_and_configs(equipment_file, [], [])

    # 2. Build or use service request
    if service_req is None:
        service_req = build_service_request(
            source=source,
            destination=destination,
            bit_rate=bit_rate,
            band=band,
            slot_granularity=slot_granularity,
            baud_rate=baud_rate,
            power_dbm=power_dbm,
            itu_n=itu_n,
            itu_m=itu_m,
            trx_mode=trx_mode
        )

    # 3. Execution Branch: Dynamic Mode Optimization vs Forced Forward Simulation
    is_dynamic = (
        service_req.baud_rate is None and service_req.tsp_mode is None)

    if is_dynamic:
        logger.info(
            "=== Executing Dynamic Auto-Mode Selection (Inverse Optimization) ===")
        # Prepare dedicated equipment copy for mode exploration filtered up to target bitrate
        sim_equipment = deepcopy(equipment)
        trx_type = service_req.tsp
        if trx_type in sim_equipment.get("Transceiver", {}):
            all_modes = sim_equipment["Transceiver"][trx_type].mode
            # Consider candidate modes matching or below requested bitrate
            candidate_modes = [m for m in all_modes if m.get(
                "bit_rate", 0) <= service_req.bit_rate]
            if not candidate_modes:
                candidate_modes = all_modes
            sim_equipment["Transceiver"][trx_type].mode = candidate_modes

        # Build network and insert missing elements (EDFA boosters/preamps)
        network = network_from_json(deepcopy(gnpy_topology), sim_equipment)
        add_missing_elements_in_network(network, sim_equipment)

        # Build reference channel for amplifier gain / power design across the band
        ref_params = {
            "request_id": "ref_channel_design",
            "source": source,
            "destination": destination,
            "trx_type": trx_type,
            "trx_mode": "",
            "format": "",
            "nodes_list": [destination],
            "loose_list": ["STRICT"],
            "spacing": 50e9,
            "power": dbm2watt(power_dbm),
            "tx_power": dbm2watt(power_dbm),
            "nb_channel": 76,
            "f_min": service_req.f_min,
            "f_max": service_req.f_max,
        }
        ref_req = PathRequest(**ref_params)
        design_network(ref_req, network, sim_equipment,
                       set_connector_losses=True, verbose=False)

        # Compute candidate physical path
        path = compute_constrained_path(network, service_req)
        logger.info("Identified physical path: %s", [el.uid for el in path])

        # Execute native GNPy inverse mode optimization
        logger.info(
            "Probing physical link GSNR and evaluating hardware modes for %.0f Gbps...",
            bit_rate / 1e9
        )
        opt_res: Any = propagate_and_optimize_mode(
            path, service_req, sim_equipment)
        total_path = []
        selected_mode = None
        if isinstance(opt_res, (tuple, list)):
            if len(opt_res) >= 2:
                total_path = opt_res[0]
                selected_mode = opt_res[1]
            elif len(opt_res) == 1:
                total_path = opt_res[0]
        else:
            total_path = opt_res

        if not total_path:
            blocking = getattr(service_req, "blocking_reason",
                               "NO_PATH_OR_NO_BAUDRATE_WITH_SPACING")
            raise RuntimeError(
                f"No feasible physical optical path found for request {service_req.request_id} (Reason: {blocking})")

        if not selected_mode:
            raise RuntimeError(
                f"No feasible transceiver mode found for request {service_req.request_id}")

        selected_format = selected_mode["format"]
        selected_bitrate = selected_mode["bit_rate"]
        selected_baud_rate = selected_mode["baud_rate"]
        selected_roll_off = selected_mode.get("roll_off", 0.15)
        selected_min_osnr = selected_mode["OSNR"]

        # Calculate optical signal bandwidth and dynamic flex-grid slots (M)
        optical_bandwidth = selected_baud_rate * (1.0 + selected_roll_off)
        m_val = itu_m or max(1, int(-(-optical_bandwidth // slot_granularity)))
        effective_spacing = m_val * slot_granularity
        n_val = itu_n

        final_path = total_path

    else:
        logger.info(
            "=== Executing Forward Simulation (Forced Pre-Selected Mode) ===")
        network = network_from_json(deepcopy(gnpy_topology), equipment)
        network, req, ref_req = designed_network(
            equipment, network, service_req=service_req, no_insert_edfas=False)
        final_path = transmission_simulation(
            equipment, network, req, ref_req)

        selected_format = service_req.format or service_req.tsp_mode
        selected_bitrate = float(service_req.bit_rate or 0.0)
        selected_baud_rate = float(service_req.baud_rate or 0.0)
        selected_roll_off = float(service_req.roll_off or 0.15)
        selected_min_osnr = float(
            getattr(service_req, "required_osnr_db_01nm", None)
            or getattr(service_req, "OSNR", None)
            or 11.0
        )
        optical_bandwidth = selected_baud_rate * (1.0 + selected_roll_off)
        m_slot_from_req = (
            service_req.M[0]
            if (hasattr(service_req, "M") and service_req.M and service_req.M[0] is not None)
            else None
        )
        m_val = m_slot_from_req or itu_m or max(
            1, int(-(-optical_bandwidth // slot_granularity)))
        effective_spacing = m_val * slot_granularity
        n_slot_from_req = (
            service_req.N[0]
            if (hasattr(service_req, "N") and service_req.N and service_req.N[0] is not None)
            else None
        )
        n_val = n_slot_from_req if n_slot_from_req is not None else itu_n

    # 4. Extract physical simulation metrics from destination transceiver node
    dst_node = final_path[-1]
    snr_01nm = getattr(dst_node, "snr_01nm", None)
    snr_array = snr_01nm if snr_01nm is not None else getattr(
        dst_node, "snr", [0.0])
    osnr_01nm = getattr(dst_node, "osnr_ase_01nm", None)
    osnr_array = osnr_01nm if osnr_01nm is not None else [0.0]

    final_gsnr_01nm = float(min(snr_array))
    final_osnr_01nm = float(min(osnr_array))
    chromatic_dispersion = float(
        dst_node.chromatic_dispersion[-1]) if hasattr(dst_node, "chromatic_dispersion") else 0.0
    pmd = float(dst_node.pmd[-1]) if hasattr(dst_node, "pmd") else 0.0
    pdl = float(dst_node.pdl[-1]) if hasattr(dst_node, "pdl") else 0.0
    latency = float(dst_node.latency[-1]
                    ) if hasattr(dst_node, "latency") else 0.0

    path_trace = [
        f"{el.__class__.__name__} ({getattr(el, 'uid', '')})"
        for el in final_path
    ]
    sys_margin = equipment["SI"]["default"].sys_margins
    required_threshold = selected_min_osnr + sys_margin
    is_feasible = (final_gsnr_01nm >= required_threshold) and not getattr(
        service_req, "blocking_reason", None)

    results: Dict[str, Any] = {
        "source": source,
        "destination": destination,
        "requested_bit_rate_gbps": round(bit_rate / 1e9, 2),
        "selected_mode": {
            "format": selected_format,
            "achieved_bit_rate_gbps": round((selected_bitrate or 0.0) / 1e9, 2),
            "baud_rate_gbaud": round((selected_baud_rate or 0.0) / 1e9, 2),
            "signal_bandwidth_ghz": round((optical_bandwidth or 0.0) / 1e9, 2),
            "min_required_osnr_db": round(selected_min_osnr, 2),
            "system_margin_db": round(sys_margin, 2),
            "required_gsnr_threshold_db": round(required_threshold, 2)
        },
        "spectrum_allocation": {
            "optical_band": band,
            "slot_granularity_ghz": round(slot_granularity / 1e9, 2),
            "m_slots": m_val,
            "total_channel_width_ghz": round(effective_spacing / 1e9, 2),
            "n_center_slot": n_val,
            "effective_freq_slot": [{"N": n_val, "M": m_val}]
        },
        "path_sequence": path_trace,
        "total_elements": len(final_path),
        "metrics": {
            "final_gsnr_01nm_db": round(final_gsnr_01nm, 2),
            "final_osnr_ase_01nm_db": round(final_osnr_01nm, 2),
            "snr_margin_db": round(final_gsnr_01nm - required_threshold, 2),
            "chromatic_dispersion_ps_per_nm": round(chromatic_dispersion, 2),
            "pmd_ps": round(pmd, 2),
            "pdl_db": round(pdl, 2),
            "latency_ms": round(latency, 4)
        },
        "feasibility": {
            "service_request_feasible": is_feasible,
            "blocking_reason": getattr(service_req, "blocking_reason", None)
        }
    }

    # 5. Evaluate all transponder modes (Feasible vs Blocked with detailed reasons)
    all_modes_eval: List[Dict[str, Any]] = []
    trx_type = service_req.tsp
    if trx_type in equipment.get("Transceiver", {}):
        for m in equipment["Transceiver"][trx_type].mode:
            m_fmt = m["format"]
            m_br_gbps = m["bit_rate"] / 1e9
            m_baud_gbaud = m["baud_rate"] / 1e9
            m_roll_off = m.get("roll_off", 0.15)
            m_bw = m_baud_gbaud * (1.0 + m_roll_off)
            m_slots = int(-(- (m["baud_rate"] *
                          (1.0 + m_roll_off)) // slot_granularity))
            m_osnr = m["OSNR"]
            m_thresh = m_osnr + sys_margin
            m_margin = final_gsnr_01nm - m_thresh

            # Check feasibility against link GSNR and requested bitrate
            if final_gsnr_01nm < m_thresh:
                m_status = "BLOCKED"
                m_reason = f"Insufficient GSNR ({final_gsnr_01nm:.2f} dB < {m_thresh:.1f} dB, deficit: {m_margin:.2f} dB)"
            elif m["bit_rate"] > bit_rate:
                m_status = "NOT REQUESTED"
                m_reason = f"Capacity exceeds requested service ({m_br_gbps:.0f}G > {bit_rate / 1e9:.0f}G)"
            else:
                m_status = "FEASIBLE"
                m_reason = f"Meets GSNR threshold (margin: +{m_margin:.2f} dB)"
                if m_fmt == selected_format:
                    m_status = "FEASIBLE (SELECTED)"

            all_modes_eval.append({
                "format": m_fmt,
                "bit_rate_gbps": round(m_br_gbps, 1),
                "baud_rate_gbaud": round(m_baud_gbaud, 1),
                "signal_bandwidth_ghz": round(m_bw, 2),
                "m_slots": m_slots,
                "required_threshold_db": round(m_thresh, 2),
                "link_gsnr_db": round(final_gsnr_01nm, 2),
                "snr_margin_db": round(m_margin, 2),
                "status": m_status,
                "reason": m_reason
            })

    results["all_modes_evaluation"] = all_modes_eval

    # 6. Log detailed simulation report
    logger.info("=" * 70)
    logger.info("             GNPy DYNAMIC OPTICAL SIMULATION REPORT")
    logger.info("=" * 70)
    logger.info("Transmission Path:             %s", " -> ".join(path_trace))
    logger.info(
        "Requested Service Bitrate:     %.2f Gbps", results["requested_bit_rate_gbps"])
    logger.info(
        "Optimized Transponder Mode:    %s (%.2f Gbps)",
        results["selected_mode"]["format"],
        results["selected_mode"]["achieved_bit_rate_gbps"]
    )
    logger.info(
        "Selected Symbol Baud Rate:     %.2f Gbaud", results["selected_mode"]["baud_rate_gbaud"])
    logger.info(
        "Signal Optical Bandwidth:      %.2f GHz", results["selected_mode"]["signal_bandwidth_ghz"])
    logger.info(
        "Flex-Grid Slots Allocated (M): %s slices (%.2f GHz)",
        results["spectrum_allocation"]["m_slots"],
        results["spectrum_allocation"]["total_channel_width_ghz"]
    )
    logger.info(
        "ITU Center Slot (N):           %s", results["spectrum_allocation"]["n_center_slot"])
    logger.info(
        "Measured Link GSNR (0.1 nm):   %.2f dB", results["metrics"]["final_gsnr_01nm_db"])
    logger.info(
        "Required GSNR Threshold:       %.2f dB (incl. %s dB margin)",
        results["selected_mode"]["required_gsnr_threshold_db"],
        sys_margin
    )
    logger.info(
        "GSNR Net Margin:               %.2f dB", results["metrics"]["snr_margin_db"])
    logger.info(
        "Accumulated Chromatic Disp.:   %.2f ps/nm", results["metrics"]["chromatic_dispersion_ps_per_nm"])
    logger.info(
        "Polarization Mode Disp. (PMD): %.2f ps", results["metrics"]["pmd_ps"])
    logger.info(
        "Estimated Optical Latency:     %.4f ms", results["metrics"]["latency_ms"])
    logger.info(
        "Overall Service Status:        %s", ">>> FEASIBLE <<<" if is_feasible else ">>> BLOCKED <<<")
    logger.info("=" * 70)
    logger.info("All Transponder Modes Feasibility & Blocking Analysis:")
    logger.info("-" * 110)
    logger.info(
        "%-12s | %-9s | %-10s | %-7s | %-10s | %-9s | Status & Blocking Reason",
        "Mode", "Bitrate", "Baud", "Slots", "Req. GSNR", "Margin"
    )
    logger.info("-" * 110)
    for em in all_modes_eval:
        margin_prefix = "+" if em['snr_margin_db'] >= 0 else ""
        logger.info(
            "%-12s | %-9s | %-10s | %-7s | %-10s | %-9s | %s: %s",
            em['format'],
            f"{em['bit_rate_gbps']:.0f} Gbps",
            f"{em['baud_rate_gbaud']:.1f} Gbaud",
            f"M = {em['m_slots']:<2}",
            f"{em['required_threshold_db']:.1f} dB",
            f"{margin_prefix}{em['snr_margin_db']:.2f} dB",
            em['status'],
            em['reason']
        )
    logger.info("-" * 110)

    return results


def simulate_bitrates(
    gnpy_topology: dict,
    bitrates=(100e9, 200e9, 400e9, 800e9),
    source: str = "T1",
    destination: str = "T2",
    band: str = "C",
    power_dbm: float = 0.0,
    slot_granularity: float = 12.5e9
) -> dict:
    """Run dynamic mode optimization for multiple requested bitrates and return comparative results."""
    all_results: Dict[int, Dict[str, Any]] = {}
    for br in bitrates:
        br_gbps = int(br / 1e9)
        logger.info(
            "\n%s\n# SIMULATING TARGET BITRATE: %d Gbps\n%s",
            "#" * 70,
            br_gbps,
            "#" * 70
        )
        res = process_optimal_path(
            gnpy_topology,
            source=source,
            destination=destination,
            bit_rate=br,
            band=band,
            power_dbm=power_dbm,
            slot_granularity=slot_granularity
        )
        all_results[br_gbps] = res

    # Print Comparative Benchmark Table
    print("\n" + "=" * 108)
    print("                    GNPy MULTI-BITRATE DYNAMIC OPTIMIZATION COMPARATIVE BENCHMARK")
    print("=" * 118)
    print(f"{'Target':<10} | {'Auto-Selected Mode':<18} | {'Baud Rate':<10} | {'Optical BW':<11} | {'Slots (M)':<10} | {'Width':<9} | {'GSNR':<9} | {'Req. OSNR':<10} | {'Margin':<9} | {'Status & Decision':<20}")
    print("-" * 118)
    for br_gbps, res in all_results.items():
        mode = res["selected_mode"]
        spec = res["spectrum_allocation"]
        met = res["metrics"]
        feas = res["feasibility"]
        achieved_br = mode["achieved_bit_rate_gbps"]

        if not feas["service_request_feasible"]:
            status_str = "BLOCKED"
        elif achieved_br < br_gbps:
            status_str = f"FALLBACK ({achieved_br:.0f}G FEASIBLE)"
        else:
            status_str = "FEASIBLE"

        print(
            f"{br_gbps} Gbps".ljust(10) + " | " +
            f"{mode['format']}".ljust(18) + " | " +
            f"{mode['baud_rate_gbaud']:.1f} Gbaud".ljust(10) + " | " +
            f"{mode['signal_bandwidth_ghz']:.1f} GHz".ljust(11) + " | " +
            f"M = {spec['m_slots']} ({spec['slot_granularity_ghz']:.1f}G)".ljust(10) + " | " +
            f"{spec['total_channel_width_ghz']:.1f} GHz".ljust(9) + " | " +
            f"{met['final_gsnr_01nm_db']:.2f} dB".ljust(9) + " | " +
            f"{mode['required_gsnr_threshold_db']:.1f} dB".ljust(10) + " | " +
            f"+{met['snr_margin_db']:.2f} dB".ljust(9) + " | " +
            f"{status_str}".ljust(20)
        )
    print("=" * 118 + "\n")
    return all_results


def main():
    """Parent orchestration function demonstrating dynamic bitrate-driven mode optimization."""
    parser = argparse.ArgumentParser(
        description="GNPy Optical Simulation Pipeline (Dynamic Flex-Grid)")
    parser.add_argument(
        "--topology", "-t",
        type=str,
        default="2-hop-100KM.json",
        help="TFS topology JSON file (default: 2-hop-100KM.json)"
    )
    parser.add_argument(
        "--bitrate", "-b",
        type=str,
        default="all",
        help="Bitrate to simulate in Gbps: 100, 200, 400, 800, or 'all' (default: all)"
    )
    parser.add_argument("--source", "-s", type=str,
                        default="T1", help="Source node UID (default: T1)")
    parser.add_argument("--destination", "-d", type=str,
                        default="T2", help="Destination node UID (default: T2)")
    parser.add_argument("--band", type=str, default="C",
                        help="Optical band C, L, or S (default: C)")
    parser.add_argument("--power", "-p", type=float, default=0.0,
                        help="Channel launch power in dBm (default: 0.0)")
    parser.add_argument("--baud-rate", "--baud", type=float, default=None,
                        help="Symbol rate in Baud (forces forward simulation)")
    parser.add_argument("--mode", "-m", type=str, default=None,
                        help="Transponder mode format (e.g. 'mode 5', 'mode 400G') (forces forward simulation)")
    parser.add_argument("--itu-n", type=int, default=None,
                        help="ITU center frequency slot N index")
    parser.add_argument("--itu-m", type=int, default=None,
                        help="ITU flex-grid slot count M slices")
    parser.add_argument("--slot-granularity", type=float, default=12.5e9,
                        help="Slot granularity in Hz (default: 12.5 GHz)")
    args = parser.parse_args()

    logger.info("=== Starting GNPy Processing Pipeline ===")

    # Step 1: Read TFS topology into memory
    tfs_topology = read_topology(args.topology)

    # Step 2: Translate TFS topology into GNPy processable topology
    gnpy_topology = topology_parser(tfs_topology)

    # Check if forced forward simulation is requested
    is_forced = (args.baud_rate is not None or args.mode is not None)

    try:
        # Step 3: Run Dynamic Flex-Grid Simulation or Forced Simulation
        bitrate_str = str(args.bitrate).strip().lower()
        if bitrate_str == "all" and not is_forced:
            results = simulate_bitrates(
                gnpy_topology,
                bitrates=(100e9, 200e9, 400e9, 800e9),
                source=args.source,
                destination=args.destination,
                band=args.band,
                power_dbm=args.power,
                slot_granularity=args.slot_granularity
            )
        else:
            if bitrate_str == "all":
                target_br = 800e9
            else:
                clean_br = bitrate_str.rstrip("bps").rstrip("g")
                target_br = float(clean_br) * 1e9

            results = process_optimal_path(
                gnpy_topology,
                source=args.source,
                destination=args.destination,
                bit_rate=target_br,
                band=args.band,
                power_dbm=args.power,
                slot_granularity=args.slot_granularity,
                baud_rate=args.baud_rate,
                trx_mode=args.mode,
                itu_n=args.itu_n,
                itu_m=args.itu_m
            )
    except ValueError as e:
        if "Defined propagation band does not match amplifiers band" in str(e):
            logger.error(
                "\n%s\n"
                "PHYSICAL OPTICAL BAND ERROR: %s\n"
                "Requested optical band '%s' is not supported by the EDFAs in eqpt_config.json.\n"
                "The amplifiers operate strictly in C-band (191.275 - 196.125 THz).\n"
                "As detailed in brain.md (Section 7, Q8-Q9), L-band and S-band require dedicated amplifier models.\n"
                "%s",
                "!" * 70,
                e,
                args.band,
                "!" * 70
            )
            return None
        raise

    logger.info("=== GNPy Processing Pipeline Finished Successfully ===")
    return results


if __name__ == "__main__":
    main()
