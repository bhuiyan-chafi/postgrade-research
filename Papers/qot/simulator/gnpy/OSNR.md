# Optical Signal-to-Noise Ratio (OSNR)

## 1. What is OSNR?

**Optical Signal-to-Noise Ratio (OSNR)** is the fundamental metric used to evaluate the signal quality of an optical transmission channel before optoelectronic detection at the receiver.

It quantifies the ratio between the **optical signal power** and the **optical noise power** (predominantly Amplified Spontaneous Emission (ASE) noise from optical amplifiers) measured in a standardized optical reference bandwidth.

---

## 2. Mathematical Definition

### A. Linear and Logarithmic Representation

On a linear scale:
$$\text{OSNR} = \frac{P_{\text{sig}}}{P_{\text{ASE}}(B_{\text{ref}})}$$

On a logarithmic scale ($\text{dB}$):
$$\text{OSNR}_{\text{dB}} = 10 \log_{10}\left(\frac{P_{\text{sig}}}{P_{\text{ASE}}}\right) = P_{\text{sig, dBm}} - P_{\text{ASE, dBm}}$$

### B. Standard Reference Bandwidth ($B_{\text{ref}}$)

By industry convention (ITU-T and IEC standards), optical noise is normalized to a reference resolution bandwidth of **$0.1\text{ nm}$**:

- In the optical C-band (around $\lambda = 1550\text{ nm}$):
  $$\Delta \nu = \frac{c}{\lambda^2} \Delta \lambda \approx \frac{3 \times 10^8\text{ m/s}}{(1550 \times 10^{-9}\text{ m})^2} \times 0.1 \times 10^{-9}\text{ m} \approx 12.48\text{ GHz} \approx 12.5\text{ GHz}$$

> **Note**: Regardless of the actual channel symbol rate or optical filter width, OSNR is standardized to $0.1\text{ nm}$ ($12.5\text{ GHz}$) so that measurements across different transponders and test equipment remain directly comparable.

---

## 3. ASE Noise Generation in Optical Amplifiers (EDFAs)

In long-haul transmission, Erbium-Doped Fiber Amplifiers (EDFAs) periodically boost optical signals to compensate for fiber attenuation. However, spontaneous decay of excited erbium ions adds **Amplified Spontaneous Emission (ASE)** noise.

### A. Single Amplifier Noise Power

For an amplifier with gain $G$ and Noise Figure $NF$, the ASE power generated across both orthogonal polarizations in bandwidth $B_{\text{ref}}$ is:

$$P_{\text{ASE}} = 2 \cdot n_{\text{sp}} \cdot (G - 1) \cdot h \cdot \nu \cdot B_{\text{ref}} = NF \cdot (G - 1) \cdot h \cdot \nu \cdot B_{\text{ref}}$$

Where:

- $h = 6.626 \times 10^{-34} \text{ J}\cdot\text{s}$: Planck's constant.
- $\nu \approx 193.1\text{ THz}$: Optical frequency ($c / \lambda$).
- $n_{\text{sp}}$: Spontaneous emission factor ($n_{\text{sp}} \ge 1$).
- $NF \approx 2 n_{\text{sp}}$: Amplifier Noise Figure on a linear scale (the quantum lower limit is $3\text{ dB}$, practical EDFAs have $NF \approx 4.5 - 6\text{ dB}$).
- The factor $2$ accounts for the two orthogonal polarization modes.

At $1550\text{ nm}$ ($193.1\text{ THz}$) with $B_{\text{ref}} = 0.1\text{ nm}$ ($12.48\text{ GHz}$):
$$h \cdot \nu \cdot B_{\text{ref}} \approx 1.6 \times 10^{-6}\text{ mW} \approx -58\text{ dBm}$$

---

## 4. Multi-Span Link Accumulation (Cascaded Amplifiers)

In a multi-span optical path, noise from successive amplifiers accumulates linearly.

### A. General Formula

For a link with $N$ cascaded amplifiers, the total OSNR is the reciprocal sum of each individual stage's OSNR:

$$\frac{1}{\text{OSNR}_{\text{total}}} = \sum_{i=1}^{N} \frac{1}{\text{OSNR}_i}$$

### B. Homogeneous Multi-Span Link

Assuming $N$ identical spans where each amplifier perfectly compensates for the span loss ($G = L_{\text{span}}$), with constant launch power $P_{\text{launch}}$ and identical noise figure $NF$:

$$\text{OSNR}_{\text{total, linear}} = \frac{P_{\text{launch}}}{N \cdot P_{\text{ASE, single}}} = \frac{P_{\text{launch}}}{N \cdot NF \cdot (G - 1) \cdot h \nu B_{\text{ref}}}$$

In decibels:
$$\text{OSNR}_{\text{total, dB}} \approx P_{\text{launch, dBm}} - L_{\text{span, dB}} - NF_{\text{dB}} - 10\log_{10}(N) + 58\text{ dB}$$

> **Key Rule of Thumb**: Doubling the transmission distance (doubling span count $N$) reduces the link OSNR by **$3\text{ dB}$**.

---

## 5. OSNR Measurement Techniques

### 1. Out-of-Band / Interpolation Method (IEC 61280-2-9)

- **Concept**: An Optical Spectrum Analyzer (OSA) measures the signal peak and the noise floor in the spectral valleys between adjacent channels, then interpolates the noise under the signal.
- **Limitation**: In modern ROADM-based networks with narrow channel spacing (e.g., $50\text{ GHz}$ or flex-grid) and cascaded optical filters, the noise floor is filtered out between channels, rendering standard interpolation inaccurate.

### 2. In-Band OSNR Methods

- **Polarization Nulling / Extinction**: Exploits the fact that the optical signal is fully polarized, whereas ASE noise is completely unpolarized.
- **Coherent Receiver DSP Estimation**: Modern coherent transceivers directly estimate OSNR/SNR inside their digital signal processing (DSP) application-specific integrated circuits (ASICs) from the received constellation cloud.

---

## 6. Relationship: OSNR vs. Electrical SNR & BER

A coherent receiver translates optical field variations into electrical signals. For a dual-polarization coherent signal:

$$\text{SNR}_{\text{elec}} = \text{OSNR} \cdot \frac{2 \cdot B_{\text{ref}}}{R_s}$$

Where:

- $R_s$: Channel symbol rate (Baud rate).
- $B_{\text{ref}} = 12.48\text{ GHz}$ ($0.1\text{ nm}$).
- Factor $2$: Dual-polarization reception.

### OSNR Sensitivity & Modulation Formats

Higher-order modulation formats transmit more bits per symbol but require higher OSNR thresholds to achieve an acceptable Bit Error Rate (BER) before Forward Error Correction (FEC):

| Modulation Format | Bits / Symbol (DP) | Spectral Efficiency (b/s/Hz) | Typical Min. OSNR Requirement (dB @ 0.1nm) |
| :---------------- | :----------------- | :--------------------------- | :----------------------------------------- |
| **DP-BPSK**       | 2                  | ~1.5 - 2                     | ~7 - 9 dB                                  |
| **DP-QPSK**       | 4                  | ~3 - 4                       | ~13 - 15 dB                                |
| **DP-16QAM**      | 8                  | ~6 - 7                       | ~19 - 21 dB                                |
| **DP-64QAM**      | 12                 | ~9 - 10                      | ~26 - 28 dB                                |

---

## 7. Beyond OSNR: Non-Linear Interference (NLI)

While OSNR accounts for linear amplifier noise (ASE), signals traveling through optical fibers at high power experience phase and amplitude distortions known as **Non-Linear Interference (NLI)**.

### A. The Optical Kerr Effect

In silica fibers, the refractive index increases slightly with optical intensity:
$$n(I) = n_0 + n_2 \cdot I = n_0 + n_2 \left(\frac{P}{A_{\text{eff}}}\right)$$

This intensity dependence introduces a non-linear phase shift:
$$\phi_{\text{NL}}(t) = \gamma \cdot P(t) \cdot L_{\text{eff}}$$
Where:

- $\gamma = \frac{2\pi n_2}{\lambda A_{\text{eff}}}$: Non-linear coefficient of the fiber ($\approx 1.2 - 1.4\text{ W}^{-1}\text{km}^{-1}$ for Standard Single-Mode Fiber - SSMF).
- $L_{\text{eff}} = \frac{1 - e^{-\alpha L}}{\alpha}$: Effective non-linear length (accounting for fiber attenuation $\alpha$).

---

### B. Core Non-Linear Mechanisms

#### 1. Self-Phase Modulation (SPM) — _Intra-Channel_

- **Mechanism**: The intensity variations within a single channel modulate its own carrier phase.
- **Physical Effect**:
  - The leading edge of an optical pulse experiences a frequency downshift (red shift), while the trailing edge experiences a frequency upshift (blue shift).
  - This generates **frequency chirping** and spectral broadening.
- **Interaction with Dispersion**: In the presence of Chromatic Dispersion (CD), SPM causes severe pulse distortion or compression. In modern coherent DSP, digital back-propagation (DBP) can partially compensate for deterministic SPM.

#### 2. Cross-Phase Modulation (XPM) — _Inter-Channel_

- **Mechanism**: Power fluctuations in neighboring WDM channels modulate the refractive index seen by the target channel, altering its phase.
- **Strength**: For co-polarized channels, the non-linear phase shift induced by a neighboring channel is **twice** as strong as SPM ($2\gamma$).
- **Walk-Off Effect**: Because different WDM channels travel at different group velocities due to chromatic dispersion ($D$), pulses slide past each other ("walk-off"). Higher chromatic dispersion increases the walk-off speed, which effectively averages out and **reduces** the impact of XPM.

#### 3. Four-Wave Mixing (FWM) — _Inter-Channel Parametric Mixing_

- **Mechanism**: Non-linear interaction between three optical frequencies ($f_i, f_j, f_k$) generates a fourth mixing tone ("ghost tone") at:
  $$f_{\text{new}} = f_i + f_j - f_k$$
- **Impact**: If $f_{\text{new}}$ falls on an existing WDM channel slot, it causes severe in-band coherent crosstalk that cannot easily be separated from the signal.
- **Phase-Matching Condition**: FWM efficiency depends heavily on the phase-matching condition:
  - In low-dispersion fiber (e.g., dispersion-shifted fiber near $1550\text{ nm}$), phase matching is easily satisfied $\rightarrow$ **severe FWM degradation**.
  - In standard fiber with high chromatic dispersion (e.g., SSMF, $D \approx 17\text{ ps/(nm}\cdot\text{km)}$), phase mismatch strongly **suppresses** FWM generation.

---

### C. The Gaussian Noise (GN) Model in GNPy

In modern high-speed coherent transmission over dispersive fiber, the superposition of thousands of dispersed SPM, XPM, and FWM non-linear interactions across the WDM spectrum converges (by the Central Limit Theorem) to behave statistically like an **additive Gaussian noise field**.

- GNPy calculates the non-linear noise power using the GN/EGN model:
  $$P_{\text{NLI}} \approx \eta \cdot P_{\text{sig}}^3$$
  Where $\eta$ ($\text{W}^{-2}$) is the non-linear interference efficiency coefficient, integrated over the channel frequencies and span parameters.

---

## 8. OSNR vs. GSNR in GNPy

Because OSNR only measures linear noise from EDFAs, GNPy uses **Generalized SNR (GSNR)** as the true metric for Quality of Transmission (QoT):

$$\frac{1}{\text{GSNR}} = \frac{1}{\text{OSNR}} + \frac{1}{\text{SNR}_{\text{NLI}}} = \frac{P_{\text{ASE}}}{P_{\text{sig}}} + \frac{P_{\text{NLI}}}{P_{\text{sig}}}$$

| Feature                   | OSNR                                                  | GSNR (Generalized SNR)                                                                      |
| :------------------------ | :---------------------------------------------------- | :------------------------------------------------------------------------------------------ |
| **Noise Sources Modeled** | ASE noise only (linear noise from EDFAs)              | ASE noise + Non-Linear Interference (NLI: SPM, XPM, FWM)                                    |
| **Formula**               | $\text{OSNR} = \frac{P_{\text{sig}}}{P_{\text{ASE}}}$ | $\text{GSNR} = \left(\frac{1}{\text{OSNR}} + \frac{1}{\text{SNR}_{\text{NLI}}}\right)^{-1}$ |
| **Behavior with Power**   | Monotonically increases with launch power             | Exhibits an optimum power peak ($P_{\text{opt}}$)                                           |
| **Usage in GNPy**         | Baseline metric for amplifier chain performance       | Primary metric for end-to-end quality of transmission (QoT) estimation                      |

---

## Related Documents

- [Back to SNR Fundamentals](./SNR.md)
