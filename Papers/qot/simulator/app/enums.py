import json
from pathlib import Path


def _load_si_default() -> dict:
    """Read the default spectrum information ("SI") from eqpt_config.json."""
    for p in (Path(__file__).resolve().parent.parent / "eqpt_config.json",
              Path("/app/eqpt_config.json")):
        if p.exists():
            with open(p) as fh:
                si = json.load(fh)["SI"]
            return si[0] if isinstance(si, list) else si
    raise ImportError("eqpt_config.json not found, cannot derive the slot grid.")


min_slot_granularity = 12.5e9
# number of FSUs per link bitmap; fixed by the DB schema (links.bitmap default is 2^384 - 1)
DB_BITMAP_SLOTS = 384

# GNPy treats SI.f_min / SI.f_max as the CENTRES of the first / last channel of the
# reference comb (spacing = SI.spacing), so that comb occupies
# [SI.f_min - spacing/2, SI.f_max + spacing/2]. The amplifier band is the limit, so the
# usable slot grid is the range covered by the comb after dropping the two edge
# channels: it starts half a reference channel above SI.f_min and ends half a
# reference channel below SI.f_max. Slot 0 starts at `f_min` (lower edge of slot 0).
_si = _load_si_default()
_ref_spacing = float(_si["spacing"])
f_min = float(round(float(_si["f_min"]) + _ref_spacing / 2.0))
f_max = float(round(float(_si["f_max"]) - _ref_spacing / 2.0))
slots = int(round((f_max - f_min) / min_slot_granularity))
if slots != DB_BITMAP_SLOTS:
    raise ValueError(
        f"eqpt_config.json SI range gives {slots} slots of "
        f"{min_slot_granularity / 1e9} GHz ({f_min / 1e12} - {f_max / 1e12} THz), "
        f"but the DB bitmap schema uses {DB_BITMAP_SLOTS} slots.")
band = "C"
link_status = {
    "free": "free",
    "used": "used",
    "full": "full"
}
# in terrestial networks the typical span range is: 40, 60, 80 and 100
"since we can have different distances in our test topology, I am choosing a mid-range distance for the tests. This is pure intentional."
span_target_length = 60

multiplexer_types = {"optical-roadm", "roadm",
                     "add-drop", "add-drop-multiplexer"}
line_link_types = ["line", "optical-line", "oms", "multiplex"]
default_fiber_variety = "SSMF"
fiber_loss_coef = 0.2
default_edfa_variety = "std_low_gain"

# Worst-case (75°C) single-module electrical power dissipation (W) per transceiver mode
# Kept here rather than eqpt_config.json because GNPy strictly validates eqpt_config.json against its YANG schema.
TRANSCEIVER_MODE_POWER_W = {
    "FS_Ciena_QDD-ZRP-400G": {
        "100G-O-31.5": 18.6,
        "200G-E-60": 21.5,
        "400G-E-65": 22.7,
    },
}
