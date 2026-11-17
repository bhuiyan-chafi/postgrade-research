# GNPy Simulation Q&A

## Q1: The output shows `"Band: C (191.30 - 195.10 THz)"`. Where is this specified?

**A:**

1. **Frequency Limits**: Defined in `BAND_LIMITS` in [`gnpy_tools.py`](gnpy_tools.py#L189-L194):

   ```python
   BAND_LIMITS = {
       "C": {"f_min": 191.3e12, "f_max": 195.1e12},  # 191.30 - 195.10 THz (~1530-1565 nm)
       "L": {"f_min": 184.4e12, "f_max": 191.3e12},
       "S": {"f_min": 196.1e12, "f_max": 205.3e12},
   }
   ```

2. **Default Selection**: `"C"` is set as the default in [`simulator.py`](simulator.py):
   - CLI argument `--band` defaults to `"C"` (line 545).
   - `process_optimal_path(..., band="C")` (line 89).
3. **Log Output**: Formatted inside `build_service_request()` in [`gnpy_tools.py`](gnpy_tools.py#L358-L365).

---

## Q2: What is the purpose of "SI" in `eqpt_config.json`, and how does it relate to optical bands?

**A:**

1. **Definition**: **`SI`** stands for **Spectral Information**. It sets the baseline physical parameters for the entire optical line system before individual lightpaths are routed:

   ```json
   "SI": [{
     "f_min": 191.3e12, "f_max": 195.1e12, "spacing": 50e9,
     "power_dbm": 0, "sys_margins": 2, "baud_rate": 32e9
   }]
   ```

2. **Relation to Bands**:
   - `f_min` and `f_max` define the active transmission band (currently C-band: 191.30 – 195.10 THz).
   - GNPy's `design_network()` uses this frequency range to calculate total channel loading ($\approx 76$ channels) and automatically dimension amplifier gains and tilt targets.
3. **Execution Impact**:
   - **System Margin**: `sys_margins: 2` adds a 2.0 dB margin to transponder feasibility checks (`Required GSNR = Threshold + 2 dB`).
   - **Band Constraint**: The current `eqpt_config.json` configures `SI` and EDFAs for C-band only. Simulating L-band or multi-band (C+L) requires defining matching L-band `SI` blocks and amplifier models in `eqpt_config.json`.

---

## Q3: Channel Spacing, Flex-Grid Slices, Power Modeling, and Mesh Networks

**A:**

1. **50 GHz Spacing vs. 12.5 GHz Flex-Grid:**
   - **50 GHz** in `SI` is the **nominal reference spacing** used for baseline line system design and initial EDFA power loading.
   - **12.5 GHz** is the **atomic flex-grid slot granularity** (ITU-T G.694.1). Optical channel slots are variable: $\text{Width} = M \times 12.5\text{ GHz}$ (e.g., $M=3 \rightarrow 37.5\text{ GHz}$ for 100G; $M=7 \rightarrow 87.5\text{ GHz}$ for 400G).

2. **Where the Code Overrides Spacing and Calculates Power:**
   - In [`gnpy_tools.py`](gnpy_tools.py#L328-L387) (`build_service_request`):
     - Calculates $M = \lceil B_{\text{opt}} / 12.5\text{ GHz} \rceil$ and `effective_spacing = M * 12.5e9`.
     - Converts `power_dbm` to Watts (`dbm2watt(power_dbm)`) and passes both into `PathRequest(spacing=effective_spacing, power=power_watts)`.
   - In [`simulator.py`](simulator.py#L254-L258):
     - `transmission_simulation` runs using `service_req.spacing`, dynamically recalculating channel count (e.g., $\frac{3.8\text{ THz}}{87.5\text{ GHz}} = 43\text{ channels}$) and launch power for the Gaussian Noise (GN) physical model.

3. **Why Divide the Band by Channel Spacing? (Homogeneous vs. Heterogeneous):**
   - **Homogeneous Full-Fill (Single-Demand Testing):** When testing a single lightpath in isolation, GNPy fills the band with identical dummy channels ($N = \frac{\Delta f}{M \times 12.5\text{ GHz}}$) to model the **worst-case nonlinear interference (NLI / XPM)** and EDFA gain saturation of a fully loaded fiber.
   - **Heterogeneous Live Telemetry (SDN / TeraFlowSDN):** With live SDN telemetry, channels have differing bandwidths ($M=3, 7, 9$). GNPy models this directly via `create_arbitrary_spectral_information()` in `gnpy.core.info` using actual per-channel frequencies, slot widths, and powers without dividing by a single spacing.

4. **Multi-Link & ROADM Mesh Networks (Different Channel Counts per Fiber):**
   - In a mesh network (e.g., Fiber 1 has 10 channels, Fiber 5 has 15 channels), intermediate ROADMs add, drop, and express channels.
   - GNPy evaluates physical noise **link-by-link**:
     - **Fiber 1** computes NLI and EDFA loading based on its **10 channels**.
     - **ROADM** merges/filters channels via `SpectralInformation.__add__()`.
     - **Fiber 5** computes NLI and EDFA loading based on its **15 channels**.
   - Accumulated noise (ASE + NLI) is integrated along the path to yield the final end-to-end GSNR at the destination transponder.
