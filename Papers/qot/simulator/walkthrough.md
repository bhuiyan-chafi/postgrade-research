# About

This document explains the code written in [helpers.py](./app/helpers.py) and [qot.py](./app/qot.py).

## Question 1

How the topology is translated to `gnpy` in code? For example we have transponders, roadms and edfas. How `gnpy` detected each of these devices and selected the variety? Also, the [eqpt_config.json](./gnpy/test/eqpt_config.json) details all the device capabilities; how `gnpy` loaded this and selected the variety from there?

### Answer 1

When `compute_path()` in `helpers.py:351-358` selects the least-bottleneck path, it passes `selected_path` to `quality_of_transmission()`, which calls `translate_path_to_gnpy_topology()`. In `map_device_to_gnpy_type()` we pass each node name and then check for device type or naming convention that contains words such as `transceiver`, `transponder`, `pop-` or `roadm`. This type of device tracking is not feasible for a universal detection but I will skip proper methods just to save time.

Once the device is detected `qot.py:105-110` returns `vendorA_trx-type1` for transceivers and `default` for ROADMs. The details of these variety is well detailed in `eqpt_config.json`.

## Question 2

From various sources and commercial networks we have seen that, it is possible to propagate a lightpath over 80KM without using an amplifier (EDFA). In commercial networks amplifiers are installed over longhaul communications to amplify the lost energy of light. The question is-why we installed our amplifiers over 62.6 or 60km gap? Why not 65, 70 or even 75?

### Answer 2

We could have installed out amplifiers over 65~75KM range but we cannot propagate a 800Gbps line over that channel. This is true only for the device types that we have available right now. Maybe there are advanced techs which make this transmission possible with less EDFAs. The mathematical proof answers so many questions. So, we will not see the mathematical calculation here. The length is specified in `qot.py:116` as `span_target_length: float = 62.6`. So, in our simulation from `London` to `Pairs` we are using $626/62.6=10$ amplifiers.

## Question 3

As we can see in `eqpt_config.json` the transceiver variety `vendorA_trx-type1:mode 6` has several attributes such as:

```json
    {
        "format": "mode 6",
        "baud_rate": 96e9,
        "OSNR": 22,
        "bit_rate": 800e9,
        "roll_off": 0.15,
        "tx_osnr": 40,
        "min_spacing": 112.5e9,
        "cost": 2
    }
```

I want to understand what are the meanings of `OSNR, roll_off, tx_osnr and cost`.

### Answer 3

These attributes defines different meanings. Let's go one by one:

1. ***OSNR:***

    Unlike the name `OSNR (optical signal to noise ratio)`, the term actually defines the minimum signal to noise power (SNR) required to use this operational mode by the transceiver. Formally this is the Minimum Back-to-Back Required Generalized SNR ($GSNR_{min}$, in dB at 0.1 nm / 12.5 GHz reference bandwidth).

    The reference bandwidth is for sure `0.1 nm or 12.5GHz`, because it is modeled in `<gnpy-eqpt-config@2025-05-26.yang> lines 1088–1095` and `GNPy Hardcodes 12.5e9 (12.5 GHz) When Converting gsnr_db to opt_gsnr_db (info.py lines 180–206)`.

    Let's see an example for an 800G transmission:

    - mode 6 says the minimum `OSRN/GSNR` to use this mode is `22dB`
    - we have a `sys_margins: 2` specified in `eqpt_config.json:333` under `SI`. `SI` defines spectrum index used for the transmission and margin is the penalty.
    - in addition to that we also have `CD (chromatic dispersion)/ PMD (polarization mode dispersion) /PDL (polarization dependent loss)` penalties but in this case we can consider all of them equals to 0.
    - the minimum $GSNR_{required}$ to use this mode over any distance is $22+2+0=24dB$

    If the $GSNR_{calculated}$ after the simulation is `greater` than $GSNR_{required}$, only then the transmission is feasible.

2. ***roll_off or $\beta$:***

    In a coherent transmitter, a `RRC (Root-Raised-Cosine)` digital filter shapes the symbol pulses into frequency domain to remove inter symbol interference (ISI). An ideal (roll_off=0) `Nyquist` filter occupies bandwidth equal symbol rate (Gbaud=GHz) but requires an infinite-length time impulse shape. The `roll-off` factor ($\beta$) ("roll_off": 0.15, dimensionless, where 0 <= beta <= 1) is the fractional excess bandwidth beyond the `Nyquist` bandwidth $R_s$ needed for a practical pulse-shaping filter.

    Let's see an example for an 800G transmission:

    - the symbol rate is `96Gbaud`
    - converting it to `GHz` $96 * (1+0.15) = 96*1.15 = 110.40$ GHz
    - then we divide it by standard 12.5GHz slots and take the ceiling value to determine number of FSUs for the transmission
3. ***tx_osnr:***

      No real optical transmitter emits a perfectly noiseless laser carrier. Due to laser spontaneous emission, Digital-to-Analog Converter (DAC) quantization noise and RF driver amplifier noise inside the coherent pluggable transceiver, the signal leaving the transmitter (pop-london) already carries an initial noise floor before it even enters the first ROADM or fiber. Here, `tx_osnr:40` means that at the transmitter output, the ratio of signal power to transmitter-generated noise power (measured in a 0.1 nm / 12.5 GHz reference bandwidth) is 40 dB (i.e., noise is 1/10,000 of the signal power).

4. ***cost:** for now this is irrelevant to us. But, just to put a note, it reference cost unit (CU) and the unit can be anything preferable.

## Question 4

Considering a request of 800Gbps `pop-london` to `pop-paris`, show the calculation in detail and decide whether the communication is feasible or not?

Right now we have a topology with `2 transponders` and `2 roadms`. There are several path combinations from `u` to `v`. We will consider one path to perform this simulation. Consider the following configuration of the topology:

- from `pop` to the first `roadm`, the distance is short and doesn't require any amplifier.
- from the first `roadm` to second, the distance is `626` kilometers and we placed $626/62.6=10$ amplifiers in between. **Which type of EDFA is chosen?** That will be a separate hierarchical question.
- `SSMF` fiber is selected
- `SI` is as specified in `eqpt_config`

    ```json
    {
        "f_min": 191.3e12,
        "baud_rate": 32e9,
        "f_max": 195.1e12,
        "spacing": 50e9,
        "power_dbm": 0,
        "power_range_db": [0, 0, 1],
        "tx_power_dbm": 0,
        "roll_off": 0.15,
        "tx_osnr": 40,
        "sys_margins": 2,
        "use_si_channel_count_for_design": true
    }

    ```

- `SPAN` contains additional data required to compute the loss of line in-out, amplifier gain/loss, etc. But the $62.6$ km length is used for this simulation.

The chosen path:

```bash
pop-london:client-1 -> london:client-1 | london:line-1 -> paris:line-1 | paris:client-1 -> pop-paris:client-1
```

### Answer 4

Total $GSNR_{calculated}$ is calculated step by step:

1. ***Type of Amplifier***

    Which amplifier we choose depends on the loss per span. Since we divided $626$ km into $626/62.6=10$ spans, the loss per span is $LOSS_{span}=(\alpha_{fiber}\times LENGTH_{span})+CONNECTOR-LOSS_{in/out}=(0.2\times 62.6)+0.5+0.5=13.52dB$.

    Since the loss is less than $16dB$ (because the bar is set in `eqpt_config`), we have chosen `std_low_gain` type of EDFA.

2. ***Complete list of components and their type:***

    - Transceiver: vendorA_trx-type1
    - ROADM: default
    - Span: 10
    - Fiber Type: SSMF
    - Amplifier: 9 of type std_low_gain

3. ***Choosing the transceiver operational mode:***

    The operational mode is sorted based on bitrate and kept $requested\leq bitrate_{op-mode}$. Then each operational mode is evaluated based on their capabilities. For our request we have the first one matching from the sorted list:

    ```json
    {
        "format": "mode 6",
        "other_name": ["DP-32QAM"],
        "baud_rate": 96e9,
        "OSNR": 22,
        "bit_rate": 800e9,
        "roll_off": 0.15,
        "tx_osnr": 40,
        "min_spacing": 112.5e9,
        "cost": 2
    }
    ```

    From these attributes we are going to use : `OSNR`, `roll_off`, `tx_osnr`, `min_spacing`. Here the `min_spacing` will be the allocated frequency.

4. ***Determining the bandwidth of the channel:***

    - we can compute using the equation $B_r=baud\_rate\times (1+\beta)$ or take it directly from `min_spacing`.
    - required $SLOTS=B_r/12.5=9$

5. ***Preparing the network (`WDM-Comb` ) / Reference Channel:***

    In `GNPy` the network is initialized with a reference number of channels. Based on that the amplifiers are selected. For example, in this simulation I have used `50GHz` spacing (taken from the `SI` in `eqpt_config`) to generate the `WDM` comb. As we are considering C-BAND only for this simulation, this spacing creates $4800/50=96$ channels. Now the amplifiers will be placed based 96 channels capacity. For real commercial propagation, we can propagate less then 96 channels but more than that will require more powerful amplifiers. So, in [qot.py](./app/qot.py) I have designed the network first using reference channel spacing and then calculated dynamic channel spacing for each lightpath establishment.

6. ***Amplifier Gain, Launch Power ($\Delta_p$), and Noise Figure (NF) Design:***

    Previously we have already calculated $LOSS_{span}=13.52 dB$, but there are some predefined values used in the calculation. For example:

    - $power\_slope = 0.3 (~ 1/3)$, because $P_{NLI}$ grows as $P^3$ (3 dB of NLI per 1 dB of power) while $P_{ASE}$ is independent of $P$. Every $+3$ dB increase in span loss requires $+1$ dB (1/3 of 3 dB) of additional launch power to maintain the optimal `2:1` ratio between ASE noise and NLI noise.
    - $span_loss_ref = 20.0 dB$, in standard terrestrial `DWDM` engineering, the nominal 0.0 dBm (1 mW )per-channel reference power $(SI.power_dbm = 0)$ is calibrated for a standard $95–100$ km SSMF span ($95 km *0.20 dB/km + 1.0 dB connectors = 20.0 dB loss$). Any span with less than $20.0$ dB loss (like our 62.6 km span with 13.52 dB loss) needs less launch power (dp = 0.3* (13.52 - 20.0) = -1.944 dB -> -2.0 dB) so it doesn't waste margin on excess nonlinear interference.
    - $\Delta_p$ = $round\_to\_0.5((13.52 - 20.0) * 0.3) = round\_to\_0.5(-1.944) = -2.0 dB$. This means every fiber must launch light at $-2.0 dB$.
    - We need $9$ in-line `EDFAs` and two more as `Booster` and `Preamp`
    - **Booster**: when the light leaves the first `ROADM` and enters`Booster`($P_{in}$) it is highly attenuated (-20 dB according to `eqpt_config`). But the target output power is $P_{out}=-2 dB$. Required gain $G_{booster}=P_{out}-P_{in}=-2-(-20)=18dB$. As we have used `std_low_gain` the maximum provided gain is $18.5 dB$, so we can amplify the signal without saturating the limits. So, the signal is boosted and exists into the `SPAN` with $-2dbB$ launch power.
    - ***In-line***: we already calculated span loss as $13.52~dB$. So, it enters with $-2~dB$ and experiences $13.52 dB$ loss which results $P_{in}=-2-13.52=-15.52~dB$. So we need a gain of $G_{in-line}=P_{out}-P_{in}=-2-(-15.52)=-13.52~dB$. Each in-line `EDFA` is going to perform this amplification and the signal enters the final `Preamp` amplifier.
    - ***Preamp***: $P_{in}=-2-13.52=-15.52~dB$ and this time $P_{out}$ is $0.0~dB$ not $-2~dB$. So, $G_{preamp}=0-(-15.52)~dB$
    - ***Noise Figures (NF)***:
        1. $nf1 = 6.2916 dB$, $nf2 = 6.5916 dB$, $\Delta_{p-NF} = 2.6157$ dB is specified in `json_io.py:285-286`. **Two $Delta_p$ is completely different and belongs to two different context.**
        2. $\Delta_{g-NF}  = max(gain\_flatmax - G, 0)$
        3. $g1a=G-\Delta_{p-NF}-\Delta_{g-NF}$, is the `First-stage gain minus internal (VOA - variable optical attenuator) attenuation`.
        4. $NF  = 10 * log10( 10^(nf1 / 10) + 10^(nf2 / 10) / 10^(g1a / 10) )$
    - ***EDFA variable gain Noise Figures:***
        We have 3 different types of EDFAs. So, the types of NF we have:

        1. **Booster EDFA (G = 18.00 dB):**
            $\Delta_{g-NF}  = max(16.0 - 18.0, 0) = 0.0 dB$
            $g1a = 18.00 - 2.6157 - 0.0 = 15.3843 dB$
            $NF_{booster} = 10 *log10( 10^{0.62916} + 10^{0.65916} / 10^{1.53843} )$
               $= 10* log10( 4.25757 + 4.56205 / 34.5484 )$
               $= 10 * log10( 4.38962 )$
               $= 6.4243 dB$
        2. **Each of the 9 In-Line EDFAs (G = 13.52 dB):**
            $dg  = max(16.0 - 13.52, 0) = 2.48 dB$
            $g1a = 13.52 - 2.6157 - 2.48 = 8.4243 dB$
            $NF_{inline}  = 10 *log_{10}( 10^{0.62916} + 10^{0.65916} / 10^{0.84243} )$
                    $= 10* log_{10}( 4.25757 + 4.56205 / 6.95711 )$
                    $= 10 * log_{10}( 4.91331 )$
                    $= 6.9137 dB$

        3. **Preamp EDFA (G = 15.52 dB):**
            $dg  = max(16.0 - 15.52, 0) = 0.48 dB$
            $g1a = 15.52 - 2.6157 - 0.48 = 12.4243 dB$
            $NF_{preamp}  = 10 *log_{10}( 10^{0.62916} + 10^{0.65916} / 10^{1.24243} )$
                $ = 10*log_{10}( 4.25757 + 4.56205 / 17.4755 )$
                $ = 10* log_{10}( 4.51862 )$
                $= 6.5500 dB  $

7. ***Linear ASE Noise Accumulation:***

    At each EDFA, Edfa.noise_profile() generates input-referred Amplified Spontaneous Emission (ASE) noise power over the signal baud rate R_s = 96.0e9 Hz, and the equation to calculate this noise is:

    $$P_{ASE},in(k) = h *R_s* f_k * 10^{(NF / 10)}$$.

    Where:

    - planck's constant, $h = 6.62607015e-34 J*s$
    - channel index, $k\epsilon \set{0, 1, …, N}$ (4800/112.5)$\rightarrow$**discussed below**
    - symbol rate, $R_s$
    - central frequency of $k^{th}$ channel, $f_k$
    - noise figure, $NF$

    - ***Why we divided the whole frequency range by $112.5GHz$ ($800Gbps\rightarrow 96GBaud\rightarrow112.5GHz$)?***

        If we go back to $5^{th}$ point-in that step we generated a `WDM` comb of $96$ channels based $50GHz$ (because it was a the reference spacing specified in `equipment` details inside `GNPy`) spacing. This was to evaluate the worst case scenario where we have the whole fiber at 100% capacity. Taking that under consideration, we selected specific amplifiers (standard low/medium/high gain ) to configure our network (because in teraflow topology we don't have the amplifiers setup).

        ```json
        {
        "type_variety": "std_high_gain",
        "type_def": "variable_gain",
        "gain_flatmax": 35,
        "gain_min": 25,
        "p_max": 21,
        "nf_min": 5.5,
        "nf_max": 7,
        "out_voa_auto": false,
        "allowed_for_design": true
        },
        {
        "type_variety": "std_medium_gain",
        "type_def": "variable_gain",
        "gain_flatmax": 26,
        "gain_min": 15,
        "p_max": 23,
        "nf_min": 6,
        "nf_max": 10,
        "out_voa_auto": false,
        "allowed_for_design": true
        },
        {
        "type_variety": "std_low_gain",
        "type_def": "variable_gain",
        "gain_flatmax": 16,
        "gain_min": 8,
        "p_max": 23,
        "nf_min": 6.5,
        "nf_max": 11,
        "out_voa_auto": false,
        "allowed_for_design": true
        }
        ```

        In commercial networks, line systems (EDFAs, ROADMs, fiber spans) are installed and configured months or years before individual customer services (100G, 400G, 800G) are provisioned. When an operator installs an optical amplifier (EDFA), that amplifier has a maximum total saturated output power (e.g., +21 dBm to +23 dBm):

        - If operator dimension the amplifier assuming only 20 or 30 wide channels, they might allocate +3 dBm per channel.

            1. $P_{ch}(mW)=10^{P_{dBm}/10}=10^{3/10}=2.0 mW / channel$
            2. For $N$ channels, $N\times 2.0$
            3. Total, $P_{total}(dBm)=10\log_{10} (N\times 2.0)$
        - But later, if customers demand many 100G/200G services, the operator might need to light up 80 or 96 channels. The amplifier would saturate, unable to deliver +3 dBm to 96 channels, and the optical power per channel would collapse! This is why the WDM comb is generated with 50GHz spacing that makes sure-even if the line is packed with maximum channel count (96 channels), the total power ($N_{ch} × P_{ch}$) does not exceed the EDFA's maximum saturated output power ($P_{sat}$, `p_max` in `eqpt_config`).

            ***Question:*** Do we provide same power to all channels (because channels might have different granularity)?
            ***Answer:*** For simulation simplicity, every channel is launched at the exact same power (e.g., -2.0 dBm ≈ 0.63 mW), regardless of whether it is a 50 GHz channel or a 112.5 GHz channel. A 50 GHz channel (32 Gbaud) spreads its 0.63 mW across ∼ 36.8 GHz of optical bandwidth. A 112.5 GHz channel (96 Gbaud) spreads the same 0.63 mW across 112.5 GHz (3 times wider). If both channels have -2.0 dBm launch power, the 800G (112.5 GHz) channel suffers a $4.77$ (in our simulation) dB OSNR penalty compared to the 100G (50 GHz) channel. ***This is strategy is called Constant Channel Power - CCP**.

            But, in modern flex-grid networks we scale each channel's power in proportion to its baud rate or bandwidth: $P_{ch} (dBm)=P_{ref}+10\log_{10}(baud-rate/reference~baud-rate)$. With 32 Gbaud (50 GHz) channel launches at -2.0 dBm as reference: $P_{ch} (dBm)=-2+10\log_{10}(96/32)=+4.77 dB$. Through this, all channels now have the exact same Power Spectral Density (in mW/GHz), so all achieve balanced optical signal-to-noise ratios. But,it is important to note that ***the EDFA does not set individual channel powers***. The EDFA is `colorblind`, it amplifies all optical frequencies that enter it with a uniform gain profile. It cannot selectively amplify 112.5 GHz channels more than 50 GHz channels. The ROADM WSS (Wavelength Selective Switch) sets the power. Inside each ROADM, the WSS contains per-wavelength micro-attenuators (Liquid Crystal on Silicon - LCoS) which;

            - attenuates the 50 GHz channel down to -2.0 dBm
            - allows the 112.5 GHz channel to pass with less attenuation at +2.77 dBm (4.77-2=+2.77)
            - In GNPy and eqpt_config.json, this is configured via the `equalization_offset_db parameter()`

            ***This is strategy is called Constant Power Spectral Density - C-PSD**. In my test simulation, I used CCP but for the actual work we can use C-PSD. ***How much does it change the results***?

            Right now with `CCP` we get a GSNR margin of $+0.17 dB$ requesting a 800Gbps channel. If we change it to `C-PSD`, we will get a margin of $+2.77 dB$ and that is much more healthier buffer against aging and temperature fluctuations.
        - then for the channel propagation we use the `End-of-Life (EOL)` modeling (because the network is now empty) where we check if a 800G channel will survive in the future (this is our highest bitrate connection, we are preparing for the worst).
        - but days later when the network is loaded (partially or almost full), we change the modeling to `Upgrade Modeling` where we inputs the exact live spectrum into GNPy (e.g., channel 1 at 50 GHz, channel 2 at 75 GHz, etc.) using `create_arbitrary_spectral_information()`. It computes the nonlinear interference (XCI) specifically generated by those actual neighbor channels. ***This is a decision that we can take from onos/teraflow, and it will change the final results*** (how much? I don't know, we have to run tests).

        ```python
        live_spectrum = create_arbitrary_spectral_information(
            frequency=[192.10e12, 193.00e12, 194.50e12],     # Real carrier frequencies
            slot_width=[50.0e9,   75.0e9,    112.5e9],       # Real granularities      
            baud_rate=[ 32.0e9,   66.0e9,     96.0e9],       # Real symbol rates 
            tx_power=[  1.0e-3,    1.0e-3,     1.0e-3],       # Real launch powers (1 mW / 0 dBm)
            tx_osnr=[   40.0,      40.0,       40.0],         # Real transmitter OSNRs           
            roll_off=0.15
        )
        ```

        When GNPy propagates this arbitrary spectrum, it will calculate Actual Nonlinearity (XCI) and Actual Raman Tilt (SRS) more precisely. We calculate $P_{\text{XCI}, i} = \sum_{s=1}^{N_{\text{span}}} \sum_{\substack{j=1 \\ j \neq i}}^{N_{\text{ch}}} P_i(s) P_j^2(s) \cdot \eta_{\text{XCI}, ij}(s)$. Where $P_i(s)$ and $P_j(s)$ denote the optical launch powers of the Channel Under Test (CUT) $i$ and the interfering pump channel $j$ into span $s$, respectively. Under the Gaussian Noise (GN) model, the  
        Cross-Channel Interference efficiency coefficient $\eta_{\text{XCI}, ij}$ is given analytically by: $\eta_{\text{XCI}, ij} = \frac{32}{27} \frac{\gamma^2 L_{\text{eff}}^2}{\pi |\beta_2| L_{\text{eff,a}} R_{s,j}} \ln\left( \frac{\Delta f_{ij} + \frac{R_{s,j}}{2}}{\Delta f_{ij} - \frac{R_{s,j}}{2}} \right)$.

        Or in its exact hyperbolic arcsine representation: $\eta_{\text{XCI}, ij} = \frac{16}{27} \frac{\gamma^2 L_{\text{eff}}^2}{\pi |\beta_2| L_{\text{eff,a}} R_{s,i} R_{s,j}} \left[ \operatorname{arcsinh}\left( \pi^2 L_{\text{eff,a}} |\beta_2| R_{s,i} \left(\Delta f_{ij} + \frac{R_{s,j}}{2}\right) \right) - \operatorname{arcsinh}\left( \pi^2 L_{\text{eff,a}} |\beta_2| R_{s,i} \left(\Delta f_{ij} - \frac{R_{s,j}}{2}\right) \right) \right]$. Where $\gamma$ is the fiber nonlinear coefficient, $\beta_2$ is the group velocity dispersion parameter, $\Delta f_{ij} = |f_i - f_j|$ is the frequency separation between channels $i$ and $j$, $R_{s,i}$
        and $R_{s,j}$ are their respective symbol rates, $L_{\text{eff}} = \frac{1 - e^{-\alpha L}}{\alpha}$ is the span effective length, $L_{\text{eff,a}} = \frac{1}{\alpha}$ is the asymptotic effective length, and $\alpha$ is the fiber attenuation coefficient in nepers per meter.

        >[!QUESTION]
        > ***What are the significant parameters that changes final calculated GSNR***?
        > Effective fiber length ($L_{eff}$), Fiber attenuation ($\alpha$), Channel frequency separation ($\Delta_f$), Symbol rate of pump channel ($R_{s,j}$), Channel launch power ($P_i$, $P_j$). GNPy does all these things for us, but we have specify which network scenario (EOL/Upgrade) we have and actual values for the parameters. ***I think we will need live telemetry if we consider Upgrade Modeling instead of EOL***.
    - every span loss is compensated by the next amplifier's gain, the inverse linear line ASE noise is summed across all 11 amplifiers:

    $$\frac{1}{\text{SNR}_\text{ASE,line}(f_k)} = \sum_{i=1}^{11} \frac{h \cdot R_s \cdot f_k \cdot 10^{\text{NF}_i / 10}}{P_{\text{in,ch},i}}$$

    - let's compute each term at the worst-case OSNR channel ($k = 32$ at $f_{32} = 195.0125\text{ THz}$, where $h \cdot R_s \cdot f_{32} = 1.24048\times 10^{-8}\text{ W} = -49.0641\text{ dBm}$):

        1. **Booster EDFA (1 amplifier):**

            - $P_\text{in,ch} = -20.00\text{ dBm} = 1\times 10^{-5}~W$ (watt); (ROADM specification defines the per-channel egress power = -20dBm in `eqpt_config`)
            - $P_{ASE, in(k)} = 1.24048\times 10^{-8} \times 10^{(6.4243 / 10)}=5.44525\times 10^{-8}~W$; where $NF=NF_{booster}=6.4243$
            - $\text{SNR}_\text{ASE,booster}=\frac{P_{in,ch}}{P_{ASE, in(k)}}=183.646=10\log_{10}(183.646)=+22.6398~dB$
            - $\frac{1}{SNR_{ASE,booster}}=0.0054453$

        2. **9 In-Line EDFAs:**

            - $NF_{inline}=6.9137=10^{6.9137/10}=4.91331$ (converted to linear)
            - $P_{in, ch}=15.52~dBm=2.08054\times 10^{-5}$; span-loss $L_{span}=13.52$, launch-power $P_{tx,span} = -2.00~dBm$
            - for $k^{th}$, $P_{ASE, in(k)} = 1.24048\times 10^{-8} \times 4.91331 = 6.09489 \times 10^{-8}~W$
            - for 1 inline amplifier, $\frac{1}{SNR_{inline}}=0.0021725$ and for 9 of them $\frac{1}{SNR_{inline, 9}}=0.0021725\times 9=0.0195525$

        3. **1 Preamp EDFA (10 amplifiers):**

            - $NF_{inline}=6.5500=10^{6.5500/10}=4.51862$ (converted to linear)
            - $P_{ASE, preamp} = 1.24048\times 10^{-8} \times 4.51862 = 5.60525 \times 10^{-8}~W$
            - $\frac{1}{SNR_{preamp}}=0.0019481$
    - total $\frac{1}{SNR_{ASE, line}}=\frac{1}{SNR_{ASE,booster}}+\frac{1}{SNR_{inline, 9}}+\frac{1}{SNR_{preamp}}=0.0270023$
    - In digital coherent receivers, to capture the signal without inter-symbol interference (ISI) while rejecting as much noise as possible, the incoming optical signal is passed through a Root-Raised Cosine (RRC) matched filter. According to `Nyquist Signal Theory`, a filter matched to a symbol rate of $R_s$ baud has an effective Noise Equivalent Bandwidth (NEB) equal to: $B_noise=R_s$. Even though the pulse has a 15% roll-off extending its skirt to 110.4 GHz, the matched filter weights the spectrum such that the total ASE noise power collected by the receiver is exactly: $P_{ASE}$ where $R_s$ is entered exactly as baud to Hz. So, from here we can compute: $raw\_osnr\_ase=-10\log_{10}(0.0270023)=15.6863~dB$ at 96GHz bandwidth for our 800G channel request.
    - on the other hand, OSNR is universally defined in a standard reference bandwidth of 0.1nm which is 12.5GHz (ITU-T G.697 and IEC 61280-2-9). ASE noise is white noise (flat across frequency), so the amount of noise captured is directly proportional to the measurement bandwidth ($P_{noise}\propto B$). This means, the detection filter is 96.0GHz wide but reference optical window is narrowed to 12.5GHz. This captures much less noise than a 96GHz windows: $\frac{B_{signal}}{B_{ref}}=\frac{96}{12.5}=7.68$ times less. In decibels $10\log_{10} 7.68=+8.8536~dB$, higher OSNR at 0.1nm referenced bandwidth.
    - so, the total $raw\_osnr\_ase\_01nm=15.6863+8.8536=24.5399~dB$. If we don't consider this part, we will compare $15.6863~dB$ with $22~dB$ (OSNR in operational mode) which results the transmission as `Not Feasible`.
    - here we have an interesting point:

        1. the `raw_osnr_ase_01nm = 24.5399` we computed was for $k=32^{th}$ channel at $f_{32}$
        2. if we compute the same for $k=32^{th}$ channel at $f_{32}$, we get $\text{raw\_snr\_01nm} = 15.6209 + 8.8536 = \mathbf{24.4745\text{ dB}}$

        > [!NOTE]
        > **Why Channel 30 is Worst-Case GSNR while Channel 32 is Worst-Case OSNR:**  
        >
        > - **Channel 32 ($195.0125\text{ THz}$)** sits at the outer edge of the comb: it suffers the highest photon energy $h \cdot f$ and Raman tilt (worst OSNR), but has neighbors on only one side, reducing its NLI (`raw_osnr_nli = 34.25 dB`).
        > - **Channel 30 ($194.7875\text{ THz}$)** is an inner channel with full two-sided Cross-Channel Interference from tight 112.5 GHz packing (`raw_osnr_nli = 33.56 dB`). When added to its high ASE noise, its total GSNR is the lowest across the entire spectrum.
        > - This means the channel's central frequency has an impact on the calcualted SNR.
8. ***Nonlinear Interference (NLI) Across 10 Spans (33 Channels):***

    In each of the 10 SSMF spans, GNPy's `NliSolver` computes the Kerr nonlinear interference power $P_\text{NLI}$ (Self-Channel Interference SCI + Cross-Channel Interference XCI) using the Generalized Gaussian Noise (GGN) model with:

    - Nonlinear refractive index $n_2 = 2.6\times 10^{-20}\text{ m}^2/\text{W}$, effective area $A_\text{eff} = 83\times 10^{-12}\text{ m}^2 \implies$ nonlinear coefficient $\gamma = 1.27\text{ W}^{-1}\text{km}^{-1}$  
    - Launch power into fiber core (after 0.5 dB input connector loss): $P_\text{fiber,in} = -2.00 - 0.50 = -2.50\text{ dBm}$ ($0.5623\text{ mW}$)
    - Summing $P_\text{NLI}$ across all 10 spans yields at the worst-case GSNR channel ($k = 30$, $f_{30} = 194.7875\text{ THz}$):

    $$\text{raw\_osnr\_nli} (\text{in 96 GHz signal BW, at } f_{30}) = \mathbf{33.5646\text{ dB}}$$

    - Combining `raw_osnr_ase` and `raw_osnr_nli` via inverse linear addition:

        1. **`raw_snr` (in 96 GHz signal BW, at $f_{30}$):** $-10 \log_{10}\left( 10^{-15.6912 / 10} + 10^{-33.5646 / 10} \right)=-10 \log_{10}(0.0269701 + 0.0004401) = -10 \log_{10}(0.0274102) = \mathbf{15.6209\text{ dB}}$

        2. **`raw_snr_01nm` (in 0.1 nm / 12.5 GHz ref BW, at $f_{30}$)**: $15.6209 + 8.8536 = \mathbf{24.4745\text{ dB}}$
