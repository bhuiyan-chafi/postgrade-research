# Q&A: Performance Analyses of Band Allocation Orders in Multi-Band Optical Networks

### Q1: Why is Generalized Signal-to-Noise Ratio (GSNR) heterogeneous across different optical bands?

**Answer:**
GSNR heterogeneity across different bands (U, L, C, S1, S2) is primarily driven by two physical factors:

1. **Stimulated Raman Scattering (SRS):** This is the most dominant nonlinear effect in multi-band transmission. SRS causes power to be dynamically transferred from high-frequency bands (e.g., S-band, C-band) to low-frequency bands (e.g., L-band, U-band). This results in a power penalty (lower GSNR) for higher frequencies and an artificial power boost (higher GSNR) for lower frequencies.
2. **Band-Dependent Hardware Constraints:**
   - **Fiber Attenuation:** Loss varies across the spectrum. While the C-band has the lowest intrinsic loss, the S-band suffers from higher Rayleigh scattering and the U-band from infrared absorption.
   - **Amplifier Noise Figure (NF):** Different spectrum segments require different amplifier technologies (EDFA for C/L, TDFA for S, PDFA for U). Amplifiers for the outer bands generally have higher noise figures (e.g., 6.5 dB for U/S bands vs 4.5 dB for C-band), injecting higher levels of Amplified Spontaneous Emission (ASE) noise into the signal.

### Q2: Why does the optimal band allocation order depend on the stage of modulation format selection? Why not on GSNR, requested bitrate, or distance?

**Answer:**
The optimal band allocation order is fundamentally dictated by the resource allocation algorithm's logic—specifically, _when_ the algorithm looks at GSNR. A static band allocation order is a network-wide heuristic applied to all demands, so the "best" order depends on how the algorithm searches through available spectrum:

1. **When Modulation Selection is Deferred (e.g., RBWMA, BWRMA):**
   These algorithms pick a wavelength based _strictly_ on the band allocation order, and only check GSNR _after_ the wavelength is locked in. If you prioritize **High-GSNR bands first** (e.g., L-U-C-S1-S2), the algorithm blindly selects premium spectrum. This ensures that when the algorithm finally checks GSNR, it can successfully assign a higher-order modulation format, maximizing capacity.

2. **When Modulation Selection is Prioritized (e.g., RMBWA, MBWRA):**
   These algorithms explicitly evaluate GSNR across _all_ available wavelengths first and actively select the one supporting the highest modulation format. If you feed it High-GSNR bands first, the algorithm will waste premium spectrum on short-distance or low-bitrate demands that didn't actually need it. By prioritizing **Low-GSNR bands first** (e.g., S2-S1-C-U-L), you force the algorithm to use the lowest-quality spectrum that is _still good enough_ for the demand. This minimizes "GSNR margin waste" and saves the premium high-GSNR spectrum for the long-distance connections that truly need it.

**Why not bitrate or distance?**
While distance and bitrate dictate the _required_ GSNR for an individual connection, the band allocation order is applied universally across the whole network. Therefore, the optimal static order is optimized for the algorithm's internal search behavior, rather than the parameters of a single specific path.

### Q3: Regarding the statement "when modulation format is prioritized, allocating low-GSNR bands first achieves better performance." Which modulation format does the algorithm select? And which modulation format fits better in which band?

**Answer:**
**1. Which modulation format is selected?**
You are absolutely correct that baud-rate (symbol rate) and modulation format (bits/symbol) are theoretically distinct variables. However, in the context of this specific paper (Section 2, paragraph 2), the system operates on a fixed WDM grid: **all channels are locked at a constant 64 Gbaud symbol rate**.
Because the baud-rate is fixed across the network, the algorithm only has to choose the modulation format (ranging from PM-BPSK up to PM-256QAM, as shown in Table 1).
The algorithm evaluates the physical lightpath, calculates the _Measured GSNR_, and then selects the **highest-order modulation format whose _Required GSNR_ threshold is less than or equal to the Measured GSNR.**

**2. Which format fits better in which band?**
First, a quick correction based on the paper's findings (Figure 1): Due to the massive SRS power transfer, the L-band and U-band actually become the **high-GSNR bands**, while the S1 and S2 bands are the **low-GSNR bands** in this scenario.

Here is how formats map to bands:

- **High-Order Formats (e.g., PM-256QAM, PM-128QAM):** These require very high GSNR (e.g., > 23 dB to 26 dB). They "fit better" in the **high-GSNR bands (L, U, C)**. If a path is long, these formats can _only_ survive in the premium L or U bands.
- **Low-Order Formats (e.g., PM-QPSK, PM-8QAM):** These are highly robust and have low GSNR thresholds (e.g., 8 dB to 12 dB). They can easily survive in the **low-GSNR bands (S1, S2)**.

**The Strategic Logic:**
When the algorithm prioritizes low-GSNR bands first (S2 $\to$ S1 $\to$ C $\to$ U $\to$ L), it checks: _"Can this demand achieve the highest possible modulation format using the worst spectrum (S2)?"_
If the demand is a very short-distance hop (meaning its measured GSNR is naturally high despite being in a bad band), it might still achieve PM-256QAM in the S2-band. The algorithm assigns it to the S2-band, thereby "saving" the premium L-band spectrum. Later, when a demanding long-haul connection arrives that desperately needs the L-band's extra GSNR boost to avoid falling back to QPSK, that premium L-band spectrum is still available.

### Q4: The author states: "Existing studies rely on predefined decision priorities on routing, band-allocation, wavelength assignment and modulation format selection. But other resource allocation sequence has not been systematically investigated." What are these "other sequences," and shouldn't these attributes be evaluated concurrently rather than sequentially (e.g., choosing a band based on available modulation formats)?

**Answer:**
You have precisely identified the core problem in traditional optical network algorithms, which this paper attempts to solve!

**1. What is the traditional sequence vs. "other" sequences?**

- **Traditional Sequence (e.g., RBWMA):** $Routing \to Band \to Wavelength \to Modulation$.
  Historically, algorithms find a physical path first, then blindly pick a band (like C-band, because it's standard), pick the first available wavelength, and _finally_, as an afterthought, calculate the GSNR to assign whatever modulation format happens to survive.
- **"Other Sequences" (e.g., RMBWA, MBWRA):** The authors are investigating what happens when you **reorder** these priorities—specifically, moving Modulation Format selection to the front of the queue: $Routing \to Evaluate\_Modulation \to Select\_Band/Wavelength$.

**2. Evaluating attributes concurrently (The Catch-22):**
You correctly point out that to choose a band intelligently, you need to know which modulation formats are available to you in that band. However, because of SRS and attenuation, you cannot know the modulation format until you know the band!

- **The flawed approach (RBWMA/BWRMA):** Just pick a band blindly using a predefined list (e.g., C-L-U-S1-S2), and accept whatever modulation format you get.
- **The authors' solution (RMBWA/MBWRA):** These algorithms do exactly what you are suggesting. Instead of picking blindly, they evaluate the physical GSNR across **multiple** bands and waveplanes _simultaneously_ for a given path. They forecast which modulation format would be supported in each band, and then make their final band/wavelength selection based entirely on which one yields the most efficient modulation format for the network overall.

**3. The "Chicken-and-Egg" Measurement Paradox:**
How can the algorithm calculate GSNR across these bands if it hasn't picked a modulation format yet? The solution lies in separating the analog physical layer from the digital logic. The authors pre-condition the simulation by fully loading the network with **"dummy light"**—forcing every channel across all bands to operate at a fixed **64 Gbaud** symbol rate with a standard power level. This allows them to measure the baseline analog physical GSNR (noise from amplifiers, SRS interference) for every wavelength _independent_ of the modulation format. Later, when the algorithm evaluates a band, it simply looks up this pre-calculated physical GSNR and decides which digital modulation format it can successfully decode from it.

### Q5: Is baud rate actually dynamic? For example, if I transmit a 1.2Tb signal with zero noise, what is the baud rate?

**Answer:**
**Yes, in the real world (and outside of simplified simulations), baud rate is entirely dynamic.** Modern transceivers feature flexible DSPs (Digital Signal Processors) that allow you to tune both the baud rate and the modulation format to perfectly fit the specific channel conditions.

The **final verdict** is that baud rate is determined dynamically **on a per-channel basis**. It is calculated based on exactly two things:

1. **What you are transmitting** (the required gross bit rate).
2. **How clean the channel is** (the GSNR, which dictates the modulation format).

**Example: A noiseless 1.2 Tbps transmission**
If you have a perfect, noiseless link (infinite GSNR), you don't have to worry about decoding errors. Therefore, the DSP will select the highest possible modulation format the hardware supports. Assuming a 20% overhead, your required gross bit rate is $1.2 \text{ Tbps} \times 1.20 = \mathbf{1.44 \text{ Tbps}}$.

- If the hardware maxes out at **DP-64QAM (12 bits/symbol)**:
  $\text{Baud Rate} = 1.44 \text{ Tbps} / 12 = \mathbf{120 \text{ Gbaud}}$
- If the hardware supports **PM-256QAM (16 bits/symbol)**:
  $\text{Baud Rate} = 1.44 \text{ Tbps} / 16 = \mathbf{90 \text{ Gbaud}}$

Because there was no noise, you could pack a massive 16 bits into every symbol (PM-256QAM), allowing you to squeeze a massive 1.2 Tbps signal into just 90 Gbaud of optical bandwidth.

If that same channel suddenly became very noisy (low GSNR), the DSP would be forced to drop down to a robust format like **DP-16QAM (8 bits/symbol)**. To keep pushing 1.2 Tbps at only 8 bits per symbol, the baud rate would have to dynamically jump to **180 Gbaud** ($1.44 / 8$). This trade-off perfectly illustrates why baud rate is, and must be, dynamic per channel in real deployments.

### Q6: The author says optimal band allocation order is not universal but depends on the modulation format. But the band doesn't affect the GSNR too much, does it? Then how does the selection of modulation format affect the band allocation choice?

**Answer:**
This question relies on a very insightful theoretical argument about optical physics, but misses the core premise of multi-band transmission!

**1. The Theoretical Argument: Why bands shouldn't affect GSNR**
From a fundamental quantum physics standpoint, if we look strictly at the Amplified Spontaneous Emission (ASE) noise formula:
$P_{ASE} = n_{sp} \cdot (G - 1) \cdot h \cdot \nu_0 \cdot B_0$
The only variable that changes purely based on the band is the carrier frequency ($\nu_0$). The highest band in this paper (S2 at ~206 THz) is only about 14.4% higher in frequency than the lowest band (U at ~180 THz). When converted to decibels, this pure frequency difference dictates a GSNR variance of a measly **~0.6 dB**. So theoretically, ignoring all other impairments, the band doesn't affect GSNR much at all.

**2. The Practical Reality: SRS Ruins Everything**
The entire premise of this paper is that we _cannot_ ignore the other impairments in multi-band transmission. **Stimulated Raman Scattering (SRS)** is so powerful across a 400nm spectrum that it physically robs signal power from the S-band and pumps it into the L-band. Furthermore, outer-band amplifiers (TDFAs/PDFAs) are much less efficient than C-band EDFAs.
Because of these macro-impairments, the GSNR varies dramatically from band to band. As shown in Figure 1 (e.g., on a 900km link), the GSNR drops from roughly **~19 dB** in the L-band down to **~13 dB** in the S2-band. A 6 dB drop is catastrophic—it forces a drop of two whole modulation format tiers (e.g., from PM-64QAM down to PM-16QAM).

**3. How the Algorithm's Priority Connects to Band Choice:**
Because SRS creates "premium spectrum" (L-band) and "economy spectrum" (S-band), an algorithm designed to maximize modulation formats must search the bands in a specific order to save the best spectrum.

- If your algorithm is programmed to seek the highest modulation format (MBWRA), you want it to search the "economy" (Low-GSNR) spectrum first. If a connection is physically very short, even the "economy" S-band provides enough raw GSNR to hit the highest modulation tier (like PM-256QAM).
- By placing that short connection in the S-band, the algorithm successfully "saves" the premium L-band for a grueling 900km connection that desperately needs the L-band's inherent +6 dB SRS boost just to survive.

If you told this exact same modulation-seeking algorithm to allocate the High-GSNR (L-band) first, it would greedily dump short, easy connections into the L-band, leaving only the terrible S-band for long-distance connections, causing them to fail or suffer terrible modulation formats. This is why prioritizing Low-GSNR bands works perfectly for a modulation-prioritized algorithm.

### Q7: How did the author measure the effect of SRS in multi-band transmission?

**Answer:**
The authors did not "measure" SRS in a physical lab for this paper; rather, they _simulated_ it numerically using mathematical modeling based on the **GNPy framework**.

Here is the exact methodology they used to model the SRS effect:

1. **The "Dummy Light" Baseline:** To simulate a realistic worst-case scenario where the entire fiber is full of traffic (maximizing the SRS interaction), they mathematically loaded every single channel across the entire 400nm spectrum with a fixed "dummy" signal operating at 64 Gbaud.
2. **Coupled Differential Equations (Equation 3):** They used a set of coupled ordinary differential equations that track the power of _every_ channel ($P_i$) as it travels down the length of the fiber ($z$). The equation specifically calculates how much power channel $i$ loses by pumping all lower-frequency channels, minus how much power it gains by being pumped by all higher-frequency channels, minus standard fiber attenuation.
3. **The Raman Gain Profile:** They plugged in the specific Raman gain coefficients ($g_r(\Delta f)$) for the silica fiber, which dictates exactly how strongly power transfers between any two frequencies based on their spacing ($\Delta f$).
4. **Numerical Solving:** They solved these complex differential equations iteratively over the length of the link using the **Runge-Kutta numerical method**.

By solving these equations for the fully loaded "dummy" spectrum, they obtained the final frequency-dependent signal power profile. They then fed this uneven power profile into the **Generalized Gaussian Noise (GGN) model** to calculate the final physical GSNR (shown in Figure 1) for every channel, effectively capturing the massive power shift caused by SRS.

### Q8: The author fixed the baud rate to 64 Gbaud and the channel to 75 GHz. However, 75 GHz is outside the standard ITU fixed grid. Furthermore, what happens for a 100 Gbps channel on this grid? Does it waste spectrum? Also, what is the max bit-rate for this setup, and how was Table 1 generated?

**Answer:**
These are excellent, highly practical engineering questions. Let's break them down:

**1. Is 75 GHz outside ITU standards?**
You are correct that it is not part of the _classic_ fixed grid (which uses 50 GHz or 100 GHz spacing). However, a 75 GHz channel is a perfectly valid allocation under the modern **ITU-T G.694.1 Flex-Grid** standard.
Flex-grid allows you to build channels in slices of $12.5\text{ GHz}$ ($M \times 12.5$). Therefore, $M = 6$ slices gives you exactly $75.0\text{ GHz}$. The authors chose 75 GHz because a 64 Gbaud signal physically requires roughly ~70-74 GHz of bandwidth (accounting for standard pulse shaping roll-off), so it fits cleanly into a 6-slice flex-grid slot.

**2. What happens for a 100 Gbps channel? Is spectrum wasted?**
**Yes! It is a massive waste of spectrum.** In a real production network, a 100 Gbps service would normally use a much lower baud rate (e.g., ~32 Gbaud with PM-QPSK) and fit tightly into a 37.5 GHz slot ($M = 3$).
By forcing a 100 Gbps connection to occupy a 64 Gbaud / 75 GHz slot, the authors are severely over-provisioning and wasting optical spectrum. The only reason they did this was for **simulation simplicity**. Mixing different baud rates and varying channel widths makes the SRS interference calculations exponentially more complex. The uniform grid was a controlled compromise to study the macro-effect of band ordering without getting bogged down in micro-level grid packing math.

**3. What is the highest bit-rate achievable with a 64 Gbaud rate?**
This depends entirely on the highest modulation format the hardware can support. According to Table 1, the ceiling for this specific study is **PM-256QAM**, which carries 16 bits per symbol (8 bits per polarization).

- **Gross Capacity:** $64\text{ Gbaud} \times 16\text{ bits/symbol} = 1024\text{ Gbps}$ ($\approx 1\text{ Tbps}$).
- **Net Capacity:** After stripping away roughly 20% overhead for FEC and framing, the maximum payload is exactly **800 Gbps**.

**4. How is Table 1 generated?**
Table 1 maps Modulation Format $\to$ Spectrum Efficiency $\to$ Channel Capacity $\to$ GSNR threshold. It is derived through theoretical Shannon capacity limits and hardware specs:

- **Spectrum Efficiency (SE):** A mathematical mapping. PM-QPSK is $4\text{ bits/symbol/Hz}$; PM-16QAM is $8\text{ bits/symbol/Hz}$, etc.
- **Channel Capacity:** Based directly on the fixed 64 Gbaud rate. For example, for PM-16QAM ($SE=8$), $64 \times 8 = 512\text{ Gbps}$ gross. Subtracting ~20% overhead yields the standard **400 Gbps** net payload shown in the table. The table deliberately scales to align with standard Ethernet rates (100G, 200G, 400G, 800G).
- **GSNR Threshold:** This represents the **absolute minimum physical signal quality** required by the receiver's Digital Signal Processor (DSP) and Forward Error Correction (FEC) algorithms to successfully decode that specific modulation format.
  - Think of a modulation constellation like a dartboard. Low-order formats (PM-QPSK) have only 4 giant sections, so even with a lot of noise (shaky hands), you can hit the right section (low GSNR threshold, 8.32 dB). High-order formats (PM-256QAM) slice the dartboard into 256 tiny sections. Any noise means you hit the wrong section, so the signal must be exceptionally clean (high GSNR threshold, 26.65 dB).
  - If the Measured GSNR drops below this threshold, the FEC is overwhelmed by errors, the connection drops, and the system is forced to downshift to a lower modulation format.

### Q9: Can you show the exact mathematical calculations used to generate the Channel Capacity and GSNR Thresholds in Table 1?

**Answer:**
Yes, Table 1 is generated by applying strict mathematical formulas across a fixed 64 Gbaud clock. Here is exactly how the authors calculated the data:

| Modulation Format | Spectral Efficiency (bits/symbol) | Gross Bit Rate (Gbps) | Net Channel Capacity (Gbps) | GSNR Threshold (dB) |
| :---------------- | :-------------------------------- | :-------------------- | :-------------------------- | :------------------ |
| PM-BPSK           | 2                                 | 128                   | **100**                     | **5.320**           |
| PM-QPSK           | 4                                 | 256                   | **200**                     | **8.320**           |
| PM-8QAM           | 6                                 | 384                   | **300**                     | **12.015**          |
| PM-16QAM          | 8                                 | 512                   | **400**                     | **14.980**          |
| PM-32QAM          | 10                                | 640                   | **500**                     | **18.230**          |
| PM-64QAM          | 12                                | 768                   | **600**                     | **20.880**          |
| PM-128QAM         | 14                                | 896                   | **700**                     | **23.970**          |
| PM-256QAM         | 16                                | 1024                  | **800**                     | **26.655**          |

#### 1. Calculating Net Channel Capacity

The authors enforce a strict fixed symbol rate of **64 Gbaud**. The equation for capacity is:
$\text{Gross Bit Rate} = \text{Baud Rate} \times \text{Spectral Efficiency (SE)}$

Since this is a Dual-Polarization (PM) system, the SE represents the total bits across both X and Y polarizations.
For example, for **PM-16QAM** (SE = 8):
$$ \text{Gross Bit Rate} = 64 \text{ Gbaud} \times 8 \text{ bits/symbol} = \mathbf{512 \text{ Gbps}} $$

However, optical transmission requires heavy Forward Error Correction (FEC) and framing headers. The table standardizes on roughly a **21.875% gross overhead** (which corresponds to exactly 28% overhead applied on top of the net payload).
$$ \text{Net Capacity} = 512 \text{ Gbps} - (512 \times 0.21875) = \mathbf{400 \text{ Gbps}} $$

By applying this exact 21.875% overhead penalty uniformly across all formats, the 64 Gbaud symbol rate perfectly outputs the standard Ethernet payload increments ($100 \to 200 \to 300 \to \dots \to 800\text{ Gbps}$).

#### 2. Calculating the GSNR Threshold

The GSNR thresholds are derived from Shannon's Information Theory formulas, specifically mapping required $E_b/N_0$ (Energy per bit to noise power spectral density) to a target pre-FEC Bit Error Rate.

While the exact equation depends on the specific DSP/FEC hardware model being simulated (GNPy uses a standardized soft-decision FEC curve), the fundamental math dictates that **every time you add 1 bit/symbol per polarization (an SE increase of 2), the required GSNR increases by roughly ~3 dB.**

You can see this exact ~3 dB exponential stepping math in the table:

- PM-QPSK (SE=4) to PM-8QAM (SE=6): $12.015 - 8.320 = \mathbf{+3.695 \text{ dB}}$
- PM-16QAM (SE=8) to PM-32QAM (SE=10): $18.230 - 14.980 = \mathbf{+3.250 \text{ dB}}$
- PM-64QAM (SE=12) to PM-128QAM (SE=14): $23.970 - 20.880 = \mathbf{+3.090 \text{ dB}}$

This exponential penalty is why the dartboard analogy is so critical: cramming more data into the same symbol rate forces the constellation points closer together, mathematically requiring exponentially cleaner signals (~3 dB cleaner per tier) to prevent the symbols from blurring together.

### Q10: The author mentions something called a "Wave plane". What is that?

**Answer:**
A **wave plane** (often called a "wavelength plane") is a conceptual networking term used in graph theory to solve the Routing and Wavelength Assignment (RWA) problem in WDM optical networks.

Here is how it works:
In standard optical networks without wavelength converters, a signal must stay on the exact same wavelength from its source all the way to its destination. This is known as the **Wavelength Continuity Constraint**. 

If you have a physical fiber network with 100 wavelengths available on every link, the routing algorithm conceptually clones the physical network topology 100 times. Each identical clone is a **"Wave Plane"** representing one specific wavelength.

*   **Wave Plane 1** represents only $\lambda_1$ across the entire network.
*   **Wave Plane 2** represents only $\lambda_2$ across the entire network.

When the algorithm tries to route a new connection, it doesn't search the whole fiber; it searches the wave planes one by one. If a physical link between Node A and Node B is already using $\lambda_1$ for another connection, that specific edge is mathematically deleted from Wave Plane 1. 
The algorithm simply runs Dijkstra's shortest-path algorithm on Wave Plane 1. If it fails to find an end-to-end path (because edges are missing), it moves to Wave Plane 2, and so on, until it successfully finds a contiguous path on a single wave plane. 

By separating the network into wave planes, the algorithm easily enforces the Wavelength Continuity Constraint while searching for available capacity!

### Q11: The author says RBWMA is routing preferred, but I don't understand why it performs so badly. Plus, what are the service requests they sent? Doesn't the number of services provisioned depend entirely on the requested bit-rate?

**Answer:**
You have hit on exactly why simulation parameters matter! Let's address both points, because they are directly linked.

**1. What service requests did they send?**
You are absolutely correct that "Network Throughput" (total Tbps carried) and "Number of Provisioned Services" depend heavily on what the users are asking for. 
In these types of routing simulations, the authors generate a dynamic traffic matrix where thousands of service requests arrive sequentially over time. These requests ask for random bit-rates (e.g., uniformly distributed from 100 Gbps to 1000 Gbps). 

Because the authors locked the network to a fixed **64 Gbaud** grid (maxing out at 800 Gbps per wavelength), a single service request might require *multiple* wavelengths if it asks for a massive bit-rate and gets assigned a poor modulation format. 

**2. Why does RBWMA perform so badly? (The Spectrum Waste Problem)**
RBWMA (Routing $\to$ Band $\to$ Wavelength $\to$ Modulation) performs poorly because it is blind to the physical realities of the multi-band spectrum (specifically, the massive GSNR variance caused by SRS) when it picks a band.

Imagine a user requests an **800 Gbps** service. 

*   **How the smart algorithm (RMBWA) handles it:**
    It evaluates all bands *first*. It realizes this connection needs PM-256QAM to fit 800 Gbps onto a single 64 Gbaud wavelength. It knows that only the premium L-band has enough GSNR for PM-256QAM. It places the connection in the L-band. 
    **Total resources used: 1 Wavelength.**

*   **How the blind algorithm (RBWMA) handles it:**
    It finds a path, and then blindly picks a band based on a predefined list (let's say it checks the S-band first because it's empty). It assigns a wavelength in the S-band. Then, as an afterthought, it checks the GSNR. The S-band GSNR is terrible, so the DSP drops all the way down to PM-QPSK (200 Gbps per wavelength). 
    To fulfill the user's 800 Gbps request using PM-QPSK, the routing engine is forced to provision **4 separate wavelengths** in the S-band just to carry that one service!
    **Total resources used: 4 Wavelengths.**

**The Conclusion:**
RBWMA performs badly because it suffers from massive **Spectrum Waste**. By blindly placing connections into non-optimal bands, it forces connections to drop to lower modulation formats. This artificially explodes the number of wavelengths required to satisfy a single bit-rate demand. As a result, the network runs out of available wavelengths (causing Blocking) much faster than it does with a modulation-prioritized algorithm like RMBWA.
