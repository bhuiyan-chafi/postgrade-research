# About

Here is the complete, end-to-end mathematical and code trace of the 800.0 Gbps (`pop-london` -> `pop-paris`) QoT calculation, deriving every single number reported in the physical simulation output under true ITU-T flex-grid worst-case C-band loading (112.5 GHz spacing, 33 channels).
──────

## Stage 1: Topology Translation & Span Division (qot.py)

In `translate_path_to_gnpy_topology()`, the 3-hop physical path (`pop-london` -> `london` -> `paris` -> `pop-paris`) has:

• **Hop 1** (`pop-london` -> `london`, 0.0 km): Connected directly (`app/qot.py:173-176`).  
• **Hop 2** (`london` -> `paris`, 626.0 km): Divided using `span_target_length = 62.6 km` (`app/qot.py:179-182`):

```text
n_spans   = round(626.0 / 62.6) = 10 spans
span_len  = 626.0 / 10          = 62.60 km (62,600 m per span)
span_loss = (62.60 * 0.20) + 0.50 (con_in) + 0.50 (con_out)
          = 12.52 + 1.00
          = 13.52 dB per span
```

• Because `span_loss = 13.52 dB <= 16.0 dB`, `resolve_edfa_variety()` selects `std_low_gain` (`gain_min = 8 dB`, `gain_flatmax = 16 dB`, `nf_min = 6.5 dB`, `nf_max = 11.0 dB`) for all 9 in-line EDFAs (`n_spans - 1 = 9`).  
• Next, `add_missing_elements_in_network()` inserts:

  1. 1 Booster EDFA after `Roadm(london)`: `Edfa_booster_london_to_Fiber_london_paris_span1`
  2. 1 Preamp EDFA before `Roadm(paris)`: `Edfa_preamp_paris_from_Fiber_london_paris_span10`
• **Total Physical Elements Traversed (25 elements):**
  1 (Tx pop-london) + 1 (Roadm london) + 1 (Booster EDFA)

+ 10 (SSMF Fiber Spans) + 9 (In-Line EDFAs)
+ 1 (Preamp EDFA) + 1 (Roadm paris) + 1 (Rx pop-paris) = **25 elements**

──────

## Stage 2: Inverse Mode Candidate Selection & Flex-Grid Slots (M = 9)

1. **Candidate Filtering:** In `app/qot.py:346-378`, all modes in `vendorA_trx-type1` with `bit_rate <= 800e9` are evaluated. Inside `propagate_and_optimize_mode()`, GNPy sorts candidate modes in descending order of bit rate (evaluating 800 Gbps mode 6 first).
2. **Mode 6 Parameters** (`gnpy/test/eqpt_config.json:401-410`):
   • Modulation: DP-32QAM (5 bits/symbol/polarization * 2 polarizations = 10 bits/symbol)  
   • Baud rate: $R_s = 96.0\text{e}9\text{ Bd}$ ($96.0\text{ Gbaud}$)  
   • Net Bit rate: $R_b = 800.0\text{e}9\text{ bps}$ ($800.0\text{ Gbps}$)  
   • Pulse roll-off factor: $\beta = 0.15$  
   • Minimum required back-to-back OSNR (in 0.1 nm / 12.5 GHz): $\text{OSNR}_\text{min} = 22.0\text{ dB}$  
   • Transmitter OSNR: $\text{tx\_osnr} = 40.0\text{ dB}$  
   • Minimum Mode Spacing: $\text{min\_spacing} = 112.5\text{e}9\text{ Hz}$ ($112.5\text{ GHz}$)  

3. **Required ITU-T Flex-Grid Slots ($M = 9$, 112.5 GHz)** (`app/qot.py:74-92`, `478-481`):
   Signal Optical Bandwidth:
   $$B_\text{opt} = R_s \times (1 + \beta) = 96.0\text{ GHz} \times (1 + 0.15) = 110.40\text{ GHz}$$

   Number of 12.5 GHz Flex-Grid Slots ($M$):
   $$M = \lceil B_\text{opt} / 12.5\text{ GHz} \rceil = \lceil 110.40 / 12.5 \rceil = \lceil 8.832 \rceil = 9\text{ slots}$$

   Total Allocated Channel Width:
   $$W_\text{total} = M \times 12.5\text{ GHz} = 9 \times 12.5\text{ GHz} = 112.50\text{ GHz}$$

──────

## Stage 3: WDM Comb Generation for mode 6 Propagation (112.5 GHz Spacing, 33 Channels)

In `app/qot.py:414-420`, the propagation channel spacing is dynamically computed via `calculate_mode_spacing(cand_mode)`:
$$\text{spacing} = \max(\text{min\_commercial\_spacing}, M \times \text{slot\_granularity}, \text{min\_spacing}) = \max(50\text{ GHz}, 112.5\text{ GHz}, 112.5\text{ GHz}) = 112.50\text{ GHz}$$

To evaluate the true **worst-case End-of-Life (EOL) full-load condition**, GNPy populates the entire C-band (`BAND_LIMITS["C"]`: $f_\text{min} = 191.3\text{ THz}$, $f_\text{max} = 195.1\text{ THz}$) with co-propagating 112.5 GHz channels:

1. **Initial Grid Generation (`gnpy/core/utils.py:automatic_nch`):**
   $$N_\text{ch,raw} = \text{automatic\_nch}(191.3\text{e}12, 195.1\text{e}12, 112.5\text{e}9) = \lfloor (195.1\text{e}12 - 191.3\text{e}12) // 112.5\text{e}9 \rfloor + 1 = 34\text{ channels}$$
   generating frequencies $f_i = 191.3\text{ THz} + i \times 0.1125\text{ THz}$ ($i = 0 \dots 33$).

2. **In-Band Filtering (`gnpy/topology/request.py:filter_si`):**  
   The boundary check requires $(f_i - \text{spacing}/2 \ge f_\text{min})$ and $(f_i + \text{spacing}/2 \le f_\text{max})$.  
   The first carrier at $191.3000\text{ THz}$ has slot lower bound $191.3000 - 0.05625 = 191.24375\text{ THz} < 191.3\text{ THz}$, so it is filtered out.  
   The remaining transmission comb contains **exactly 33 WDM channels** ($k = 0 \dots 32$):
   • $k = 0$: $f_0 = 191.4125\text{ THz}$  
   • $k = 1$: $f_1 = 191.5250\text{ THz}$  
   • ...  
   • $k = 30$: $f_{30} = 194.7875\text{ THz}$ (**Worst-case GSNR channel**)  
   • $k = 31$: $f_{31} = 194.9000\text{ THz}$  
   • $k = 32$: $f_{32} = 195.0125\text{ THz}$ (**Worst-case OSNR channel**)  

• Reference per-channel launch power: $P_\text{ref} = 0.0\text{ dBm}$ ($1.0\text{ mW}$, `app/qot.py:337`).

> [!NOTE]
> **Comparison with early 150 GHz test grid:**  
> An early development run statically tested a 150 GHz grid (25 channels). Using the true flex-grid granularity of 112.5 GHz packs 33 channels into the C-band. The tighter spacing increases nonlinear cross-channel interference, representing the true physical worst-case scenario.

──────

## Stage 4: Amplifier Gain, Launch Power (dp), and Noise Figure (NF) Design

During `design_network()`, GNPy configures all 11 EDFAs (1 Booster + 9 In-Line + 1 Preamp) using the standard "Span" rules (`power_mode = true`, `span_loss_ref = 20.0 dB`, `power_slope = 0.3`, `delta_power_range_db = [-2, 3, 0.5]`):

#### 1. Per-Span Power Offset (dp) & EDFA Gains (G)

For each of the 10 fiber spans ($L_\text{span} = 13.52\text{ dB}$), `target_power()` computes:
$$dp = \text{round\_to\_0.5}((13.52 - 20.0) \times 0.3) = \text{round\_to\_0.5}(-1.944) = -2.0\text{ dB}$$

Every fiber span is launched at:
$$P_\text{tx,span} = 0.0\text{ dBm} + (-2.0\text{ dB}) = -2.00\text{ dBm} \quad (0.6310\text{ mW per channel})$$

• **Booster EDFA (`std_low_gain`):**
  • Input per channel from `Roadm(london)`: $P_\text{in,ch} = -20.00\text{ dBm}$ (`prev_dp = -20.0 dB`)  
  • Target output per channel into Span 1: $P_\text{out,ch} = -2.00\text{ dBm}$ (`dp = -2.0 dB`)  
  • Gain: $G_\text{booster} = 0 + (-2.0) - (-20.0) = \mathbf{18.00\text{ dB}}$ (allowed because $\text{gain\_flatmax} + \text{target\_extended\_gain} = 16.0 + 2.5 = 18.5\text{ dB} \ge 18.0\text{ dB}$).

• **9 In-Line EDFAs (`std_low_gain`, Spans 1–9):**
  • Input per channel after 13.52 dB span loss: $P_\text{in,ch} = -2.00 - 13.52 = -15.52\text{ dBm}$  
  • Target output per channel into next span: $P_\text{out,ch} = -2.00\text{ dBm}$  
  • Gain: $G_\text{inline} = 13.52 + (-2.0) - (-2.0) = \mathbf{13.52\text{ dB}}$.

• **Preamp EDFA (`std_low_gain`, after Span 10 before `Roadm(paris)`):**
  • Because its next node is a Roadm, `target_power()` sets target $dp = 0.0\text{ dB}$.  
  • Gain: $G_\text{preamp} = 13.52 + 0.0 - (-2.0) = \mathbf{15.52\text{ dB}}$ (amplifying from $-15.52\text{ dBm}$ up to $0.00\text{ dBm}$ per channel entering `Roadm(paris)`).

#### 2. Two-Stage Variable-Gain EDFA Noise Figure (NF) Calculation

In `gnpy/tools/json_io.py`, `std_low_gain` (`gain_min = 8`, `gain_flatmax = 16`, `nf_min = 6.5`, `nf_max = 11.0`) is modeled as a 2-stage variable-gain amplifier:
• $nf_1 = 6.2916\text{ dB}$, $nf_2 = 6.5916\text{ dB}$, $\Delta p = 2.6157\text{ dB}$  
• At any operating gain $G$, `Edfa._nf()` computes:
  $$dg  = \max(\text{gain\_flatmax} - G, 0)$$
  $$g_{1a} = G - \Delta p - dg$$
  $$\text{NF} = 10 \log_{10}\left( 10^{nf_1 / 10} + \frac{10^{nf_2 / 10}}{10^{g_{1a} / 10}} \right)$$

Substituting our three operating gains gives the exact Noise Figures used in propagation:

1. **Booster EDFA ($G = 18.00\text{ dB}$):**
   $$dg = \max(16.0 - 18.0, 0) = 0.0\text{ dB}$$
   $$g_{1a} = 18.00 - 2.6157 - 0.0 = 15.3843\text{ dB}$$
   $$\text{NF}_\text{booster} = 10 \log_{10}(4.25757 + 4.56205 / 34.5484) = \mathbf{6.4243\text{ dB}}$$

2. **Each of the 9 In-Line EDFAs ($G = 13.52\text{ dB}$):**
   $$dg = \max(16.0 - 13.52, 0) = 2.48\text{ dB}$$
   $$g_{1a} = 13.52 - 2.6157 - 2.48 = 8.4243\text{ dB}$$
   $$\text{NF}_\text{inline} = 10 \log_{10}(4.25757 + 4.56205 / 6.95711) = \mathbf{6.9137\text{ dB}}$$

3. **Preamp EDFA ($G = 15.52\text{ dB}$):**
   $$dg = \max(16.0 - 15.52, 0) = 0.48\text{ dB}$$
   $$g_{1a} = 15.52 - 2.6157 - 0.48 = 12.4243\text{ dB}$$
   $$\text{NF}_\text{preamp} = 10 \log_{10}(4.25757 + 4.56205 / 17.4755) = \mathbf{6.5500\text{ dB}}$$

──────

## Stage 5: Linear ASE Noise Accumulation (OSNR = 24.23 dB)

At each EDFA, `Edfa.noise_profile()` generates input-referred Amplified Spontaneous Emission (ASE) noise power over the signal baud rate $R_s = 96.0\text{e}9\text{ Hz}$:
$$P_\text{ASE,in}(k) = h \cdot R_s \cdot f_k \cdot 10^{\text{NF} / 10}$$
where Planck's constant $h = 6.62607015\times 10^{-34}\text{ J}\cdot\text{s}$.

Because every span loss is compensated by the next amplifier's gain, the inverse linear line ASE noise is summed across all 11 amplifiers:
$$\frac{1}{\text{SNR}_\text{ASE,line}(f_k)} = \sum_{i=1}^{11} \frac{h \cdot R_s \cdot f_k \cdot 10^{\text{NF}_i / 10}}{P_{\text{in,ch},i}}$$

Let's compute each term at the worst-case OSNR channel ($k = 32$ at $f_{32} = 195.0125\text{ THz}$, where $h \cdot R_s \cdot f_{32} = 1.24048\times 10^{-8}\text{ W} = -49.0641\text{ dBm}$):

1. **Booster EDFA (1 amplifier):**
   • $P_\text{in,ch} = -20.00\text{ dBm}$ ($1.0000\times 10^{-5}\text{ W}$), $\text{NF} = 6.4243\text{ dB}$ ($4.38962$ linear)  
   • $P_\text{ASE,in} / P_\text{in,ch} = (1.24048\times 10^{-8} \times 4.38962) / 1.0000\times 10^{-5} = \mathbf{0.0054453}$ ($\text{SNR}_\text{ASE,booster} = 22.6398\text{ dB}$)

2. **9 In-Line EDFAs + 1 Preamp EDFA (10 amplifiers):**
   • Together, the 9 in-line EDFAs ($\text{NF} = 6.9137\text{ dB}$, $P_\text{in,ch} = -15.52\text{ dBm}$) and 1 Preamp EDFA contribute **$0.0215570$** to $1 / \text{SNR}_\text{ASE,line}$.

3. **Total Line raw_osnr_ase (before ROADM/Tx penalties):**
   • **In Signal Bandwidth ($R_s = 96.0\text{ GHz}$):**
     $$\text{raw\_osnr\_ase} (\text{at } f_{32} = 195.0125\text{ THz}) = -10 \log_{10}(0.0054453 + 0.0215570) = \mathbf{15.6863\text{ dB}}$$
     $$\text{raw\_osnr\_ase} (\text{at } f_{30} = 194.7875\text{ THz}) = \mathbf{15.6912\text{ dB}}$$

   • **Converted to 0.1 nm / 12.5 GHz Reference Bandwidth:**
     $$10 \log_{10}\left(\frac{96.0\text{ GHz}}{12.5\text{ GHz}}\right) = \mathbf{+8.8536\text{ dB}}$$
     $$\text{raw\_osnr\_ase\_01nm} (\text{at } f_{32}) = 15.6863 + 8.8536 = \mathbf{24.5399\text{ dB}}$$
     $$\text{raw\_osnr\_ase\_01nm} (\text{at } f_{30}) = 15.6912 + 8.8536 = \mathbf{24.5448\text{ dB}}$$

──────

## Stage 6: Nonlinear Interference (NLI) Across 10 Spans (33 Channels)

In each of the 10 SSMF spans, GNPy's `NliSolver` computes the Kerr nonlinear interference power $P_\text{NLI}$ (Self-Channel Interference SCI + Cross-Channel Interference XCI) using the Generalized Gaussian Noise (GGN) model with:
• Nonlinear refractive index $n_2 = 2.6\times 10^{-20}\text{ m}^2/\text{W}$, effective area $A_\text{eff} = 83\times 10^{-12}\text{ m}^2 \implies$ nonlinear coefficient $\gamma = 1.27\text{ W}^{-1}\text{km}^{-1}$  
• Launch power into fiber core (after 0.5 dB input connector loss): $P_\text{fiber,in} = -2.00 - 0.50 = -2.50\text{ dBm}$ ($0.5623\text{ mW}$)  

Summing $P_\text{NLI}$ across all 10 spans yields at the worst-case GSNR channel ($k = 30$, $f_{30} = 194.7875\text{ THz}$):
$$\text{raw\_osnr\_nli} (\text{in 96 GHz signal BW, at } f_{30}) = \mathbf{33.5646\text{ dB}}$$

Combining `raw_osnr_ase` and `raw_osnr_nli` via inverse linear addition:
• **`raw_snr` (in 96 GHz signal BW, at $f_{30}$):**
  $$\text{raw\_snr} = -10 \log_{10}\left( 10^{-15.6912 / 10} + 10^{-33.5646 / 10} \right)$$
  $$= -10 \log_{10}(0.0269701 + 0.0004401) = -10 \log_{10}(0.0274102) = \mathbf{15.6209\text{ dB}}$$

• **`raw_snr_01nm` (in 0.1 nm / 12.5 GHz ref BW, at $f_{30}$):**
  $$\text{raw\_snr\_01nm} = 15.6209 + 8.8536 = \mathbf{24.4745\text{ dB}}$$

> [!NOTE]
> **Why Channel 30 is Worst-Case GSNR while Channel 32 is Worst-Case OSNR:**  
>
> + **Channel 32 ($195.0125\text{ THz}$)** sits at the outer edge of the comb: it suffers the highest photon energy $h \cdot f$ and Raman tilt (worst OSNR), but has neighbors on only one side, reducing its NLI (`raw_osnr_nli = 34.25 dB`).
> + **Channel 30 ($194.7875\text{ THz}$)** is an inner channel with full two-sided Cross-Channel Interference from tight 112.5 GHz packing (`raw_osnr_nli = 33.56 dB`). When added to its high ASE noise, its total GSNR is the lowest across the entire spectrum.

──────

## Stage 7: Terminal Transceiver & ROADM Add/Drop Penalties (GSNR = 24.17 dB, OSNR = 24.23 dB)

When the optical signal reaches the destination transceiver (`pop-paris`), `propagate()` in `gnpy/topology/request.py:503-505` calls `Transceiver.update_snr()` to include terminal noise sources (referenced to 0.1 nm / 12.5 GHz):

1. Transmitter $\text{tx\_osnr} = 40.0\text{ dB}$ (at `pop-london`, `eqpt_config.json:407`)
2. ROADM add/drop penalty $\text{add\_drop\_osnr} = 38.0\text{ dB}$ (from terminal ROADMs, `eqpt_config.json:230`)

`update_snr()` sums these penalties in linear inverse units:
$$\frac{1}{\text{SNR}_\text{added}} = 10^{-40.0 / 10} + 10^{-38.0 / 10} = 0.00010000 + 0.00015849 = \mathbf{0.00025849} \quad (\text{snr\_added} = 35.8755\text{ dB})$$

Then GNPy combines $\text{SNR}_\text{added}$ with the propagated line metrics:

1. **Final OSNR (0.1 nm) [at worst channel $k = 32$, $f_{32} = 195.0125\text{ THz}$]:**
   $$\text{osnr\_ase\_01nm} = -10 \log_{10}\left( 10^{-24.539948 / 10} + 0.00025849 \right)$$
   $$= -10 \log_{10}(0.00351565 + 0.00025849) = -10 \log_{10}(0.00377414) = \mathbf{24.2318\text{ dB}} \implies \mathbf{24.23\text{ dB}}$$

2. **Final GSNR (0.1 nm) [at worst channel $k = 30$, $f_{30} = 194.7875\text{ THz}$]:**
   $$\text{snr\_01nm} = -10 \log_{10}\left( 10^{-24.474547 / 10} + 0.00025849 \right)$$
   $$= -10 \log_{10}(0.00356903 + 0.00025849) = -10 \log_{10}(0.00382752) = \mathbf{24.1709\text{ dB}} \implies \mathbf{24.17\text{ dB}}$$

──────

## Stage 8: Feasibility Check & SNR Margin (Margin = +0.17 dB)

In `app/qot.py:496-499` (and inside GNPy's `propagate_and_optimize_mode()`):

1. **Mode Minimum Required OSNR ($\text{OSNR}_\text{min}$ in mode 6):** $22.00\text{ dB}$ (`eqpt_config.json:404`)  
2. **System Margin ($\text{sys\_margins}$ in "SI"):** $2.00\text{ dB}$ (`eqpt_config.json:333`)  
3. **Required GSNR Threshold:**
   $$\text{Required\_Threshold} = \text{OSNR}_\text{min} + \text{sys\_margins} = 22.00\text{ dB} + 2.00\text{ dB} = \mathbf{24.00\text{ dB}}$$

4. **SNR Margin & Feasibility Decision:**
   $$\text{SNR\_Margin} = \text{Final\_GSNR\_01nm} - \text{Required\_Threshold} = 24.1709\text{ dB} - 24.0000\text{ dB} = \mathbf{+0.1709\text{ dB}} \implies \mathbf{+0.17\text{ dB}}$$
   $$\text{Is\_Feasible} = (24.1709\text{ dB} \ge 24.0000\text{ dB}) \implies \mathbf{YES\ (FEASIBLE)}$$

──────

## Stage 9: Fiber Impairments (CD, PMD, and Latency)

Across the 10 spans of 62.60 km SSMF fiber ($L_\text{total} = 626.0\text{ km} = 626,000\text{ m}$), `Fiber.propagate()` accumulates:

#### 1. Chromatic Dispersion (CD = 10454.2 ps/nm)

• From `eqpt_config.json:186`: $D = 1.67\times 10^{-5}\text{ s}/\text{m}^2$ ($16.7\text{ ps}/(\text{nm}\cdot\text{km})$).  
• Accumulated linearly across 10 spans (`elements.py:179, 1103, 1126`):
  $$\text{CD}_\text{total} = D \times L_\text{total} \times 10^3 = 1.67\times 10^{-5} \times 626,000 \times 1000 = \mathbf{10454.20\text{ ps/nm}}$$

#### 2. Polarization Mode Dispersion (PMD = 1.00 ps)

• From `eqpt_config.json:188`: $\text{pmd\_coef} = 1.265\times 10^{-15}\text{ s}/\sqrt{\text{m}}$ ($0.04\text{ ps}/\sqrt{\text{km}}$).  
• Per-span PMD: $\text{PMD}_\text{span} = 1.265\times 10^{-15} \times \sqrt{62,600} = 0.316503\text{ ps}$.  
• Accumulated via Root-Sum-Square across 10 spans (`elements.py:184, 1127`):
  $$\text{PMD}_\text{total} = \sqrt{10 \times \text{PMD}_\text{span}^2} = 1.265\times 10^{-15} \times \sqrt{626,000} \times 10^{12} = \mathbf{1.00087\text{ ps}} \implies \mathbf{1.00\text{ ps}}$$

#### 3. Propagation Latency (Latency = 3.065 ms)

• Core refractive index $n_1 = 1.468$, speed of light in vacuum $c = 299,792,458\text{ m/s}$.  
• Speed of light in SSMF fiber:
  $$v_\text{fiber} = \frac{c}{n_1} = \frac{299,792,458}{1.468} = 204,218,295.64\text{ m/s}$$
• Accumulated linearly across 10 spans ($L_\text{total} = 626,000\text{ m}$):
  $$\text{Latency}_\text{total} = \frac{L_\text{total}}{v_\text{fiber}} \times 1000 = \frac{626,000}{204,218,295.64} \times 1000 = \mathbf{3.06535\text{ ms}} \implies \mathbf{3.065\text{ ms}}$$
