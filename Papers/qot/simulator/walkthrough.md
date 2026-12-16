# About

This document explains the code written in [helpers.py](./app/helpers.py) and [qot.py](./app/qot.py).

## Question 1

How the topology is translated to `gnpy` in code? For example we have transponders, roadms and edfas. How `gnpy` detected each of these devices and selected the variety? Also, the [eqpt_config.json](./gnpy/test/eqpt_config.json) details all the device capabilities; how `gnpy` loaded this and selected the variety from there?

### Answer 1

When `compute_path()` in `helpers.py:351-358` selects the least-bottleneck path, it passes `selected_path` to `quality_of_transmission()`, which calls `translate_path_to_gnpy_topology()`. In `map_device_to_gnpy_type()` we pass each node name and then check for device type or naming convention that contains words such as `transceiver`, `transponder`, `pop-` or `roadm`. This type of device tracking is not feasible for a universal detection but I will skip proper methods just to save time.

Once the device is detected `qot.py:131-134` returns `vendorA_trx-type1` for transceivers and `default` for ROADMs. The details of these variety is well detailed in `eqpt_config.json`.

## Question 2

From various sources and commercial networks we have seen that, it is possible to propagate a lightpath over 80KM without using an amplifier (EDFA). In commercial networks amplifiers are installed over longhaul communications to amplify the lost energy of light. The question is-why we installed our amplifiers over 62.6 or 60km gap? Why not 65, 70 or even 75?

### Answer 2

We could have installed our amplifiers over a wider spacing, but an 800Gbps lightpath cannot survive once actual fiber spans exceed ~69.6 km with the device types we have available right now. (Specifically, because `qot.py:205` rounds `round(626 / span_target_length)`, a 65 km target still rounds to `round(626/65) = 10` spans of 62.6 km and remains 800Gbps feasible; however, a 70 km target creates 9 spans of 69.56 km and a 75 km target creates 8 spans of 78.25 km, both of which drop below the 24.00 dB GSNR threshold and fall back to `mode 12` at 600Gbps.) Maybe there are advanced techs which make this transmission possible with fewer EDFAs. The mathematical proof answers so many questions. So, we will not see the mathematical calculation here. The length is specified in `qot.py:142` and `qot.py:289` as `span_target_length: float = 62.6`. So, in our simulation from `London` to `Paris` we are dividing the line into $626/62.6=10$ spans, with $9$ in-line amplifiers between them (plus 1 Booster EDFA at `London` and 1 Preamp EDFA at `Paris`, for 11 EDFAs in total).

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

    - mode 6 says the minimum `OSNR/GSNR` to use this mode is `22dB`
    - we have a `sys_margins: 2` specified in `eqpt_config.json:333` under `SI`. `SI` defines **Spectral Information** used for the transmission and margin is the system design penalty.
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

4. ***cost:*** for now this is irrelevant to us. But, just to put a note, it references cost unit (CU) and the unit can be anything preferable.

## Question 4

Considering a request of 800Gbps `pop-london` to `pop-paris`, show the calculation in detail and decide whether the communication is feasible or not?

Right now we have a topology with `2 transponders` and `2 roadms`. There are several path combinations from `u` to `v`. We will consider one path to perform this simulation. Consider the following configuration of the topology:

- from `pop` to the first `roadm`, the distance is short and doesn't require any amplifier.
- from the first `roadm` to second, the distance is `626` kilometers and we divided it into $626/62.6=10$ fiber spans with $9$ in-line amplifiers in between (plus 1 Booster EDFA after `london` and 1 Preamp EDFA before `paris`, totaling 11 EDFAs). **Which type of EDFA is chosen?** That will be a separate hierarchical question.
- `SSMF` fiber is selected
- `SI` (Spectral Information) for our full 4.8 THz C-band scenario (`191.3–196.1 THz`; note that the legacy `eqpt_config.json` and `qot.py` currently still have `195.1e12` / 3.8 THz until updated):

    ```json
    {
        "f_min": 191.3e12,
        "baud_rate": 32e9,
        "f_max": 196.1e12,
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

    Which amplifier we choose depends on the loss per span. Since we divided $626$ km into $626/62.6=10$ spans, the loss per span is $LOSS_{span}=(\alpha_{fiber}\times LENGTH_{span})+CONNECTOR\text{-}LOSS_{in/out}=(0.2\times 62.6)+0.5+0.5=13.52~dB$.

    Since the loss is less than or equal to $16~dB$ (checked in `resolve_edfa_variety()` at `qot.py:115`, matching `std_low_gain`'s `gain_flatmax = 16` in `eqpt_config.json`), we have chosen `std_low_gain` type of EDFA.

2. ***Complete list of components and their type:***

    - Transceiver: vendorA_trx-type1
    - ROADM: default
    - Span: 10
    - Fiber Type: SSMF
    - Amplifier: 9 in-line EDFAs of type `std_low_gain` (plus 1 Booster EDFA and 1 Preamp EDFA auto-inserted by GNPy, also selected as `std_low_gain` = 11 total)

3. ***Choosing the transceiver operational mode:***

    Candidate operational modes are filtered to keep $bitrate_{op\text{-}mode} \leq requested$ (`qot.py:365`), then sorted by highest bitrate first and lowest baud rate second (`qot.py:374-377`). Each mode is evaluated in order until one satisfies the transmission threshold. For our 800Gbps request, the first matching candidate from the sorted list is:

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

    From these attributes we are going to use: `baud_rate`, `OSNR`, `roll_off`, `tx_osnr`, and `min_spacing`.

4. ***Determining the bandwidth and dynamic spacing of the channel:***

    - Signal optical bandwidth: $B_r = baud\_rate \times (1+\beta) = 96 \times 1.15 = 110.40~GHz$.
    - Required ITU-T flex-grid slots ($12.5~GHz$ granularity): $M = \lceil B_r / 12.5 \rceil = \lceil 110.40 / 12.5 \rceil = \lceil 8.832 \rceil = 9$ slots ($9 \times 12.5 = 112.5~GHz$).
    - Dynamic channel spacing (`calculate_mode_spacing()` in `qot.py:74-91`): $\Delta f = \max(50~GHz,\; M \times 12.5~GHz,\; min\_spacing) = \max(50,\; 112.5,\; 112.5) = 112.5~GHz$. (For `mode 6`, $M \times 12.5$ happens to equal `min_spacing`, whereas for other modes like `mode 5` at 66 Gbaud, $M \times 12.5 = 87.5~GHz > min\_spacing = 75~GHz$.)

5. ***Preparing the network (`WDM-Comb` ) / Reference Channel:***

    In `GNPy` the network is auto-designed (`design_network()`) with a reference number of channels. In this simulation I use `50GHz` spacing (taken from the `SI` in `eqpt_config`) to generate the reference `WDM` comb. As we are considering the full `4.8 THz` C-BAND (`191.3–196.1 THz`) for this simulation, this spacing creates $4800/50=96$ channels. While in-line EDFA positions and variety (`std_low_gain`) come from our span expansion and span loss, `design_network()` uses this 96-channel reference comb to select the Booster and Preamp amplifier varieties, compute target launch power offsets ($\Delta_p$) and amplifier gains, and verify that even at full 96-channel capacity ($10\log_{10}(96) + (-2.0~dBm) = 17.82~dBm$), total power stays safely below the EDFA saturation limit ($p_{max} = 23~dBm$). For real commercial propagation, wider channels result in fewer than 96 channels on the fiber, so in [qot.py](./app/qot.py) the network is designed first using the 50 GHz reference comb and then evaluated using dynamic per-mode channel spacing for each lightpath establishment.

6. ***Amplifier Gain, Launch Power ($\Delta_p$), and Noise Figure (NF) Design:***

    Previously we have already calculated $LOSS_{span}=13.52~dB$, and GNPy uses two predefined auto-design constants:

    - $power\_slope = 0.3~(\approx 1/3)$, because $P_{NLI}$ grows as $P^3$ (3 dB of NLI per 1 dB of power) while $P_{ASE}$ is independent of $P$. Every $+3~dB$ increase in span loss requires $+1~dB$ (1/3 of 3 dB) of additional launch power to maintain the optimal `2:1` ratio between ASE noise and NLI noise.
    - $span\_loss\_ref = 20.0~dB$: in standard terrestrial `DWDM` engineering, the nominal $0.0~dBm$ ($1~mW$) per-channel reference power ($SI.power\_dbm = 0$) is calibrated for a standard $95\text{--}100~km$ SSMF span ($95~km \times 0.20~dB/km + 1.0~dB\text{ connectors} = 20.0~dB$ loss). Any span with less than $20.0~dB$ loss (like our $62.6~km$ span with $13.52~dB$ loss) needs less launch power ($\Delta_p = 0.3 \times (13.52 - 20.0) = -1.944~dB \rightarrow -2.0~dB$) so it doesn't waste margin on excess nonlinear interference.
    - $\Delta_p = round\_to\_0.5((13.52 - 20.0) \times 0.3) = round\_to\_0.5(-1.944) = -2.0~dB$. Relative to $P_{ref} = 0.0~dBm$, this means every fiber span is launched at $P_{out} = 0.0 + (-2.0) = -2.0~dBm$ per channel.
    - We need $9$ in-line `EDFAs` and two more as `Booster` and `Preamp` (11 EDFAs in total).
    - **Booster**: when the light leaves the first `ROADM` and enters `Booster` ($P_{in}$), it is attenuated to $-20.0~dBm/ch$ (`target_pch_out_db = -20` in `eqpt_config`). The target output power is $P_{out} = -2.0~dBm$. Required gain is $G_{booster} = P_{out} - P_{in} = -2.0 - (-20.0) = +18.0~dB$. Even though `std_low_gain` has `gain_flatmax = 16.0 dB`, GNPy allows extended gain up to $16.0 + 2.5 = 18.5~dB$ (`target_extended_gain = 2.5` in `Span` of `eqpt_config.json`), so `std_low_gain` delivers $18.0~dB$ without saturating and exits into Span 1 at $-2.0~dBm$ launch power.
    - ***In-line***: we already calculated span loss as $13.52~dB$. So, each channel enters the span at $-2.0~dBm$ and experiences $13.52~dB$ loss, arriving at the in-line EDFA with $P_{in} = -2.0 - 13.52 = -15.52~dBm$. To restore $-2.0~dBm$ launch power, we need a gain of $G_{in\text{-}line} = P_{out} - P_{in} = -2.0 - (-15.52) = +13.52~dB$. Each of the 9 in-line `EDFAs` performs this amplification before the signal traverses Span 10 and enters the final `Preamp` amplifier.
    - ***Preamp***: after Span 10, $P_{in} = -2.0 - 13.52 = -15.52~dBm$, and because the next element is a `ROADM`, GNPy sets $\Delta_p = 0.0~dB$ ($P_{out} = 0.0~dBm$, not $-2.0~dBm$). So, $G_{preamp} = 0.0 - (-15.52) = +15.52~dB$.
    - ***Noise Figures (NF)***:
        1. $nf1 = 6.2916~dB$, $nf2 = 6.5916~dB$, $\Delta_{p\text{-}NF} = 2.6157~dB$ are **computed** from `(gain_min=8, gain_flatmax=16, nf_min=6.5, nf_max=11.0)` by `estimate_nf_model()` in `science_utils.py:691-734` (called from `json_io.py:285-286`). **The two $\Delta_p$ parameters are completely different and belong to two different contexts** (link launch-power offset vs. internal 2-stage EDFA coil gain split).
        2. $\Delta_{g\text{-}NF} = \max(gain\_flatmax - G,\; 0)$
        3. $g1a = G - \Delta_{p\text{-}NF} - \Delta_{g\text{-}NF}$ is the `First-stage gain minus internal mid-stage VOA (variable optical attenuator) attenuation`.
        4. $NF = 10 \cdot \log_{10}\!\left( 10^{nf1 / 10} + 10^{nf2 / 10} / 10^{g1a / 10} \right)$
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

    At each EDFA, `Edfa.noise_profile()` generates input-referred Amplified Spontaneous Emission (ASE) noise power over the signal baud rate $R_s = 96.0\times 10^9~Hz$, and the equation to calculate this noise is:

    $$P_{ASE,in}(k) = h \cdot R_s \cdot f_k \cdot 10^{(NF / 10)}$$

    Where:

    - Planck's constant, $h = 6.62607015\times 10^{-34}~J\cdot s$
    - channel index, $k \in \{0, 1, \dots, 41\}$ ($\lfloor 4800/112.5 \rfloor = 42$ channels for our single-demand 800Gbps baseline)$\rightarrow$**multi-granularity discussed below**
    - symbol rate, $R_s$
    - central frequency of $k^{th}$ channel, $f_k = f_{min} + (k + 1)\cdot \Delta f$
    - noise figure, $NF$

    - ***Why we divided the whole frequency range by $112.5~GHz$ ($800~Gbps\rightarrow 96~Gbaud\rightarrow 112.5~GHz$) for this demand, and how multi-granularity fits in?***

        If we go back to the $5^{th}$ point—in that step we generated a reference `WDM` comb of $96$ channels based on $50~GHz$ spacing (from `SI` in `eqpt_config`). This evaluates the worst-case amplifier loading where the whole fiber is filled at maximum channel count, allowing GNPy's auto-design to size/select the amplifiers (`std_low_gain` / `std_medium_gain` / `std_high_gain`) and ensure they do not saturate (because in TeraFlow topology we don't have the amplifiers set up).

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
            ***Answer:*** For simulation simplicity, every channel is launched at the exact same power (e.g., $-2.0~dBm \approx 0.63~mW$), regardless of whether it is a $50~GHz$ channel or a $112.5~GHz$ channel. A $50~GHz$ channel ($32~Gbaud$) spreads its $0.63~mW$ across $\approx 36.8~GHz$ of optical bandwidth, whereas a $112.5~GHz$ channel ($96~Gbaud$) spreads the same $0.63~mW$ across $110.4~GHz$ of occupied signal bandwidth inside its $112.5~GHz$ slot (3 times wider). Because both carry the same total power, their 0.1 nm OSNR is identical, **but** the 800G ($96~Gbaud$) channel captures $3\times$ more in-band ASE noise across its receiver bandwidth—suffering a $10\log_{10}(96/32) = 4.77~dB$ lower **in-band SNR** (which appears in `eqpt_config.json` as a higher required 0.1 nm OSNR, e.g., $15~dB$ for 96 Gbaud DP-QPSK vs. $11~dB$ for 32 Gbaud DP-QPSK). ***This strategy is called Constant Channel Power - CCP***.

            But, in modern flex-grid networks we scale each channel's power in proportion to its baud rate or bandwidth: $P_{ch}~(dBm)=P_{ref}+10\log_{10}(baud\text{-}rate / reference~baud\text{-}rate)$. With a 32 Gbaud (50 GHz) channel launched at $-2.0~dBm$ as reference, the offset is $10\log_{10}(96/32) = +4.77~dB$, giving $P_{ch} = -2.0 + 4.77 = +2.77~dBm$. Through this, all channels—regardless of their granularity—now have the exact same Power Spectral Density (in $mW/GHz$), so all achieve balanced in-band SNRs. It is important to note that ***the EDFA does not set individual channel powers***. The EDFA is `colorblind`: it amplifies all optical frequencies that enter it with a uniform gain profile. It cannot selectively amplify $112.5~GHz$ channels more than $50~GHz$ channels. The ROADM WSS (Wavelength Selective Switch) sets the power. Inside each ROADM, the WSS contains per-wavelength micro-attenuators (Liquid Crystal on Silicon - LCoS) which:

            - attenuates the 50 GHz channel down to $-20.0~dBm$ at ROADM egress (leading to $-2.0~dBm$ fiber launch after the Booster)
            - allows the 112.5 GHz channel to pass with $4.77~dB$ less attenuation at $-15.23~dBm$ at ROADM egress (leading to $+2.77~dBm$ fiber launch after the Booster)
            - In GNPy and `eqpt_config.json`, this is configured either per mode via `equalization_offset_db` (e.g., `+4.77` on `mode 6`) or globally on the ROADM via `target_psd_out_mWperGHz` (e.g., $3.125\times 10^{-4}~mW/GHz$) inside `Roadm.propagate()` (`elements.py:554-615`).

            ***This strategy is called Constant Power Spectral Density - C-PSD***. In my test simulation, I used CCP, but for multi-granularity networks we can use C-PSD. ***How much does it change the results for our 800Gbps worked example***?

            Under our 4.8 THz `CCP` baseline, we get $GSNR = 24.15~dB$ (margin $+0.15~dB$). If we switch to true ROADM-level `C-PSD` (`equalization_offset_db = +4.77 dB` or `target_psd_out_mWperGHz = 3.125e-4 mW/GHz`), GNPy yields $GSNR = \mathbf{26.97~dB}$ (a margin of $\mathbf{+2.97~dB}$), a much healthier buffer against aging and temperature fluctuations:

            | Metric (4.8 THz, 42 ch) | CCP | C-PSD | Change |
            | --- | --- | --- | --- |
            | `raw_osnr_ase` (96 GHz, worst ch) | $15.67~dB$ ($k=39$) | $20.46~dB$ ($k=29$) | $+4.79~dB$ ($+4.77~dB$ power $+ 0.02~dB$ lower $f$) |
            | `raw_osnr_nli` (96 GHz, worst ch) | $33.34~dB$ ($k=39$) | $23.52~dB$ ($k=29$) | $\approx -9.54~dB$ ($P_{NLI}\propto P^3 \Rightarrow SNR_{NLI}\propto P^{-2}$) |
            | Tx + 2×ROADM floor | $35.88~dB$ | $35.88~dB$ | fixed penalty floor |
            | Worst-case GSNR channel | $k=39$ ($195.800~THz$, ASE-limited) | $k=29$ ($194.675~THz$, balanced ASE+NLI) | shifts inward as NLI grows |
            | Final GSNR / Margin | $24.15~dB$ / $+0.15~dB$ | $\mathbf{26.97~dB}$ / $\mathbf{+2.97~dB}$ | $+2.82~dB$ net gain (not $+4.77~dB$) |

            Under C-PSD, the line noise ratio becomes $1/SNR_{ASE} : 1/SNR_{NLI} \approx 2.03 : 1$—right on the theoretical $2:1$ optimum—whereas under CCP it was $59:1$ (heavily ASE-limited).
        - For the single-demand baseline calculation below, because the network is currently empty (greenfield), we use **Full-Load (Fully-Filled Spectrum) Planning** where we fill the 4.8 THz C-band with 42 copies of the 800G demand to test whether it survives worst-case full spectrum loading. *(Note: in GNPy's `eqpt_config.json:221`, the `Span.EOL` field is a separate per-span fiber aging loss margin, currently set to `0 dB`.)*
        - Later, when the network is live and carries mixed-granularity channels (partially or almost full), we switch to `Upgrade Modeling`, where we feed the exact live heterogeneous spectrum into GNPy (e.g., channel 1 at 50 GHz, channel 2 at 75 GHz, channel 3 at 112.5 GHz, etc.) using `create_arbitrary_spectral_information()`. It computes the exact Cross-Channel Interference (XCI) generated by those actual neighbor channels. ***This is a decision we can drive from ONOS/TeraFlow, and it will change the final results*** (depending on live occupancy and neighbor granularities).

        ```python
        live_spectrum = create_arbitrary_spectral_information(
            frequency=[192.10e12, 193.00e12, 194.50e12],     # Real carrier frequencies (Hz)
            pch=[       1.0e-3,    1.0e-3,     1.0e-3],      # Required: per-channel optical powers (W)
            slot_width=[50.0e9,   75.0e9,    112.5e9],       # Real granularities (Hz)
            baud_rate=[ 32.0e9,   66.0e9,     96.0e9],       # Real symbol rates (Hz)
            tx_power=[  1.0e-3,    1.0e-3,     1.0e-3],      # Real launch powers (1 mW / 0 dBm)
            tx_osnr=[   40.0,      40.0,       40.0],        # Real transmitter OSNRs (dB)
            roll_off=0.15
        )
        ```

        When GNPy propagates this arbitrary multi-granularity spectrum, it calculates actual Nonlinearity (XCI) and, if enabled (`RamanParams.flag = True`), Stimulated Raman Scattering (SRS) more precisely. For any Channel Under Test (CUT) $i$ and interfering pump channel $j$ with arbitrary symbol rates $R_{s,i}$ and $R_{s,j}$ and launch powers $P_i(s)$ and $P_j(s)$ into span $s$, the Cross-Channel Interference power is $P_{\text{XCI}, i} = \sum_{s=1}^{N_{\text{span}}} \sum_{\substack{j=1 \\ j \neq i}}^{N_{\text{ch}}} P_i(s) P_j^2(s) \cdot \eta_{\text{XCI}, ij}(s)$. Under GNPy's closed-form Gaussian Noise (GN) model (`science_utils.py:437-455`), the heterogeneous XCI efficiency coefficient $\eta_{\text{XCI}, ij}$ (in $W^{-2}$) is given in its exact hyperbolic arcsine representation by:

        $$\eta_{\text{XCI}, ij} = \frac{8}{27} \frac{\gamma^2 L_{\text{eff}}^2}{\pi |\beta_2| L_{\text{eff,a}} R_{s,j}^2} \left[ \operatorname{arcsinh}\left( \pi^2 L_{\text{eff,a}} |\beta_2| R_{s,i} \left(\Delta f_{ij} + \frac{R_{s,j}}{2}\right) \right) - \operatorname{arcsinh}\left( \pi^2 L_{\text{eff,a}} |\beta_2| R_{s,i} \left(\Delta f_{ij} - \frac{R_{s,j}}{2}\right) \right) \right]$$

        And in its high-dispersion logarithmic approximation (valid when the `arcsinh` arguments are $\gg 1$, where $R_{s,i}$ cancels inside the logarithm):

        $$\eta_{\text{XCI}, ij} \approx \frac{8}{27} \frac{\gamma^2 L_{\text{eff}}^2}{\pi |\beta_2| L_{\text{eff,a}} R_{s,j}^2} \ln\left( \frac{\Delta f_{ij} + \frac{R_{s,j}}{2}}{\Delta f_{ij} - \frac{R_{s,j}}{2}} \right)$$

        Where $\gamma$ is the fiber nonlinear coefficient, $\beta_2$ is the group velocity dispersion parameter, $\Delta f_{ij} = |f_i - f_j|$ is the frequency separation between channels $i$ and $j$, $R_{s,i}$ and $R_{s,j}$ are their respective symbol rates, $L_{\text{eff}} = \frac{1 - e^{-\alpha L}}{\alpha}$ is the span effective length, $L_{\text{eff,a}} = \frac{1}{\alpha}$ is the asymptotic effective length, and $\alpha$ is the fiber attenuation coefficient in nepers per meter.

        >[!QUESTION]
        > ***What are the significant parameters that change final calculated GSNR***?
        > Effective fiber length ($L_{eff}$), Fiber attenuation ($\alpha$), Channel frequency separation ($\Delta f_{ij}$), Symbol rate of pump channel ($R_{s,j}$), Channel launch power ($P_i$, $P_j$). GNPy computes all of these for us, provided we specify whether we are running Full-Load Planning or live Upgrade Modeling with real channel parameters. ***I think we will need live telemetry if we consider Upgrade Modeling instead of Full-Load Planning***.
    - Since every span loss is compensated by the next amplifier's gain, the inverse linear line ASE noise is summed across all 11 amplifiers:

    $$\frac{1}{\text{SNR}_\text{ASE,line}(f_k)} = \sum_{i=1}^{11} \frac{h \cdot R_s \cdot f_k \cdot 10^{\text{NF}_i / 10}}{P_{\text{in,ch},i}}$$

    - Let's compute each term for our 4.8 THz (42-channel) single-demand 800Gbps baseline at the worst-case OSNR channel ($k = 41$ at $f_{41} = 191.3 + 42\times 0.1125 = 196.0250\text{ THz}$, where $h \cdot R_s \cdot f_{41} = 1.24692\times 10^{-8}\text{ W} = -49.0416\text{ dBm}$):

        1. **Booster EDFA (1 amplifier):**

            - $P_{\text{in,ch}} = -20.00\text{ dBm} = 1.00000\times 10^{-5}~W$ (`target_pch_out_db = -20 dBm` at ROADM egress in `eqpt_config.json`)
            - $P_{ASE, in}(41) = 1.24692\times 10^{-8} \times 10^{6.4243 / 10} = 5.47355\times 10^{-8}~W$; where $NF = NF_{booster} = 6.4243~dB$
            - $\text{SNR}_\text{ASE,booster} = \frac{P_{in,ch}}{P_{ASE, in}(41)} = 182.697 = 10\log_{10}(182.697) = +22.6173~dB$
            - $\frac{1}{SNR_{ASE,booster}} = 0.0054735$

        2. **9 In-Line EDFAs:**

            - $NF_{inline} = 6.9137~dB = 10^{6.9137/10} = 4.91331$ (linear)
            - $P_{in, ch} = -15.52~dBm = 2.80543\times 10^{-5}~W$ (launch power $P_{tx,span} = -2.00~dBm$ minus span loss $L_{span} = 13.52~dB$)
            - $P_{ASE, in}(41) = 1.24692\times 10^{-8} \times 4.91331 = 6.12645 \times 10^{-8}~W$
            - For 1 in-line amplifier, $\frac{1}{SNR_{inline}} = \frac{6.12645\times 10^{-8}}{2.80543\times 10^{-5}} = 0.0021838$, and for all 9 of them $\frac{1}{SNR_{inline, 9}} = 0.0021838\times 9 = 0.0196540$

        3. **1 Preamp EDFA (after Span 10):**

            - $NF_{preamp} = 6.5500~dB = 10^{6.5500/10} = 4.51862$ (linear)
            - $P_{in, ch} = -15.52~dBm = 2.80543\times 10^{-5}~W$
            - $P_{ASE, preamp}(41) = 1.24692\times 10^{-8} \times 4.51862 = 5.63428 \times 10^{-8}~W$
            - $\frac{1}{SNR_{preamp}} = \frac{5.63428\times 10^{-8}}{2.80543\times 10^{-5}} = 0.0020083$
    - Total hand sum: $\frac{1}{SNR_{ASE, line}} = 0.0054735 + 0.0196540 + 0.0020083 = 0.0271359$.
    - In digital coherent receivers, to capture the signal without inter-symbol interference (ISI) while rejecting as much noise as possible, the incoming optical signal is passed through a Root-Raised Cosine (RRC) matched filter. According to `Nyquist Signal Theory`, a filter matched to a symbol rate of $R_s$ baud has an effective Noise Equivalent Bandwidth (NEB) equal to $B_{noise} = R_s$. Even though the pulse has a 15% roll-off extending its skirt to 110.4 GHz, the matched filter weights the spectrum such that the total ASE noise power collected by the receiver uses $R_s$ directly in Hz. From the hand sum above we get $raw\_osnr\_ase = -10\log_{10}(0.0271359) = 15.6646~dB$ at 96 GHz bandwidth (GNPy reports **$15.6638~dB$**; the tiny $0.0008~dB$ difference occurs because GNPy's per-channel power includes accumulated ASE, slightly lowering the pure signal fraction at downstream amplifiers).
    - On the other hand, OSNR is universally defined in a standard reference bandwidth of 0.1 nm, which is 12.5 GHz (ITU-T G.697 and IEC 61280-2-9). ASE noise is white noise (flat across frequency), so the amount of noise captured is directly proportional to the measurement bandwidth ($P_{noise}\propto B$). This means the detection filter is 96.0 GHz wide while the reference optical window is narrowed to 12.5 GHz, capturing $\frac{B_{signal}}{B_{ref}} = \frac{96}{12.5} = 7.68$ times less noise—or in decibels, $+10\log_{10}(7.68) = +8.8536~dB$ higher OSNR at 0.1 nm reference bandwidth.
    - So, at $k = 41$, $raw\_osnr\_ase\_01nm = 15.6638 + 8.8536 = \mathbf{24.5174~dB}$ (hand sum: $24.5182~dB$). If we didn't normalize to 0.1 nm, we would compare $15.66~dB$ against $22~dB$ (mode 6's required 0.1 nm OSNR) and falsely reject the transmission as `Not Feasible`.
    - Here we have an interesting point:

        1. The `raw_osnr_ase_01nm = 24.5174 dB` we computed above is for the worst-case OSNR channel ($k = 41$ at $f_{41} = 196.0250~THz$).
        2. If we evaluate the worst-case **GSNR** channel ($k = 39$ at $f_{39} = 195.8000~THz$), its line ASE is $raw\_osnr\_ase = 15.6687~dB$ ($24.5223~dB$ in 0.1 nm), and once NLI (Step 8) is added we get $\text{raw\_snr\_01nm} = 15.5951 + 8.8536 = \mathbf{24.4487\text{ dB}}$.

        > [!NOTE]
        > **Why Channel 39 is Worst-Case GSNR while Channel 41 is Worst-Case OSNR:**  
        >
        > - **Channel 41 ($196.0250\text{ THz}$)** sits at the highest-frequency edge of the 42-channel comb: it suffers the highest photon energy $h \cdot f$ (giving the worst ASE OSNR; note that SRS/Raman tilt is disabled here since `RamanParams.flag = False`), **but** it has neighbors on only one side, reducing its NLI (`raw_osnr_nli = 34.01 dB`).
        > - **Channel 39 ($195.8000\text{ THz}$)** is an inner channel with almost the same high $h \cdot f$ photon energy **plus** full two-sided Cross-Channel Interference from tight 112.5 GHz packing (`raw_osnr_nli = 33.34 dB`). When combined with its ASE noise, its total GSNR is the lowest across the entire 4.8 THz spectrum.
        > - This means a channel's central frequency and position in the comb directly impact its calculated GSNR.
8. ***Nonlinear Interference (NLI) Across 10 Spans (42 Channels, 4.8 THz Baseline):***

    In each of the 10 SSMF spans, GNPy's `NliSolver` computes the Kerr nonlinear interference power $P_\text{NLI}$ (Self-Phase Modulation SPM + Cross-Phase Modulation XPM) using the **closed-form Gaussian Noise (GN) model** (`gn_model_analytic`, eq. 120 of `arXiv:1209.0394`, default in `parameters.py:68`) with:

    - Nonlinear refractive index $n_2 = 2.6\times 10^{-20}\text{ m}^2/\text{W}$ and nominal effective area $A_\text{eff} = 83\times 10^{-12}\text{ m}^2$ (from `eqpt_config.json`; GNPy frequency-scales $A_\text{eff}(f)$ in `parameters.py:430`, yielding $\gamma(f_{39}) = 1.3091\times 10^{-3}\text{ W}^{-1}\text{m}^{-1} = 1.309\text{ W}^{-1}\text{km}^{-1}$ at $f_{39} = 195.8000\text{ THz}$)
    - Launch power into the fiber core (after the $0.5~dB$ input connector loss `con_in` applied in `elements.py:1115-1122` prior to `compute_nli()`): $P_\text{fiber,in} = -2.00 - 0.50 = -2.50\text{ dBm} = -32.50\text{ dBW}$ ($0.5623\text{ mW}$)
    - Summing $P_\text{NLI}$ across all $N_{spans} = 10$ identical spans yields at the worst-case GSNR channel ($k = 39$, $f_{39} = 195.8000\text{ THz}$):

        1. Across $N_{spans}$ identical fiber spans, the total NLI noise power is $P_{NLI} = N_{spans}\times \eta_{1\text{-}span}\times P_{ch}^3$. Dividing the signal power $P_{ch}$ by $P_{NLI}$ gives $SNR_{NLI}$ in linear and dB forms:
        2. $SNR_{NLI} = \frac{P_{ch}}{N_{spans}\times \eta_{1\text{-}span}\times P_{ch}^3} = \frac{1}{N_{spans}\times \eta_{1\text{-}span}\times P_{ch}^2}$
        3. $raw\_osnr\_nli~[dB] = -2 \times P_{ch}[dBW] - 10\log_{10}(\eta_{1\text{-}span}) - 10\log_{10}(N_{spans})$

        Now we compute $\eta_{1\text{-}span}$ and $raw\_osnr\_nli$. First, calculate the 3 fiber constants $L_{eff}, |\beta_2|, \gamma$ for our `SSMF` span ($L = 62.6~km = 62,600~m$, `loss_coef = 0.2 dB/km` as in Step 1):

        1. $\alpha = \frac{0.2\times 10^{-3}}{10\times\log_{10}(e)} = 4.6052\times 10^{-5}~m^{-1}$ ($0.04605~km^{-1}$)
        2. $L_{asymp} = \frac{1}{\alpha} = 21,715~m$ ($21.71~km$)
        3. $L_{eff} = \frac{1 - e^{-\alpha \times L}}{\alpha} = 20,499~m$ ($20.50~km$)
        4. $|\beta_2| = \frac{c \times D}{2\times \pi \times f_{ref}^2} = 2.130\times 10^{-26}~s^2/m$ (from $D = 16.7~ps/(nm\cdot km)$ at $f_{ref} = 193.5~THz$)
        5. $\gamma(f_{39}) = 1.3091\times 10^{-3}~W^{-1}m^{-1}$ (at $f_{39} = 195.8000~THz$, with GNPy's frequency-scaled $A_{eff}$)

        Every channel pair shares the exact same prefactor $K_0$ (for baud rate $B_{ch} = 96\times 10^9~Hz$):

        $$K_0 = \frac{8}{27}\times \frac{\gamma^2\times L_{eff}^2}{\pi \times |\beta_2| \times L_{asymp} \times B_{ch}^2 } = \frac{8}{27}\times \frac{(1.3091 \times 10^{-3})^2 \times (20,499)^2}{\pi \times (2.130 \times 10^{-26}) \times (21,715) \times (96 \times 10^9)^2} = 15.934~W^{-2}$$

        $\eta_{1\text{-}span}$ splits into two dimensionless integrals ($I_{SPM}$ for the channel itself, and $I_{XPM}$ for the surrounding 42-channel WDM comb at spacing $\Delta f = 112.5~GHz$, where channel $k=39$ has $N_{left} = 39$ left neighbors and $N_{right} = 2$ right neighbors, and $B_{ch}/(2\Delta f) = 48/112.5 = 0.4267$):

        1. Self-Phase Modulation: $I_{SPM} = \operatorname{arcsinh}\!\left((\pi^2 / 2) \times |\beta_2| \times L_{asymp} \times B_{ch}^2\right) = \operatorname{arcsinh}(21.035) = 3.740$
        2. Cross-Phase Modulation (exact GN-model log sum over $N_{left} = 39$ and $N_{right} = 2$ neighbors, matching the exact `arcsinh` sum $5.0430$ to $0.01\%$):
           $$I_{XPM} = \sum_{n=1}^{39} \ln\!\left(\frac{n + 0.4267}{n - 0.4267}\right) + \sum_{n=1}^{2} \ln\!\left(\frac{n + 0.4267}{n - 0.4267}\right) = 5.043$$
        3. Total Single-Span NLI Efficiency: $\eta_{1\text{-}span} = K_0 \times (I_{SPM} + I_{XPM}) = 15.934 \times (3.740 + 5.043) = 139.94~W^{-2} \Rightarrow 10\log_{10}(139.94) = 21.460~dB$
        4. Launch power into fiber core in dBW: $P_{ch} = P_{fiber,in} = -2.50~dBm = -32.50~dBW$ (since $0~dBm = -30~dBW$)
        5. Number of spans in dB ($N_{spans} = 10$): $10\log_{10}(10) = 10.000~dB$

        $$\begin{aligned}
        raw\_osnr\_nli_{\text{pure}}~[dB] &= -2 \times P_{ch}[dBW] - 10\log_{10}(\eta_{1\text{-}span}) - 10\log_{10}(N_{spans}) \\
        &= -2 \times (-32.50~dBW) - 21.460~dB - 10.000~dB \\
        &= +65.000~dB - 21.460~dB - 10.000~dB \\
        &= 33.540~dB
        \end{aligned}$$

        6. **ASE-loading correction:** Because GNPy evaluates `compute_nli()` using the *total* channel power (signal + accumulated ASE, `science_utils.py:357-359`), each span $s$ generates $P_{NLI,s} \propto (1 + r_s)^3$ where $r_s = P_{ASE,s}/P_{sig}$ is the accumulated in-band ASE-to-signal ratio entering span $s$. Averaged across the 10 spans, this increases NLI by $10\log_{10}(\text{mean}((1+r_s)^3)) = 0.198~dB$:
           $$raw\_osnr\_nli = 33.540 - 0.198 = \mathbf{33.342~dB} \quad (\text{GNPy exact: }\mathbf{33.3416~dB})$$

    - Combining `raw_osnr_ase` and `raw_osnr_nli` via inverse linear addition at $k = 39$ ($f_{39} = 195.8000~THz$):

        1. **raw_snr** (in 96 GHz signal BW, at $f_{39}$): $-10 \log_{10}\!\left( 10^{-15.6687 / 10} + 10^{-33.3416 / 10} \right) = -10 \log_{10}(0.0271100 + 0.0004633) = -10 \log_{10}(0.0275733) = \mathbf{15.5951\text{ dB}}$
        2. **raw_snr_01nm** (in 0.1 nm / 12.5 GHz ref BW, at $f_{39}$): $15.5951 + 8.8536 = \mathbf{24.4487\text{ dB}}$
9. ***Adding Transceiver and ROADM Noise (Final GSNR, OSNR, and Feasibility):***

    The `raw_snr_01nm` above is the **line-only** value (EDFAs + fiber spans). Before checking feasibility, GNPy's `update_snr()` (`elements.py:234-250`, called in `request.py:466-469`) adds the noise floor of the source transmitter and the two ROADMs (`london` add + `paris` drop):

    - transmitter, $tx\_osnr = 40~dB \Rightarrow 10^{-40/10} = 1.0000\times 10^{-4}$
    - each ROADM, $roadm\_osnr = add\_drop\_osnr + 10\log_{10}(2) = 38 + 3.0103 = 41.0103~dB \Rightarrow 10^{-41.0103/10} = 7.9245\times 10^{-5}$ (`elements.py:681`)
    - combined added penalty, $\frac{1}{SNR_{added}} = 1.0000\times 10^{-4} + 2\times 7.9245\times 10^{-5} = 2.5849\times 10^{-4} \Rightarrow SNR_{added} = 35.8756~dB$

    1. **Final GSNR** (worst channel, $k = 39$ at $f_{39} = 195.8000~THz$): $-10\log_{10}\!\left(10^{-24.4487/10} + 2.5849\times 10^{-4}\right) = 24.1468~dB \implies \mathbf{24.15~dB}$
    2. **Final OSNR** (worst channel, $k = 41$ at $f_{41} = 196.0250~THz$): $-10\log_{10}\!\left(10^{-24.5174/10} + 2.5849\times 10^{-4}\right) = 24.2108~dB \implies \mathbf{24.21~dB}$
    3. **Feasibility Check:** Required threshold $GSNR_{required} = OSNR_{mode} + sys\_margins = 22 + 2 = \mathbf{24.00~dB}$. GNPy evaluates $\operatorname{round}(GSNR - penalties, 2) > GSNR_{required}$ (`request.py:473-474`): $24.15 > 24.00 \implies$ **Feasible**, with a margin of $\mathbf{+0.15~dB}$. *(Note: running the legacy 3.8 THz / 33-channel `qot.py` gives $GSNR = 24.17~dB$, $OSNR = 24.23~dB$, margin $+0.17~dB$.)*
10. Now, the last part is calculating `Fiber Impairments (CD, PMD, and Latency)`.

    1. Chromatic Dispersion, $CD=D \times L_\text{total} \times 10^3 = 1.67\times 10^{-5} \times 626,000 \times 1000 = \mathbf{10454.20\text{ ps/nm}}$, where $D = 1.67\times 10^{-5}\text{ s}/\text{m}^2$ ($16.7\text{ ps}/(\text{nm}\cdot\text{km})$).
    2. Polarization Mode Dispersion (PMD):

        - $\text{pmd\_coef} = 1.265\times 10^{-15}\text{ s}/\sqrt{\text{m}}$ ($0.04\text{ ps}/\sqrt{\text{km}}$)
        - Per-span PMD: $\text{PMD}_\text{span} = 1.265\times 10^{-15} \times \sqrt{62,600} \times 10^{12} = 0.316503\text{ ps}$
        - Accumulated via Root-Sum-Square across 10 spans: $$\text{PMD}_\text{total} = \sqrt{10 \times \text{PMD}_\text{span}^2} = 1.265\times 10^{-15} \times \sqrt{626,000} \times 10^{12} = \mathbf{1.00087\text{ ps}} \implies \mathbf{1.00\text{ ps}}$$
    3. Propagation Latency:
        - Core refractive index $n_1 = 1.468$, speed of light in vacuum $c = 299,792,458\text{ m/s}$
        - Speed of light in SSMF fiber: $v_\text{fiber} = \frac{c}{n_1} = \frac{299,792,458}{1.468} = 204,218,295.64\text{ m/s}$
        - Accumulated linearly across 10 spans ($L_\text{total} = 626,000\text{ m}$): $\text{Latency}_\text{total} = \frac{L_\text{total}}{v_\text{fiber}} \times 1000 = \frac{626,000}{204,218,295.64} \times 1000 = \mathbf{3.06535\text{ ms}} \implies \mathbf{3.065\text{ ms}}$
