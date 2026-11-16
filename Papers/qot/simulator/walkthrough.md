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

    In `GNPy` the network is initialized with a reference number of channels. Based on that reference amplifiers are selected. For example, in this simulation I have used `50GHz` spacing (taken from the `SI` in `eqpt_config`) to generate the `WDM` comb. As we are considering C-BAND only for this simulation, this spacing creates $4800/50=96$ channels. Now the amplifiers will be placed based 96 channels capacity. For real commercial propagation, we can propagate less then 96 channels but more than that will require more powerful amplifiers. So, in [qot.py](./app/qot.py) I have designed the network first using reference channel spacing and then calculated dynamic channel spacing for each lightpath establishment.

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

        1. Booster EDFA (G = 18.00 dB):
            $\Delta_{g-NF}  = max(16.0 - 18.0, 0) = 0.0 dB$
            $g1a = 18.00 - 2.6157 - 0.0 = 15.3843 dB$
            $NF_{booster} = 10 *log10( 10^{0.62916} + 10^{0.65916} / 10^{1.53843} )$
               $= 10* log10( 4.25757 + 4.56205 / 34.5484 )$
               $= 10 * log10( 4.38962 )$
               $= 6.4243 dB$
        2. Each of the 9 In-Line EDFAs (G = 13.52 dB):
            $dg  = max(16.0 - 13.52, 0) = 2.48 dB$
            $g1a = 13.52 - 2.6157 - 2.48 = 8.4243 dB$
            $NF_{inline}  = 10 *log_{10}( 10^{0.62916} + 10^{0.65916} / 10^{0.84243} )$
                    $= 10* log_{10}( 4.25757 + 4.56205 / 6.95711 )$
                    $= 10 * log_{10}( 4.91331 )$
                    $= 6.9137 dB$

        3. Preamp EDFA (G = 15.52 dB):
            $dg  = max(16.0 - 15.52, 0) = 0.48 dB$
            $g1a = 15.52 - 2.6157 - 0.48 = 12.4243 dB$
            $NF_{preamp}  = 10 *log_{10}( 10^{0.62916} + 10^{0.65916} / 10^{1.24243} )$
                $ = 10*log_{10}( 4.25757 + 4.56205 / 17.4755 )$
                $ = 10* log_{10}( 4.51862 )$
                $= 6.5500 dB  $

7. ***Linear ASE Noise Accumulation***
