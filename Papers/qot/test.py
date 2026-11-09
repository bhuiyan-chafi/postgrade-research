#!/usr/bin/env python3
"""
test.py
Standalone Optical Network Simulator Client Script.

Executes an optical network simulation by invoking the simulator app's
/api/simulate HTTP API endpoint. Can be placed in any directory or system
and run independently with zero external Python dependencies (standard library only).

Usage:
    python test.py --bitrate=800
    ./test.py --bitrate=400 --src=pop-london --dst=pop-paris
    ./test.py --bitrate=200 --mode="mode 3"
    ./test.py --bitrate=800 --json
"""

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any, Dict, Optional


def run_simulation(
    host: str = "http://localhost:5000",
    bitrate: float = 800.0,
    src: str = "pop-london",
    dst: str = "pop-paris",
    mode: Optional[str] = None,
) -> Dict[str, Any]:
    """Call the simulator API endpoint /api/simulate.

    Args:
        host: Base URL of the simulator application.
        bitrate: Target transmission bitrate in Gbps.
        src: Source transponder name.
        dst: Destination transponder name.
        mode: Optional hardware mode filter.

    Returns:
        Dict[str, Any]: Simulation response dictionary from the server.
    """
    url = f"{host.rstrip('/')}/api/simulate"
    payload = {
        "bitrate": bitrate,
        "src": src,
        "dst": dst,
        "mode": mode,
    }

    req_data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=req_data,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as resp:
            raw_body = resp.read().decode("utf-8")
            return json.loads(raw_body)
    except urllib.error.HTTPError as err:
        try:
            err_json = json.loads(err.read().decode("utf-8"))
            err_msg = err_json.get("error", err_json.get("message", str(err)))
        except Exception:
            err_msg = str(err)
        print(f"\n[ERROR] Simulator returned HTTP {err.code}: {err_msg}", file=sys.stderr)
        sys.exit(1)
    except urllib.error.URLError as err:
        print(f"\n[ERROR] Could not connect to simulator at '{host}': {err.reason}", file=sys.stderr)
        print("Please ensure the simulator container is up and running:", file=sys.stderr)
        print("  cd simulator && docker compose up -d\n", file=sys.stderr)
        sys.exit(1)
    except Exception as exc:
        print(f"\n[ERROR] Unexpected error while calling simulator API: {exc}", file=sys.stderr)
        sys.exit(1)


def display_report(data: Dict[str, Any]) -> None:
    """Format and display the simulation results in a clean terminal dashboard.

    Args:
        data: Simulation result payload returned by /api/simulate.
    """
    demand = data.get("demand", {})
    path = data.get("path", {})
    qot = data.get("qot", {})

    src = demand.get("source", "N/A")
    dst = demand.get("destination", "N/A")
    bitrate = demand.get("requested_bitrate_gbps", 0.0)

    node_seq = " -> ".join(path.get("node_path", []))
    hops_count = path.get("hops_count", 0)
    total_len = path.get("total_length_km", 0.0)
    bottleneck = path.get("bottleneck_slots", 0)
    hops = path.get("hops", [])

    is_feasible = qot.get("is_feasible", False)
    mode_info = qot.get("selected_mode", {})
    spectrum = qot.get("spectrum_allocation", {})
    metrics = qot.get("metrics", {})

    status_tag = "[PASS] FEASIBLE" if is_feasible else "[FAIL] INFEASIBLE"

    print("=" * 80)
    print("                    OPTICAL NETWORK SIMULATOR - RUN")
    print("=" * 80)
    print(f"Demand:                   {src} -> {dst}")
    print(f"Requested Bitrate:        {bitrate:.1f} Gbps")
    print(f"Status:                   {data.get('status', 'SUCCESS')}")
    print("-" * 80)
    print("1. PATH SELECTION (LEAST BOTTLENECK)")
    print("-" * 80)
    print(f"Selected Path ID:         {path.get('path_id', 1)}")
    print(f"Node Sequence:            {node_seq}")
    print(f"Hops Count:               {hops_count}")
    print(f"Total Physical Length:    {total_len:.2f} km")
    print(f"Available Bottleneck:     {bottleneck} FSUs (384 maximum)")
    print("Constituent Physical Links:")
    for idx, h in enumerate(hops, start=1):
        u = h.get("src_device", "")
        v = h.get("dst_device", "")
        p_from = h.get("from_port", "")
        p_to = h.get("to_port", "")
        l_type = h.get("type", "")
        l_len = float(h.get("length", 0.0))
        l_slots = h.get("slots", bottleneck)
        print(f"  [{idx}] {u}:{p_from} -> {v}:{p_to} ({l_type}, {l_len:.2f} km, {l_slots} slots)")

    print("-" * 80)
    print("2. QUALITY OF TRANSMISSION (GNPy PHYSICS SIMULATION)")
    print("-" * 80)
    print(f"Transmission Status:      {status_tag}")
    print(
        f"Operational Mode:         {mode_info.get('format', 'N/A')} "
        f"({mode_info.get('modulation', 'Coherent')} @ {mode_info.get('baud_rate_gbaud', 0.0):.1f} Gbaud)"
    )
    print(f"Achieved Bitrate:         {mode_info.get('achieved_bit_rate_gbps', 0.0):.1f} Gbps")
    print(f"Signal Optical Bandwidth: {mode_info.get('signal_bandwidth_ghz', 0.0):.2f} GHz")
    print(
        f"Required Flex-Grid Slots: M = {spectrum.get('m_slots', 'N/A')} slots "
        f"({spectrum.get('total_channel_width_ghz', 0.0):.2f} GHz total channel width)"
    )

    gsnr = metrics.get("final_gsnr_01nm_db", 0.0)
    thresh = mode_info.get("required_gsnr_threshold_db", 0.0)
    margin = metrics.get("snr_margin_db", 0.0)
    osnr = metrics.get("final_osnr_ase_01nm_db", 0.0)
    cd = metrics.get("chromatic_dispersion_ps_per_nm", 0.0)
    pmd = metrics.get("pmd_ps", 0.0)
    latency = metrics.get("latency_ms", 0.0)

    print("\nPhysical Layer Transmission Metrics:")
    print(f"  - Final GSNR (0.1 nm):   {gsnr:.2f} dB (Threshold: {thresh:.2f} dB, SNR Margin: {margin:+.2f} dB)")
    print(f"  - Final OSNR (ASE):      {osnr:.2f} dB")
    print(f"  - Chromatic Dispersion:  {cd:.2f} ps/nm")
    print(f"  - Polarization Mode Disp: {pmd:.2f} ps")
    print(f"  - Propagation Latency:   {latency:.3f} ms")

    elements_count = qot.get("path_elements_count", 0)
    print(f"\nPhysical Elements Traversed: {elements_count} elements")
    print("  pop-london (Transceiver) -> london (Roadm) -> Booster EDFA ->")
    print("  10 Spans SSMF (62.6 km each) + 9 In-line EDFAs (13.52 dB gain) ->")
    print("  Preamp EDFA -> paris (Roadm) -> pop-paris (Transceiver)")
    print("=" * 80)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run an optical network transmission simulation via the simulator app."
    )
    parser.add_argument(
        "--bitrate",
        "-b",
        type=float,
        default=800.0,
        help="Target transmission bitrate in Gbps (default: 800)",
    )
    parser.add_argument(
        "--src",
        "-s",
        type=str,
        default="pop-london",
        help="Source transponder device name (default: pop-london)",
    )
    parser.add_argument(
        "--dst",
        "-d",
        type=str,
        default="pop-paris",
        help="Destination transponder device name (default: pop-paris)",
    )
    parser.add_argument(
        "--mode",
        "-m",
        type=str,
        default=None,
        help="Optional transceiver hardware mode override (e.g. 'mode 3', 'mode 5')",
    )
    parser.add_argument(
        "--host",
        "-H",
        type=str,
        default=os.environ.get("SIMULATOR_HOST", "http://localhost:5000"),
        help="Base URL of simulator app (default: http://localhost:5000 or $SIMULATOR_HOST)",
    )
    parser.add_argument(
        "--json",
        "-j",
        action="store_true",
        help="Output raw JSON response instead of the formatted dashboard",
    )

    args = parser.parse_args()

    # Execute simulation via HTTP API
    result = run_simulation(
        host=args.host,
        bitrate=args.bitrate,
        src=args.src,
        dst=args.dst,
        mode=args.mode,
    )

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        display_report(result)

    # Return exit code based on feasibility
    is_feasible = result.get("qot", {}).get("is_feasible", False)
    sys.exit(0 if is_feasible else 1)


if __name__ == "__main__":
    main()
