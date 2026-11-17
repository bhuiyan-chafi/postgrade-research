#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
GNPyTools.py
Helper functions and translation layer for converting TFS (TeraFlowSDN)
logical topologies into GNPy physical element topologies.
"""

import json
import logging
from typing import Optional, Any, Dict, List

# Configure logger
logger = logging.getLogger("GNPyTools")

try:
    from gnpy.topology.request import PathRequest
except ImportError as err:
    logger.error("GNPy is not installed in the current environment: %s", err)
    raise


def map_device_type(tfs_device_type: str = "", uid: str = "") -> str:
    """Map TFS logical device type to GNPy physical element class name."""
    type_normalized = (tfs_device_type or "").lower().strip()
    if any(k in type_normalized for k in ["transponder", "transceiver"]):
        return "Transceiver"
    elif "roadm" in type_normalized:
        return "Roadm"
    elif "fiber" in type_normalized:
        return "Fiber"
    elif "edfa" in type_normalized or "amplifier" in type_normalized:
        return "Edfa"

    # Heuristic based on device UID if device_type was not specified or unknown
    uid_norm = (uid or "").lower().strip()
    if uid_norm.startswith("t") or "trans" in uid_norm or "trx" in uid_norm:
        return "Transceiver"
    elif uid_norm.startswith("r") or "roadm" in uid_norm:
        return "Roadm"

    # Fallback default: Transceiver
    return "Transceiver"


def topology_parser(tfs_data: dict) -> dict:
    """Translate a TFS JSON topology into a GNPy processable topology dictionary.

    Args:
        tfs_data (dict): TFS network data loaded in memory (containing 'optical_links').

    Returns:
        dict: GNPy processable topology with 'elements' and 'connections'.
    """
    logger.info("Starting translation of TFS topology to GNPy format...")

    optical_links = tfs_data.get("optical_links", [])
    if not optical_links:
        logger.warning("No 'optical_links' found in TFS topology data.")

    elements_dict = {}  # uid -> element_dict (to prevent duplicate nodes)
    connections = []

    for link_idx, link in enumerate(optical_links):
        link_name = link.get("name", f"Link_{link_idx}")
        endpoints = link.get("link_endpoint_ids", [])
        if len(endpoints) < 2:
            logger.warning(
                "Skipping link '%s' because it has fewer than 2 endpoints.", link_name)
            continue

        src_ep = endpoints[0]
        dst_ep = endpoints[1]

        src_device = src_ep.get("device_id", {})
        src_uid = src_device.get("device_uuid", {}).get("uuid", "UNKNOWN_SRC")
        src_tfs_type = src_device.get("device_type", "")
        src_gnpy_type = map_device_type(src_tfs_type, src_uid)

        dst_device = dst_ep.get("device_id", {})
        dst_uid = dst_device.get("device_uuid", {}).get("uuid", "UNKNOWN_DST")
        dst_tfs_type = dst_device.get("device_type", "")
        dst_gnpy_type = map_device_type(dst_tfs_type, dst_uid)

        # Register source and destination devices in elements if not already present
        if src_uid not in elements_dict:
            src_elem = {
                "uid": src_uid,
                "type": src_gnpy_type,
                "metadata": {
                    "location": {"city": src_uid, "region": "", "latitude": 0.0, "longitude": 0.0}
                }
            }
            if "type_variety" in src_device:
                src_elem["type_variety"] = src_device["type_variety"]
            elements_dict[src_uid] = src_elem

        if dst_uid not in elements_dict:
            dst_elem = {
                "uid": dst_uid,
                "type": dst_gnpy_type,
                "metadata": {
                    "location": {"city": dst_uid, "region": "", "latitude": 0.0, "longitude": 0.0}
                }
            }
            if "type_variety" in dst_device:
                dst_elem["type_variety"] = dst_device["type_variety"]
            elements_dict[dst_uid] = dst_elem

        optical_details = link.get("optical_details", {})
        spans = optical_details.get("spans", [])

        current_node = src_uid

        if spans:
            # Expand logical TFS link into sequence of physical Spans (Fiber + EDFA)
            for span_idx, span in enumerate(spans, start=1):
                fiber_info = span.get("fiber", {})
                edfa_info = span.get("edfa", {})

                # 1. Create Fiber element
                fiber_uid = f"Fiber_{src_uid}_{dst_uid}_span{span_idx}"
                fiber_params = fiber_info.get("params", {
                    "length": optical_details.get("length", 50),
                    "loss_coef": 0.2,
                    "length_units": "km",
                    "att_in": 0,
                    "con_in": 0.5,
                    "con_out": 0.5,
                    "pmd_coef": 1.265e-15
                })

                elements_dict[fiber_uid] = {
                    "uid": fiber_uid,
                    "type": "Fiber",
                    "type_variety": fiber_info.get("type_variety", "SSMF"),
                    "params": fiber_params
                }

                # Connect previous node -> Fiber
                connections.append(
                    {"from_node": current_node, "to_node": fiber_uid})
                current_node = fiber_uid

                # 2. Create optional EDFA element following the fiber span
                if edfa_info:
                    edfa_uid = f"Edfa_{src_uid}_{dst_uid}_span{span_idx}"
                    edfa_operational = edfa_info.get("operational", {
                        "gain_target": 11,
                        "tilt_target": 0,
                        "out_voa": 0
                    })

                    elements_dict[edfa_uid] = {
                        "uid": edfa_uid,
                        "type": "Edfa",
                        "type_variety": edfa_info.get("type_variety", "std_low_gain"),
                        "operational": edfa_operational
                    }

                    # Connect Fiber -> EDFA
                    connections.append(
                        {"from_node": current_node, "to_node": edfa_uid})
                    current_node = edfa_uid

            # Finally, connect the last element in the span chain to destination node
            connections.append({"from_node": current_node, "to_node": dst_uid})

        else:
            # If no physical spans defined (e.g. intra-office patch cord / length=0)
            logger.info("Link '%s' has no physical spans. Connecting directly: %s -> %s",
                        link_name, src_uid, dst_uid)
            connections.append({"from_node": src_uid, "to_node": dst_uid})

    gnpy_topology = {
        "network_name": "TFS Translated Optical Network",
        "elements": list(elements_dict.values()),
        "connections": connections
    }

    logger.info("Translation complete! Translated %d elements and %d connections.", len(
        gnpy_topology['elements']), len(gnpy_topology['connections']))
    logger.info("Translated GNPy Topology:\n%s",
                json.dumps(gnpy_topology, indent=2))

    return gnpy_topology


# Optical band frequency limits (Hz)
BAND_LIMITS = {
    "C": {"f_min": 191.3e12, "f_max": 195.1e12},  # C-band: ~1530 - 1565 nm
    "L": {"f_min": 184.4e12, "f_max": 191.3e12},  # L-band: ~1565 - 1625 nm
    "S": {"f_min": 196.1e12, "f_max": 205.3e12},  # S-band: ~1460 - 1530 nm
}

# Standard coherent bitrate profiles (ITU-T flexible grid compatible) matching eqpt_config.json
BITRATE_PROFILES: Dict[float, Dict[str, Any]] = {
    800e9: {
        "baud_rate": 96e9,
        "format": "DP-32QAM",
        "trx_mode": "mode 6",
        "min_osnr": 22.0,
        "description": "800G coherent (DP-32QAM @ 96 Gbaud)"
    },
    400e9: {
        "baud_rate": 66e9,
        "format": "DP-16QAM",
        "trx_mode": "mode 5",
        "min_osnr": 18.0,
        "description": "400G coherent (DP-16QAM @ 66 Gbaud)"
    },
    200e9: {
        "baud_rate": 66e9,
        "format": "DP-QPSK",
        "trx_mode": "mode 4",
        "min_osnr": 15.0,
        "description": "200G coherent (DP-QPSK @ 66 Gbaud)"
    },
    100e9: {
        "baud_rate": 32e9,
        "format": "DP-QPSK",
        "trx_mode": "mode 1",
        "min_osnr": 11.0,
        "description": "100G coherent (DP-QPSK @ 32 Gbaud)"
    }
}

# Supported aliases for transceiver modes
MODE_ALIASES = {
    "mode 800g": "mode 6",
    "mode 400g": "mode 5",
    "800g": "mode 6",
    "400g": "mode 5",
    "200g": "mode 4",
    "100g": "mode 1",
}


def build_service_request(
    source: str = "T1",
    destination: str = "T2",
    bit_rate: float = 800e9,               # Default: 800 Gbps
    band: str = "C",
    slot_granularity: float = 12.5e9,      # ITU Flex-Grid slice (12.5 GHz)
    # None = dynamically selected by GNPy optimizer
    baud_rate: Optional[float] = None,
    roll_off: float = 0.15,
    power_dbm: float = 0.0,
    # None = unassigned center frequency (dynamic RSA)
    itu_n: Optional[int] = None,
    # None = dynamically calculated from selected mode
    itu_m: Optional[int] = None,
    trx_type: str = "vendorA_trx-type1",
    # None = dynamically selected by GNPy optimizer
    trx_mode: Optional[str] = None,
    format_name: Optional[str] = None,
    min_osnr: Optional[float] = None,
    # Max search spacing window for mode exploration
    max_spacing: float = 150e9,
    request_id: Optional[str] = None
):
    """Construct a GNPy PathRequest.

    If baud_rate and trx_mode are None (default), creates an unconstrained dynamic request.
    GNPy will evaluate the physical link GSNR, discover feasible transponder modes from
    eqpt_config.json, select the best modulation format, and calculate flex-grid slots (M).

    If baud_rate or trx_mode is provided, operates in forced mode for forward simulation.

    Args:
        source (str): UID of the source transceiver node (e.g. 'T1').
        destination (str): UID of the destination transceiver node (e.g. 'T2').
        bit_rate (float): Requested service bit rate in bps (defaults to 800e9 / 800 Gbps).
        band (str): Optical band identifier ('C', 'L', 'S'). Defaults to 'C'.
        slot_granularity (float): Base flex-grid slice width in Hz (default 12.5 GHz).
        baud_rate (float, optional): Symbol rate in Baud. None for dynamic auto-selection.
        roll_off (float): Pulse-shaping roll-off factor (default 0.15).
        power_dbm (float): Channel optical launch power in dBm.
        itu_n (int, optional): Central frequency index (f_c = 193.1 THz + n * 6.25 GHz).
        itu_m (int, optional): Number of 12.5 GHz slots. If None, calculated from selected mode.
        trx_type (str): Transceiver equipment model identifier.
        trx_mode (str, optional): Transceiver mode. None for dynamic auto-selection.
        format_name (str, optional): Modulation format name. None for dynamic auto-selection.
        min_osnr (float, optional): Minimum required OSNR. None for dynamic auto-selection.
        max_spacing (float): Maximum spacing search boundary (default 150 GHz).
        request_id (str, optional): Unique request identifier string.

    Returns:
        PathRequest: Configured GNPy PathRequest object.
    """
    band_key = (band or "C").upper().strip()
    if band_key not in BAND_LIMITS:
        raise ValueError(
            f"Unsupported band '{band}'. Supported bands are: {list(BAND_LIMITS.keys())}")

    f_limits = BAND_LIMITS[band_key]
    power_watts = 10.0 ** (power_dbm / 10.0) * 1e-3
    req_id = request_id or f"TFS_{band_key}_{source}_{destination}_{int(bit_rate / 1e9)}G"

    # Case A: Forced Mode (Forward Simulation)
    if baud_rate is not None or trx_mode is not None:
        resolved_trx_mode = trx_mode
        if resolved_trx_mode:
            resolved_trx_mode = MODE_ALIASES.get(
                str(resolved_trx_mode).lower().strip(), resolved_trx_mode)

        resolved_baud_rate = baud_rate
        resolved_format = format_name
        resolved_osnr = min_osnr

        # Derive defaults from profile if available
        if bit_rate in BITRATE_PROFILES:
            prof = BITRATE_PROFILES[bit_rate]
            resolved_baud_rate = resolved_baud_rate or float(prof["baud_rate"])
            resolved_trx_mode = resolved_trx_mode or str(prof["trx_mode"])
            resolved_format = resolved_format or str(prof["format"])
            resolved_osnr = resolved_osnr or float(prof["min_osnr"])
        elif resolved_trx_mode:
            for prof in BITRATE_PROFILES.values():
                if prof["trx_mode"] == resolved_trx_mode:
                    resolved_baud_rate = resolved_baud_rate or float(
                        prof["baud_rate"])
                    resolved_format = resolved_format or str(prof["format"])
                    resolved_osnr = resolved_osnr or float(prof["min_osnr"])
                    break

        resolved_format = resolved_format or "Custom"
        optical_bandwidth = (resolved_baud_rate or 32e9) * (1.0 + roll_off)
        resolved_m = itu_m or max(
            1, int(-(-optical_bandwidth // slot_granularity)))
        effective_spacing = resolved_m * slot_granularity
        effective_slot: Optional[List[Dict[str, Optional[int]]]] = [
            {"N": itu_n, "M": resolved_m}]

        logger.info(
            "Service Request [Forced Forward Simulation] for %.0f Gbps:\n"
            "  - Mode: %s (%s @ %.1f Gbaud)\n"
            "  - Required Slots (M): %s (%.1f GHz)\n"
            "  - ITU Center Slot (N): %s",
            bit_rate / 1e9,
            resolved_trx_mode,
            resolved_format,
            (resolved_baud_rate or 0) / 1e9,
            resolved_m,
            effective_spacing / 1e9,
            "Unassigned" if itu_n is None else itu_n
        )
    # Case B: Dynamic Mode Selection (Inverse Optimization)
    else:
        resolved_baud_rate = None
        resolved_trx_mode = None
        resolved_format = None
        resolved_osnr = None
        effective_spacing = max_spacing
        effective_slot = [{"N": itu_n, "M": itu_m}] if (
            itu_n is not None or itu_m is not None) else None

        logger.info(
            "Service Request [Dynamic Auto-Mode Selection] for %.0f Gbps:\n"
            "  - Band:                %s (%.2f - %.2f THz)\n"
            "  - Transceiver Model:   %s\n"
            "  - Mode / Baud Rate:    UNASSIGNED (GNPy will optimize based on path GSNR)\n"
            "  - Flex-Grid Slots (M): UNASSIGNED (Derived dynamically from chosen mode)\n"
            "  - ITU Center Slot (N): %s",
            bit_rate / 1e9,
            band_key,
            f_limits["f_min"] / 1e12,
            f_limits["f_max"] / 1e12,
            trx_type,
            "Unassigned (Dynamic RSA)" if itu_n is None else itu_n
        )

    req = PathRequest(
        request_id=req_id,
        source=source,
        destination=destination,
        nodes_list=[destination],
        loose_list=["STRICT"],
        f_min=f_limits["f_min"],
        f_max=f_limits["f_max"],
        spacing=effective_spacing,
        baud_rate=resolved_baud_rate,
        bit_rate=bit_rate,
        path_bandwidth=bit_rate,
        roll_off=roll_off,
        tx_osnr=40.0,
        equalization_offset_db=0.0,
        penalties={},
        power=power_watts,
        tx_power=power_watts,
        trx_type=trx_type,
        trx_mode=resolved_trx_mode,
        format=resolved_format,
        OSNR=resolved_osnr,
        effective_freq_slot=effective_slot
    )
    # Ensure OSNR attribute is preserved directly on request for backwards compatibility
    setattr(req, "OSNR", resolved_osnr)
    return req
