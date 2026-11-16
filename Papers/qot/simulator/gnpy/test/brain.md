# TFS-to-GNPy Translation & Optical Simulation Engine

## 1. Core Architecture & Objectives

- **Goal**: In-memory translation of TeraFlowSDN (TFS) logical topologies into GNPy physical element topologies, dynamic physical GSNR probing, and closed-loop optical mode/spectrum auto-optimization.
- **Key Paradigm**:
  - **TFS** specifies _what_ service is needed (`source`, `destination`, requested `bit_rate`, and `band`).
  - **GNPy** determines _how_ to physically transmit it: evaluates candidate physical paths, measures physical link GSNR, dynamically selects the highest feasible transponder modulation format from `eqpt_config.json`, computes the required optical bandwidth, and calculates the required ITU-T G.694.1 flex-grid slots $M$.
- **Components**:
  - `test/2-hop-100KM.json`: Enriched TFS logical topology input.
  - `test/eqpt_config.json`: Local equipment profile (defines transponder modes 100G, 200G, 400G, 800G; ROADM `type_variety: "default"`).
  - `test/GNPyTools.py`: Translation layer (`topology_parser`, `build_service_request`).
  - `test/GNPy.py`: Orchestration & simulation runner (`read_topology`, `process_optimal_path`, `main`).

---

## 2. Element & Schema Mapping (TFS $\to$ GNPy)

| TFS Concept     | TFS Field / Value                    | GNPy Class    | GNPy Properties                                                                    |
| :-------------- | :----------------------------------- | :------------ | :--------------------------------------------------------------------------------- |
| **Transponder** | `device_type: "optical-transponder"` | `Transceiver` | Ingress/egress endpoint                                                            |
| **ROADM**       | `device_type: "optical-roadm"`       | `Roadm`       | Switching node (`type_variety: "default"`)                                         |
| **Fiber Span**  | `spans[].fiber`                      | `Fiber`       | `type_variety: "SSMF"`, `params: {length, loss_coef, con_in, con_out, pmd_coef}`   |
| **In-line Amp** | `spans[].edfa`                       | `Edfa`        | `type_variety: "std_low_gain"`, `operational: {gain_target, tilt_target, out_voa}` |

---

## 3. Optical Physics Rules for Translation

1. **Link vs. Span**:
   - **TFS Link**: Logical adjacency between two managed devices (`T1->R1`, `R1->T2`).
   - **GNPy Span**: Unamplified fiber glass segment strictly bounded by amplifiers.
2. **Intermediate EDFA Splitting**:
   - Adding an in-line amplifier strictly splits the link into sequential spans:
     $$\text{Link} \implies \text{Node}_A \to \text{Fiber}_1 \to \text{EDFA}_1 \to \text{Fiber}_2 \to \text{EDFA}_2 \dots \to \text{Node}_B$$
3. **ROADM Amplification**:
   - ROADMs introduce ~18 dB internal loss. Egress requires a booster EDFA before long fiber spans. GNPy auto-design (`designed_network` / `add_missing_elements_in_network`) automatically inserts missing boosters/preamps if not explicitly declared.
4. **2-Hop 100KM Reference Setup**:
   - `T1 -> R1`: $50\text{ km}$ SSMF ($0.2\text{ dB/km} + 1\text{ dB con} = 11\text{ dB loss}$) + `std_low_gain` EDFA ($11\text{ dB gain}$).
   - `R1 -> T2`: $50\text{ km}$ SSMF ($11\text{ dB loss}$) + `std_low_gain` EDFA ($11\text{ dB gain}$).

---

## 4. Pipeline Execution: Forward Simulation vs. Inverse Mode Optimization

GNPy supports two execution paradigms:

```
[TFS Service Request] (source, destination, requested bit_rate, band)
          │
          ├───────────────────────────────────────────────────────┐
          ▼ (baud_rate & format = None)                           ▼ (baud_rate & format forced)
[1. Dynamic Auto-Mode Optimization]                      [2. Forward Physical Simulation]
  - GNPy measures physical link GSNR                        - User forces fixed format & baud rate
  - Scans hardware modes in eqpt_config.json                - GNPy runs physical propagation
  - Selects best mode: GSNR >= OSNR_req + margin            - Verifies PASS / FAIL
  - Computes Bandwidth B = Rs * (1 + beta)
  - Derives Flex-Grid Slots M = ceil(B / 12.5 GHz)
          │                                                       │
          └───────────────────────────┬───────────────────────────┘
                                      ▼
                        [Structured Results for TFS]
                        (Selected Mode, M slots, N slot, GSNR, Margins, Latency)
```

### Flowchart: Inverse Mode Optimizer (`propagate_and_optimize_mode`)

1. **Probe**: Injects a reference comb across the candidate physical path to measure GSNR, ASE accumulation, and NLI noise.
2. **Explore Modes**: Iterates through `equipment['Transceiver'][req.tsp].mode` from highest bitrate/spectral efficiency downward.
3. **Feasibility Check**:
   $$\min(\text{GSNR} - \text{penalties}) \ge \text{Mode.OSNR}_{\text{req}} + \text{SI.sys\_margins}$$
4. **Dynamic Flex-Grid Allocation**:
   $$B_{\text{opt}} = R_{\text{baud}} \times (1 + \text{roll\_off}), \quad M = \left\lceil \frac{B_{\text{opt}}}{12.5\text{ GHz}} \right\rceil$$
5. **Frequency Slot Assignment**: Assigns center slot $N$ ($f_c = 193.1\text{ THz} + n \times 6.25\text{ GHz}$) in free contiguous spectrum.

---

## 5. Benchmark Dynamic Optimization Results

### A. 100 km Reference Setup (`2-hop-100KM.json`, 2 spans of 50 km)

- **Physical Route**: `T1 -> Fiber (50km) -> EDFA (11dB) -> R1 -> EDFA (Booster) -> Fiber (50km) -> EDFA (11dB) -> T2`
- **Transceiver Library**: `vendorA_trx-type1` in `eqpt_config.json` | C-band | System Margin: $2.0\text{ dB}$

| Requested Bitrate | Auto-Selected Mode |     Symbol Rate     | Signal Optical BW  | Flex-Grid Slots ($M$) |    Total Width     |   Measured GSNR   | Threshold (incl. Margin) |  GSNR Net Margin   |    Status    |
| :---------------: | :----------------: | :-----------------: | :----------------: | :-------------------: | :----------------: | :---------------: | :----------------------: | :----------------: | :----------: |
|   **800 Gbps**    |    `mode 800G`     | $96.0\text{ Gbaud}$ | $110.4\text{ GHz}$ |  **$M = 9$ slices**   | $112.5\text{ GHz}$ | $29.37\text{ dB}$ |     $24.0\text{ dB}$     | $+5.37\text{ dB}$  | **FEASIBLE** |
|   **400 Gbps**    |    `mode 400G`     | $66.0\text{ Gbaud}$ | $75.9\text{ GHz}$  |  **$M = 7$ slices**   | $87.5\text{ GHz}$  | $29.30\text{ dB}$ |     $20.0\text{ dB}$     | $+9.30\text{ dB}$  | **FEASIBLE** |
|   **200 Gbps**    |      `mode 2`      | $66.0\text{ Gbaud}$ | $75.9\text{ GHz}$  |  **$M = 7$ slices**   | $87.5\text{ GHz}$  | $29.30\text{ dB}$ |     $17.0\text{ dB}$     | $+12.30\text{ dB}$ | **FEASIBLE** |
|   **100 Gbps**    |      `mode 1`      | $32.0\text{ Gbaud}$ | $36.8\text{ GHz}$  |  **$M = 3$ slices**   | $37.5\text{ GHz}$  | $28.88\text{ dB}$ |     $13.0\text{ dB}$     | $+15.88\text{ dB}$ | **FEASIBLE** |

- **Accumulated Chromatic Dispersion**: $1,670.0\text{ ps/nm}$ | **PMD**: $0.4\text{ ps}$ | **Latency**: $0.4897\text{ ms}$

---

### B. 1000 km Long-Haul Setup (`2-hop-1000KM.json`, 20 spans of 50 km)

- **Physical Route**: `T1 -> [10 spans x 50km + EDFA] -> R1 -> EDFA (Booster) -> [10 spans x 50km + EDFA] -> T2`
- **Transceiver Library**: `vendorA_trx-type1` in `eqpt_config.json` | C-band | System Margin: $2.0\text{ dB}$

| Requested Bitrate |    Auto-Selected Mode    |     Symbol Rate     | Signal Optical BW | Flex-Grid Slots ($M$) |    Total Width    |   Measured GSNR   | Threshold (incl. Margin) |  GSNR Net Margin  |          Status          |
| :---------------: | :----------------------: | :-----------------: | :---------------: | :-------------------: | :---------------: | :---------------: | :----------------------: | :---------------: | :----------------------: |
|   **800 Gbps**    | `mode 400G` _(Fallback)_ | $66.0\text{ Gbaud}$ | $75.9\text{ GHz}$ |  **$M = 7$ slices**   | $87.5\text{ GHz}$ | $22.94\text{ dB}$ |     $20.0\text{ dB}$     | $+2.94\text{ dB}$ | **FEASIBLE (Downrated)** |
|   **400 Gbps**    |       `mode 400G`        | $66.0\text{ Gbaud}$ | $75.9\text{ GHz}$ |  **$M = 7$ slices**   | $87.5\text{ GHz}$ | $22.94\text{ dB}$ |     $20.0\text{ dB}$     | $+2.94\text{ dB}$ |       **FEASIBLE**       |
|   **200 Gbps**    |         `mode 2`         | $66.0\text{ Gbaud}$ | $75.9\text{ GHz}$ |  **$M = 7$ slices**   | $87.5\text{ GHz}$ | $22.94\text{ dB}$ |     $17.0\text{ dB}$     | $+5.94\text{ dB}$ |       **FEASIBLE**       |
|   **100 Gbps**    |         `mode 1`         | $32.0\text{ Gbaud}$ | $36.8\text{ GHz}$ |  **$M = 3$ slices**   | $37.5\text{ GHz}$ | $22.36\text{ dB}$ |     $13.0\text{ dB}$     | $+9.36\text{ dB}$ |       **FEASIBLE**       |

- **Accumulated Chromatic Dispersion**: $16,700.0\text{ ps/nm}$ | **PMD**: $1.27\text{ ps}$ | **Latency**: $4.8967\text{ ms}$
- **Key Finding**: `mode 800G` requires $24.0\text{ dB}$ (with margin). Because link GSNR is $22.94\text{ dB}$ ($-1.06\text{ dB}$ deficit), GNPy rejects 800G and automatically falls back to `mode 400G`.

---

## 6. Flex-Grid & Multi-Band Engine (Closed-Loop TFS Integration)

- **Flex-Grid (ITU-T G.694.1)**:
  - Base slice: `slot_granularity = 12.5e9` ($12.5\text{ GHz}$).
  - Slot Representation: `effective_freq_slot: [{"N": n, "M": m}]` where $f_c = 193.1\text{ THz} + n \times 6.25\text{ GHz}$, $\text{width} = m \times 12.5\text{ GHz}$.
  - Slot Allocation: Center frequency $N$ defaults to `None` (unassigned for dynamic RSA/RWA), while $M$ is dynamically derived from the selected transponder mode.
- **Optical Bands**:
  - `C-band`: $191.3 - 195.1\text{ THz}$ (~$1530 - 1565\text{ nm}$).
  - `L-band`: $184.4 - 191.3\text{ THz}$ (~$1565 - 1625\text{ nm}$).
  - `S-band`: $196.1 - 205.3\text{ THz}$ (~$1460 - 1530\text{ nm}$).
- **Key API Signatures**:
  - `GNPyTools.topology_parser(tfs_data: dict) -> dict`
  - `GNPyTools.build_service_request(source="T1", destination="T2", bit_rate=800e9, band="C", baud_rate=None, trx_mode=None, ...) -> PathRequest`
  - `GNPy.process_optimal_path(gnpy_topology, source="T1", destination="T2", bit_rate=800e9, band="C", ...) -> dict`
  - `GNPy.simulate_bitrates(gnpy_topology, bitrates=(100e9, 200e9, 400e9, 800e9), ...) -> dict`
  - CLI usage: `python GNPy.py` (runs all 4 bitrates by default) or `python GNPy.py --bitrate 400` (runs specific bitrate).
  - Multi-topology support: `python GNPy.py --topology 2-hop-1000KM.json`
  - Transponder Modes Audit: `results["all_modes_evaluation"]` returns full feasibility and blocking reasons for all modes on the link.

---

## 7. Q&A Knowledge Base

### Q1: Are the `bit_rate` and `baud_rate` in `eqpt_config.json` under each mode the highest achievable values?

- **Per Mode (NO):** They are **fixed nominal operating values** (a locked DSP profile of modulation format + symbol clock + FEC code), not a variable range.
- **Per Transceiver (YES):** The top mode in the list (e.g., Mode 8: 800 Gbps, 96 Gbaud) represents the **maximum physical capability / ceiling** of that hardware.

### Q2: Why do Mode 2 (200G) and Mode 4 (400G) share the same 66 Gbaud symbol rate?

- Mode 4 doubles throughput by **doubling modulation density** (DP-16QAM at 4 bits/sym/pol vs. DP-QPSK at 2 bits/sym/pol), not by clocking faster. Both fit in the same 75 GHz ($M=6$) slot.

### Q3: What is the difference between Measured GSNR and Required GSNR?

- **Measured GSNR:** Physical link quality calculated from fiber propagation ($P_{\text{signal}} / [P_{\text{ASE}} + P_{\text{NLI}} + P_{\text{TX}} + P_{\text{ROADM}}]$).
- **Required GSNR:** Hardware decoding threshold ($\text{Mode OSNR} + \text{sys\_margins}$).
- **Net Margin:** $\text{Measured GSNR} - \text{Required GSNR}$. Feasible if $\ge 0\text{ dB}$.

### Q4: What does `min_spacing` mean?

- The **minimum allowable frequency slot width** ($W \ge \text{min\_spacing}$) needed to prevent optical filter clipping and adjacent-channel crosstalk.

### Q5: Is the modulation format permanently tied to each transceiver mode? Why does Mode 8 use DP-32QAM?

- **Permanence (YES):** A mode is a hardcoded DSP firmware preset. The modulation format, symbol clock, and FEC algorithm are permanently locked for that mode. To change the modulation, you must select a different mode.
- **Why Mode 8 requires DP-32QAM:**
  - To carry an **800 Gbps net payload**, the line rate must be $\approx 960\text{ Gbps}$ gross (including ~20% SD-FEC overhead).
  - At a clock of **$96\text{ Gbaud}$**, the required spectral efficiency is $960\text{ Gbps} / 96\text{ Gbaud} = 10\text{ bits per dual-pol symbol}$ ($5\text{ bits/pol}$).
  - Because $2^5 = 32$, this mathematically necessitates **DP-32QAM** (or shaped PCS-64QAM). 16-QAM ($4\text{ bits/pol} = 8\text{ bits/sym}$) at $96\text{ Gbaud}$ yields only $768\text{ Gbps}$ gross, which is physically insufficient to carry 800G.

### Q6: What happens if I establish a 400G channel using Mode 8?

- **Line Behavior:** The line rate stays at $800\text{ Gbps}$ (transmitting 400G payload + 400G idle padding) at $96\text{ Gbaud}$ with DP-32QAM.
- **The Penalties:**
  - **Wasted Spectrum:** Consumes $112.5\text{ GHz}$ ($M=9$) instead of $75.0\text{ GHz}$ ($M=6$), wasting $37.5\text{ GHz}$ of optical spectrum.
  - **GSNR Penalty ($+4.0\text{ dB}$):** Requires $24.0\text{ dB}$ instead of $20.0\text{ dB}$. On long links (e.g., 1000 km with $22.94\text{ dB}$ GSNR), Mode 4 is feasible ($+2.94\text{ dB}$ margin) whereas Mode 8 fails and is blocked ($-1.06\text{ dB}$ deficit).
- **Valid Production Use Case:** Client multiplexing ($2 \times 400\text{GbE} \to 1 \times 800\text{G}$ line) in a muxponder configuration to aggregate two clients onto one wavelength.

### Q7: If single-carrier 800G is blocked over 1000 km, how do we transmit an 800G service using Mode 4?

- **Architecture:** **Inverse Multiplexing (Dual-Carrier Transmission)**. The muxponder splits the 800G client demand into two independent 400G optical line streams.
- **Hardware & Spectrum:**
  - **Transceivers:** Requires **two optical line transceivers** (or a dual-wavelength line card), both running `mode 4` (DP-16QAM @ 66 Gbaud).
  - **Spectrum:** Each carrier occupies $M=6$ ($75.0\text{ GHz}$), consuming a total of $150.0\text{ GHz}$ across two wavelengths ($\lambda_1, \lambda_2$).
  - **Feasibility:** Because Mode 4 requires only $20.0\text{ dB}$ GSNR, both wavelengths operate reliably over the 1000 km link ($22.94\text{ dB}$) with a $+2.94\text{ dB}$ safety margin.
- **Trade-off:** Extends 800G service reach across 1000 km at the cost of consuming two optical transceivers and 150 GHz spectrum (versus 1 transceiver and 112.5 GHz for single-carrier 800G).

### Q8: Does GSNR depend on optical frequency? Can moving from C-band to L-band solve the 800G reach deficit over 1000 km?

- **Will L-Band Help (NO):** Moving to L-band **worsens GSNR by $\approx 1.0\text{ to } 2.0\text{ dB}$**. If Mode 8 is blocked in C-band ($22.94\text{ dB}$ vs $24.0\text{ dB}$ required), in L-band GSNR drops to $\approx 21.0\text{ to } 21.5\text{ dB}$, making it even more blocked.
- **Proportionality (C-band vs. L-band):** **GSNR is proportional to frequency** across this operational window:
  - Higher frequency (C-band $\approx 193.1\text{ THz}$) $\implies$ **Higher GSNR** ($\approx 23\text{ dB}$).
  - Lower frequency (L-band $\approx 188.0\text{ THz}$) $\implies$ **Lower GSNR** ($\approx 21\text{ dB}$).
- **Root Causes:**
  1. **EDFA Noise Figure:** L-band EDFAs require longer erbium fiber coils with lower inversion, raising Noise Figure by $1.5\text{ dB}$ ($6.5 - 7.5\text{ dB}$ vs. $5.0 - 5.5\text{ dB}$ in C-band).
  2. **Fiber Attenuation:** Silica glass reaches its global loss minimum at $1550\text{ nm}$ in C-band ($\approx 0.20\text{ dB/km}$); L-band attenuation rises to $\approx 0.22\text{ dB/km}$ due to silica infrared absorption.
- **Role of L-band:** C-band sits at the optimal peak of the silica transmission curve. Operators deploy L-band to double spectrum capacity when C-band is exhausted, accepting lower reach / GSNR.

### Q9: What happens if we use S-band? Can it improve GSNR over C-band?

- **Performance (MUCH WORSE):** S-band ($1460 - 1530\text{ nm}$, $\approx 196.1 - 205.3\text{ THz}$) degrades GSNR by **$4.0\text{ to } 6.0\text{ dB}$** compared to C-band. On a 1000 km link, GSNR plunges from $22.94\text{ dB}$ (C-band) down to $\approx 17.0 - 18.0\text{ dB}$, blocking not only 800G, but 400G and potentially 200G as well.
- **Physical Causes:**
  1. **Rayleigh Scattering ($\propto 1/\lambda^4$):** Shorter wavelength pushes fiber attenuation up to $\approx 0.26 - 0.30\text{ dB/km}$ (adding $\approx 80\text{ dB}$ of cumulative span loss across 1000 km).
  2. **Amplifier Inefficiency:** Standard EDFAs cannot amplify S-band. Requires Thulium (TDFA) or Raman amplifiers with high Noise Figures ($7.0 - 9.0\text{ dB}$ vs. $5.0\text{ dB}$ in C-band), injecting heavy ASE noise.
  3. **Lower Dispersion $\to$ Higher Nonlinearity (NLI):** Chromatic dispersion drops to $D \approx 11\text{ ps/(nm}\cdot\text{km)}$, causing stronger Four-Wave Mixing and Cross-Phase Modulation.
- **The "Bathtub Curve":** C-band ($1550\text{ nm} / 193.1\text{ THz}$) is the global sweet spot of optical fiber. Moving to higher frequency (S-band) ruins GSNR via Rayleigh scattering; moving to lower frequency (L-band) degrades GSNR via infrared absorption and amplifier noise.
