"""
qot_engine.py
Quality of Transmission (QoT) integration engine using GNPy.
Provides GNPy environment validation and equipment configuration loading.
"""

import logging
from pathlib import Path
from typing import Dict, Any

logger = logging.getLogger("SimulatorQoT")

GNPY_IMPORT_ERROR = None
try:
    import gnpy
    from gnpy.tools.json_io import load_equipments_and_configs
    GNPY_AVAILABLE = True
    logger.info("GNPy successfully loaded (version: %s)", getattr(gnpy, "__version__", "local-dev"))
except Exception as err:
    GNPY_IMPORT_ERROR = f"{type(err).__name__}: {err}"
    logger.error("GNPy module could not be imported (%s)", GNPY_IMPORT_ERROR)
    GNPY_AVAILABLE = False


def get_eqpt_config_path() -> Path:
    """Resolve the path to eqpt_config.json."""
    candidates = [
        Path("/app/gnpy/test/eqpt_config.json"),
        Path(__file__).parent.parent / "gnpy" / "test" / "eqpt_config.json",
        Path("/home/chafi/postgrade-research/Papers/qot/simulator/gnpy/test/eqpt_config.json")
    ]
    for p in candidates:
        if p.exists():
            return p
    return candidates[0]


def check_gnpy_status() -> Dict[str, Any]:
    """Verify GNPy module availability and equipment configuration loading.
    
    Returns:
        Dict[str, Any]: Status dictionary containing availability, version,
            and discovered transceiver formats.
    """
    status: Dict[str, Any] = {
        "available": GNPY_AVAILABLE,
        "gnpy_version": getattr(gnpy, "__version__", "unknown") if GNPY_AVAILABLE else None,
        "eqpt_config_loaded": False,
        "eqpt_config_path": None,
        "transceiver_modes": []
    }

    if not GNPY_AVAILABLE:
        if GNPY_IMPORT_ERROR:
            status["error"] = GNPY_IMPORT_ERROR
        return status

    eqpt_path = get_eqpt_config_path()
    status["eqpt_config_path"] = str(eqpt_path)

    if eqpt_path.exists():
        try:
            eqpt = load_equipments_and_configs(eqpt_path, [], [])
            status["eqpt_config_loaded"] = True
            
            # Extract vendorA_trx-type1 modes
            trx_dict = eqpt.get("Transceiver", {})
            trx = trx_dict.get("vendorA_trx-type1", None)
            if trx:
                modes_info = []
                for m in trx.mode:
                    modes_info.append({
                        "format": m["format"],
                        "bit_rate_gbps": round(m["bit_rate"] / 1e9, 1),
                        "baud_rate_gbaud": round(m["baud_rate"] / 1e9, 1),
                        "required_osnr_db": m["OSNR"],
                        "min_spacing_ghz": round(m["min_spacing"] / 1e9, 1)
                    })
                status["transceiver_modes"] = modes_info
        except Exception as exc:
            logger.error("Failed to load eqpt_config.json from %s: %s", eqpt_path, exc)
            status["error"] = str(exc)
    else:
        status["error"] = f"eqpt_config.json not found at {eqpt_path}"

    return status
