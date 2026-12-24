# FS — QDD-ZRP-400G (Ciena) Data Sheet

Copyright © 2025 FS.COM All Rights Reserved  
Page 1 of 14

---

## Applications

- Data Center Interconnect
- Metro/Edge Networks

## Features

- Support 100, 200, and 400 Gbps QPSK / 16QAM / PCS-16QAM transmission modes
- Compliant with IEEE 802.3-2018 standard:
  - 4x100GAUI-2, 2x100CAUI-4, 2x200GAUI-4, or 400GAUI-8 electrical interface
  - CEI-56G-PAM4-VSR electrical interface
- OTU4 on OTL4.4
- Compliant with Open ZR+ MSA R1.0, OIF 400ZR OIF-400ZR-01.0, and IEEE 802.3cw R2.3 coherent standard:
  - 400GBASE-ZR optical interface
- Compliant with QSFP-DD Type 2A (Rev 5.0)
- Compliant with QSFP-DD CMIS Rev 5.0, and OIF C-CMIS 1.1
- Support fully C-band tunable single carrier
- Support Data Center Interconnect up to 500 km
- Supports 3 dB channel insertion loss
- 400GbE-ZR Max power consumption 18 W; 400GbE-ZR+ Max power consumption 22.2 W
- Case operating temperature $0^\circ\text{C}$ to $75^\circ\text{C}$
- $\text{I}^2\text{C}$ Interface with digital diagnostic monitoring at rates of $100\text{ kb/s}$, $400\text{ kb/s}$, or $1\text{ Mb/s}$
- Complies with RoHS 2015/863/EU
- Class 1 Laser

## Description

The QSFP-DD Digital Coherent Optics (DCO) transceiver supports multi-rate coherent transmission for metro/regional and data center interconnect applications. On the host side, the module can accommodate either a single IEEE 400GE Ethernet signal or multiple 100GE Ethernet signals ($n=1\dots 4$) that are multiplexed onto a single line interface. On the line side the module supports 400G, 200G, or 100G line interfaces with 60 GBd dual-polarization 16QAM, QPSK modulation, respectively, as well as a 100G line interface with 30 GBd dual-polarization QPSK modulation, as specified by the Open ZR+ MSA.

---

## Product Specifications

### I. Module Characteristic

#### Absolute Maximum Ratings

| Parameter | Symbol | Min. | Max. | Unit | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Storage Temperature | $T_S$ | -40 | 85 | $^\circ\text{C}$ | |
| Supply Voltage | $V_{CC}$ | -0.3 | 3.6 | V | |
| Relative Humidity (non-condensing) | RH | 5 | 95 | % | Non-condensing |
| Control Input Voltage | $V_I$ | -0.3 | 3.6 | V | |
| ESD rating — high speed pins | | -1000 | +1000 | V | |
| ESD rating — all other pins | | -1000 | +1000 | V | Human body model |
| Tx input power damage threshold | | | 14 | dBm | |
| Rx input power damage threshold | | | 14 | dBm | Instantaneous balanced dual polarization signal |

#### Recommended Operating Conditions

| Parameter | Symbol | Min. | Typical | Max. | Unit | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Operating Case Temperature | $T_{OPR}$ | 0 | | 75 | $^\circ\text{C}$ | |
| Operating humidity | | 5 | | 85 | % | Non-condensing |
| Power Supply Voltage | $V_{CC}$ | 3.135 | 3.3 | 3.465 | V | |
| Instantaneous peak current at hot plug | $I_{CC-IP}$ | | | 4000 | mA | |
| Sustained peak current at hot plug | $I_{CC-SP}$ | | | 3300 | mA | |
| Maximum Power Dissipation — 200G-O-31.5 | $P_D$ | | 17.9 | 19.7 | W | Note 1 |
| Maximum Power Dissipation — 100G-O-31.5 | $P_D$ | | 16.8 | 18.6 | W | Note 1 |
| Maximum Power Dissipation — 400G-E-ZR | $P_D$ | | 16.3 | 18.0 | W | Note 1 |
| Maximum Power Dissipation — 400G-E-ZR+ | $P_D$ | | 20.3 | 22.2 | W | Note 2 |
| Maximum Power Dissipation — 400G-E-65 | $P_D$ | | 20.8 | 22.7 | W | Note 2 |
| Maximum Power Dissipation — 200G-E-60 | $P_D$ | | 19.6 | 21.5 | W | Note 2 |
| Maximum Power Dissipation, Low Power Mode | $P_{DLP}$ | | | 3.5 | W | |
| Signalling Rate per Lane 400ZR | SRL | | 59.84375 | | GBaud | 16QAM |
| Two Wire Serial Interface Clock Rate | | | 400 | 1000 | kHz | |
| Power Supply Noise Tolerance (10 Hz – 10 MHz) | | | | 66 | mV | |
| Rx Differential Data Output Load | | | 100 | | $\Omega$ | |
| Operating Distance | | | 80 | 120 | km | |

**Notes:**

1. 400GE client traffic. Typical power represents the highest power at $45^\circ\text{C}$ case. Max power represents the highest power at $75^\circ\text{C}$ case.
2. 4x100GE client mode increases power by 0.5 W.

---

### II. Optical Functional Characteristics

The following tables list the performance specifications for the various functional blocks of the integrated optical transceiver module.

#### Transmitter Optical Specifications

| Parameter | Min | Typ | Max | Unit | Note |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Tx provisionable carrier frequency range | 191.250 | | 196.125 | THz | Note 1 |
| Carrier frequency fine-tuning range | -5 | | 5 | GHz | |
| Carrier frequency fine-tuning step size | 100 | | 100 | MHz | |
| Carrier frequency error | -1.5 | | 1.5 | GHz | EOL |
| Local/In-band OSNR | 40.0 | | | dB/12.5GHz | |
| Global/Out-of-band OSNR | 45.0 | | | dB/12.5GHz | |
| Symbol rate — 200G-O-31.5 | | 31.6 | | GBd | |
| Symbol rate — 100G-O-31.5 | | 31.6 | | GBd | |
| Symbol rate — 400G-E-ZR | | 59.8 | | GBd | |
| Symbol rate — 400G-E-ZR+ | | 60.1 | | GBd | |
| Symbol rate — 400G-E-65 | | 64.6 | | GBd | |
| Symbol rate — 200G-E-60 | | 60.5 | | GBd | |
| Modulated spectral width (-3 dB width) — 200G-O-31.5 | | 31.6 | | GHz | -3 dB width |
| Modulated spectral width (-3 dB width) — 100G-O-31.5 | | 31.6 | | GHz | -3 dB width |
| Modulated spectral width (-3 dB width) — 400G-E-ZR | | 59.8 | | GHz | -3 dB width |
| Modulated spectral width (-3 dB width) — 400G-E-ZR+ | | 60.1 | | GHz | -3 dB width |
| Modulated spectral width (-3 dB width) — 400G-E-65 | | 64.6 | | GHz | -3 dB width |
| Modulated spectral width (-3 dB width) — 200G-E-60 | | 60.5 | | GHz | -3 dB width |
| Modulated spectral width (-10 dB width) — 200G-O-31.5 | | 33.9 | | GHz | -10 dB width |
| Modulated spectral width (-10 dB width) — 100G-O-31.5 | | 33.9 | | GHz | -10 dB width |
| Modulated spectral width (-10 dB width) — 400G-E-ZR | | 64.3 | | GHz | -10 dB width |
| Modulated spectral width (-10 dB width) — 400G-E-ZR+ | | 64.6 | | GHz | -10 dB width |
| Modulated spectral width (-10 dB width) — 400G-E-65 | | 69.3 | | GHz | -10 dB width |
| Modulated spectral width (-10 dB width) — 200G-E-60 | | 62.7 | | GHz | -10 dB width |
| Modulated spectral width (-20 dB width) — 200G-O-31.5 | | 35.0 | | GHz | -20 dB width |
| Modulated spectral width (-20 dB width) — 100G-O-31.5 | | 35.0 | | GHz | -20 dB width |
| Modulated spectral width (-20 dB width) — 400G-E-ZR | | 66.4 | | GHz | -20 dB width |
| Modulated spectral width (-20 dB width) — 400G-E-ZR+ | | 66.7 | | GHz | -20 dB width |
| Modulated spectral width (-20 dB width) — 400G-E-65 | | 71.6 | | GHz | -20 dB width |
| Modulated spectral width (-20 dB width) — 200G-E-60 | | 63.8 | | GHz | -20 dB width |
| Tx Spectral Shaping — 200G-O-31.5 | | | | RRC | Fixed |
| Tx Spectral Shaping — 100G-O-31.5 | | 0.125 | | RRC | Fixed |
| Tx Spectral Shaping — 400G-E-ZR | | 0.125 | | RRC | Fixed |
| Tx Spectral Shaping — 400G-E-ZR+ | | 0.125 | | RRC | Fixed |
| Tx Spectral Shaping — 400G-E-65 | | 0.125 | | RRC | Fixed |
| Tx Spectral Shaping — 200G-E-60 | | 0.0625 | | RRC | Fixed |
| Laser Linewidth | | | 150 | kHz | |
| Tx DC I-Q offset | | | -26 | dB | |
| Tx I-Q instantaneous offset | | | -20 | dB | |
| Tx I-Q power imbalance | | | 1 | dB | |
| Tx I-Q orthogonality | -3 | | 3 | deg | |
| Tx X-Y power imbalance | | | 1.5 | dB | |

**Notes:**

1. All grids specified in CMIS are supported.

#### Transmitter Optical Power Specifications

| Parameter | Min | Typ | Max | Unit | Note |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Tx provisionable output power range — 200G-O-31.5 | -13 | | -9 | dBm | |
| Tx provisionable output power range — 100G-O-31.5 | -13 | | -9 | dBm | |
| Tx provisionable output power range — 400G-E-ZR | -13 | | -9 | dBm | |
| Tx provisionable output power range — 400G-E-ZR+ | -13 | | -9 | dBm | |
| Tx provisionable output power range — 400G-E-65 | -13 | | -11 | dBm | |
| Tx provisionable output power range — 200G-E-60 | -13 | | -11 | dBm | |
| Tx provisionable output power step size | | 0.1 | | dB | |
| Tx total output power monitor accuracy — 400G-E-ZR | -0.7 | | 0.7 | dB | Note 1 |
| Tx total output power monitor accuracy — All other modes | -1.0 | | 1.0 | dB | |
| Output power stability | -0.5 | | 0.5 | dB | Note 2 |
| Output power enable time | | | 4 | s | Note 3 |
| Output power during blanking | | | -20 | dBm | |
| Output power disable time | | | 100 | ms | Note 4 |
| Tx optical return loss | 20 | | | dB | |
| Tolerable optical reflection | | | -27 | dB | |

**Notes:**

1. Output power monitor accuracy and output power tuning accuracy are equivalent.
2. Stability is defined as variation over time at a fixed temperature and wavelength.
3. Time to reach 90% of steady-state optical power upon de-assertion of Tx disable.
4. Time to reach output power during blanking upon assertion of Tx disable.

#### Receiver Optical Specifications

| Parameter | Min | Typ | Max | Unit | Note |
| :--- | :--- | :--- | :--- | :--- | :--- |
| ROSNR — 200G-O-31.5 | | | 19.1 | dB/12.5GHz | Note 1 |
| ROSNR — 100G-O-31.5 | | | 11.1 | dB/12.5GHz | Note 1 |
| ROSNR — 400G-E-ZR | | | 24.8 | dB/12.5GHz | Note 1 |
| ROSNR — 400G-E-ZR+ | | | 22.4 | dB/12.5GHz | Note 1 |
| ROSNR — 400G-E-65 | | | 20.6 | dB/12.5GHz | Note 1 |
| ROSNR — 200G-E-60 | | | 14.0 | dB/12.5GHz | Note 1 |
| Minimum Rx channel input power for no ROSNR power penalty — 200G-O-31.5 | | -7.5 | | dBm | Note 2 |
| Minimum Rx channel input power for no ROSNR power penalty — 100G-O-31.5 | | -7.5 | | dBm | Note 2 |
| Minimum Rx channel input power for no ROSNR power penalty — 400G-E-ZR | | N/A | | dBm | Note 2 |
| Minimum Rx channel input power for no ROSNR power penalty — 400G-E-ZR+ | | -6.0 | | dBm | Note 2 |
| Minimum Rx channel input power for no ROSNR power penalty — 400G-E-65 | | -6.0 | | dBm | Note 2 |
| Minimum Rx channel input power for no ROSNR power penalty — 200G-E-60 | | -6.0 | | dBm | Note 2 |
| Minimum Rx input power for 1 dB ROSNR power penalty — 200G-O-31.5 | | -16 | | dBm | |
| Minimum Rx input power for 1 dB ROSNR power penalty — 100G-O-31.5 | | -23 | | dBm | |
| Minimum Rx input power for 1 dB ROSNR power penalty — 400G-E-ZR | | -14 | | dBm | |
| Minimum Rx input power for 1 dB ROSNR power penalty — 400G-E-ZR+ | | -13 | | dBm | |
| Minimum Rx input power for 1 dB ROSNR power penalty — 400G-E-65 | | -14 | | dBm | |
| Minimum Rx input power for 1 dB ROSNR power penalty — 200G-E-60 | | -22 | | dBm | |
| Rx sensitivity — 200G-O-31.5 | | -23 | | dBm | Note 3 |
| Rx sensitivity — 100G-O-31.5 | | -30 | | dBm | Note 3 |
| Rx sensitivity — 400G-E-ZR | | -18 | | dBm | Note 3 |
| Rx sensitivity — 400G-E-ZR+ | | -19 | | dBm | Note 3 |
| Rx sensitivity — 400G-E-65 | | -20 | | dBm | Note 3 |
| Rx sensitivity — 200G-E-60 | | -26 | | dBm | Note 3 |
| PMD tolerance (mean) — 200G-O-31.5 | | 50 | | ps | All other modes: ROSNR penalty < 0.1 dB |
| PMD tolerance (mean) — 100G-O-31.5 | | 50 | | ps | All other modes: ROSNR penalty < 0.1 dB |
| PMD tolerance (mean) — 400G-E-ZR | | 10 | | ps | 400G-E-ZR: ROSNR penalty < 0.5 dB |
| PMD tolerance (mean) — 400G-E-ZR+ | | 50 | | ps | All other modes: ROSNR penalty < 0.1 dB |
| PMD tolerance (mean) — 400G-E-65 | | 50 | | ps | All other modes: ROSNR penalty < 0.1 dB |
| PMD tolerance (mean) — 200G-E-60 | | 50 | | ps | All other modes: ROSNR penalty < 0.1 dB |
| SOP tracking — 200G-O-31.5 | | 300 | | krad/s | < 1.0 dB ROSNR penalty |
| SOP tracking — 100G-O-31.5 | | 1500 | | krad/s | < 2.0 dB ROSNR penalty |
| SOP tracking — 400G-E-ZR | | 50 | | krad/s | < 0.5 dB ROSNR penalty |
| SOP tracking — 400G-E-ZR+ | | 300 | | krad/s | < 1.0 dB ROSNR penalty |
| SOP tracking — 400G-E-65 | | 300 | | krad/s | < 1.0 dB ROSNR penalty |
| SOP tracking — 200G-E-60 | | 1500 | | krad/s | < 2.0 dB ROSNR penalty |
| PDL tolerance (peak) — 200G-O-31.5 | | 5.4 | | dB | < 2.4 dB ROSNR penalty |
| PDL tolerance (peak) — 100G-O-31.5 | | 5.4 | | dB | < 2.4 dB ROSNR penalty |
| PDL tolerance (peak) — 400G-E-ZR | | 3.5 | | dB | < 1.3 dB ROSNR penalty |
| PDL tolerance (peak) — 400G-E-ZR+ | | 5.4 | | dB | < 2.4 dB ROSNR penalty |
| PDL tolerance (peak) — 400G-E-65 | | 5.4 | | dB | < 2.4 dB ROSNR penalty |
| PDL tolerance (peak) — 200G-E-60 | | 5.4 | | dB | < 2.4 dB ROSNR penalty |
| CD tolerance — 200G-O-31.5 | -120 | | 120 | ns/nm | < 0.5 dB ROSNR penalty |
| CD tolerance — 100G-O-31.5 | -120 | | 120 | ns/nm | < 0.5 dB ROSNR penalty |
| CD tolerance — 400G-E-ZR | -2.4 | | +2.4 | ns/nm | < 0.5 dB ROSNR penalty |
| CD tolerance — 400G-E-ZR+ | -60 | | +60 | ns/nm | < 0.5 dB ROSNR penalty |
| CD tolerance — 400G-E-65 | -60 | | +60 | ns/nm | < 0.5 dB ROSNR penalty |
| CD tolerance — 200G-E-60 | -60 | | +60 | ns/nm | < 0.5 dB ROSNR penalty |
| Adjacent Channel Crosstalk ROSNR Penalty — 400G-E-ZR | | | 0.1 | dB | |

**Notes:**

1. ROSNR test conditions as follows (unless stated otherwise):
   - Back-to-back, single wavelength present.
   - No dispersion.
   - Rx signal power $> -6\text{ dBm}$.
   - Tx power provisioned to $-12\text{ dBm}$.
   - No PDL other than the Module itself.
   - PMD/DGD $\le 2\text{ ps}$ mean.
   - $5\text{ krad/s}$ rate of change of SOP.
   - ROSNR is defined to be constant across all frequency channels. At different wavelength, ROSNR is defined by:
     $$\text{OSNR}_{\text{linear\_per\_0.1nm}}(\lambda) = \text{OSNR}_{\text{linear\_per\_12.5GHz}} \times \left(\frac{\lambda_0}{\lambda\text{ nm}}\right)^2$$
     where $\lambda_0 = \sqrt{c / 12.5\text{ GHz}} = 1548.65735\text{ nm}$.
   - Noise bandwidth of $0.1\text{ nm} = 12.5\text{ GHz}$ at $1548.65735\text{ nm}$.
2. No ROSNR Rx power penalty across plug population obtained at greater than or equal to the maximum of this value. 400ZR ROSNR is valid over the stated Rx Input power range.
3. Error free performance @ OSNR $> 35\text{ dB/12.5GHz}$.

#### Receiver Optical Power Specifications

| Parameter | Min. | Typical | Max. | Unit | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Rx operating input power range — 200G-O-31.5 | -23 | | 5 | dBm | Note 1 |
| Rx operating input power range — 100G-O-31.5 | -30 | | 5 | dBm | Note 1 |
| Rx operating input power range — 400G-E-ZR | -12 | | 0 | dBm | Note 1 |
| Rx operating input power range — 400G-E-ZR+ | -19 | | 5 | dBm | Note 1 |
| Rx operating input power range — 400G-E-65 | -20 | | 5 | dBm | Note 1 |
| Rx operating input power range — 200G-E-60 | -26 | | 5 | dBm | Note 1 |
| Rx input power monitor range | -32 | | 5 | dBm | |
| Rx total input power monitor accuracy — For [-22, 5] dBm | -2.0 | | 2.0 | dB | |
| Rx total input power monitor accuracy — For [-32, -22] dBm | -3.0 | | 3.0 | dB | |
| Rx signal power monitor accuracy | -3.0 | | 3.0 | dB | |
| Rx input power transient tolerance | -4.0 | | 4.0 | dB | Note 2 |
| Rx optical return loss | -22 | | | dB | 400ZR compliant input signal |
| Rx LOS hysteresis | 1.0 | | | dB | |

**Notes:**

1. Rx input operating dynamic range guaranteed across plug population. For 400ZR, this is the input power range over which the stated ROSNR is supported.
2. Minimum/maximum power during transient contained within the Rx input operating power range for the transmission mode. ROSNR penalty is referenced versus the steady state ROSNR at the minimum power of the input transient. At $50\ \mu\text{s}$ 10%–90% maximum slew rate, and operation within Rx operating input power range.

---

### III. Electrical Functional Characteristics

#### Electrical Specification High and Low Speed Signal (compliant with IEEE 802.3-2018)

| Parameter | Symbol | Min. | Max. | Unit | Condition |
| :--- | :--- | :--- | :--- | :--- | :--- |
| SCL and SDA | $V_{OL}$ | 0 | 0.4 | V | $I_{OL(\max)} = 3\text{ mA}$ for fast mode, $20\text{ mA}$ for Fast-mode plus |
| SCL and SDA | $V_{IL}$ | -0.3 | $V_{CC} \times 0.3$ | V | |
| SCL and SDA | $V_{IH}$ | $V_{CC} \times 0.7$ | $V_{CC} + 0.5$ | V | |
| Capacitance for SCL and SDA IO signal | $C_i$ | | 14 | pF | |
| Total bus capacitive load for SCL and SDA | $C_b$ | | 100 | pF | For 400 kHz clock rate, use $3\text{ k}\Omega$ Pull Up resistor. |
| Total bus capacitive load for SCL and SDA | $C_b$ | | 200 | pF | For 400 kHz clock rate, use $1.6\text{ k}\Omega$ Pull Up resistor. |
| LPMode, ResetL, ModSelL | $V_{IL}$ | -0.3 | 0.8 | V | |
| LPMode, ResetL, ModSelL | $V_{IH}$ | 2 | $V_{CC} + 0.3$ | V | |
| LPMode, ResetL and ModSel | $I_{in}$ | | 360 | $\mu\text{A}$ | 0 V |
| IntL | $V_{OL}$ | 0 | 0.4 | V | $I_{OL} = 2.0\text{ mA}$ |
| IntL | $V_{OH}$ | $V_{CC} - 0.5$ | $V_{CC} + 0.3$ | V | $10\text{ k}\Omega$ pull-up to Host $V_{CC}$ |
| ModPrsL | $V_{OL}$ / $V_{OH}$ | 0 | 0.4 | V | $I_{OL} = 2.0\text{ mA}$. Note: shorted to ground in module. |

---

### IV. Pin Definitions

#### Module Pin Definitions

*Figure 1: Pin definitions of the module high speed inputs/outputs (embedded diagram on Page 8 showing Top side viewed from top: Legacy QSFP28 Pads [Pins 20–38] & Additional QSFP-DD Pads [Pins 58–76]; Bottom side viewed from bottom: Additional QSFP-DD Pads [Pins 39–57] & Legacy QSFP28 Pads [Pins 1–19], with Module Card Edge / Host Side and Module Side labels).*

| Pin # | Logic | Symbol | Definition | Pin # | Logic | Symbol | Definition |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | | GND | Ground | 39 | | GND | Ground |
| 2 | CML | TX2n | Transmitter Inverted Data Input | 40 | CML | TX6n | Transmitter Inverted Data Input |
| 3 | CML | TX2p | Transmitter Non-Inverted Data Input | 41 | CML | TX6p | Transmitter Non-Inverted Data Input |
| 4 | | GND | Ground | 42 | | GND | Ground |
| 5 | CML | TX4n | Transmitter Inverted Data Input | 43 | CML | TX8n | Transmitter Inverted Data Input |
| 6 | CML | TX4p | Transmitter Non-Inverted Data Input | 44 | CML | TX8p | Transmitter Non-Inverted Data Input |
| 7 | | GND | Ground | 45 | | GND | Ground |
| 8 | LVTTL | ModSelL | Module Select Low | 46 | | Reserved | Reserved for Future |
| 9 | LVTTL | ResetL | Module Reset Low *(printed as "Module Select Low" in source table)* | 47 | | VS1 | Vendor Specific 1 |
| 10 | | VccRx | +3.3V Power Supply Receiver | 48 | | VccRx1 | +3.3V Power Supply Receiver |
| 11 | LVCMOS | SCL | Two Wire Serial Interface Clock | 49 | | VS2 | Vendor Specific 2 |
| 12 | LVCMOS | SDA | Two Wire Serial Interface Data *(printed as "Two Wire Serial Interface Clock" in source table)* | 50 | | VS3 | Vendor Specific 3 |
| 13 | | GND | Ground | 51 | | GND | Ground |
| 14 | CML | RX3p | Receiver Non-Inverted Data Output | 52 | CML | Rx7p | Receiver Non-Inverted Data Output |
| 15 | CML | RX3n | Receiver Inverted Data Output | 53 | CML | Rx7n | Receiver Inverted Data Output |
| 16 | | GND | Ground | 54 | | GND | Ground |
| 17 | CML | RX1p | Receiver Non-Inverted Data Output | 55 | CML | Rx5p | Receiver Non-Inverted Data Output |
| 18 | CML | RX4n *(verify vs RX1n)* | Receiver Inverted Data Output | 56 | CML | Rx5n | Receiver Inverted Data Output |
| 19 | | GND | Ground | 57 | | GND | Ground |
| 20 | | GND | Ground | 58 | | GND | Ground |
| 21 | CML | RX2n | Receiver Inverted Data Output | 59 | CML | Rx6n | Receiver Inverted Data Output |
| 22 | CML | RX2p | Receiver Non-Inverted Data Output | 60 | CML | Rx6p | Receiver Non-Inverted Data Output |
| 23 | | GND | Ground | 61 | | GND | Ground |
| 24 | CML | RX4n | Receiver Inverted Data Output | 62 | CML | Rx8n | Receiver Inverted Data Output |
| 25 | CML | RX4p | Receiver Non-Inverted Data Output | 63 | CML | Rx8p | Receiver Non-Inverted Data Output |
| 26 | | GND | Ground | 64 | | GND | Ground |
| 27 | LVTTL | ModPrsL | Module Present | 65 | | NC | No Connect |
| 28 | LVTTL | IntL | Interrupt | 66 | | Reserved | Reserved for Future |
| 29 | | VccTx | +3.3V Power Supply Transmitter | 67 | | VccTx1 | +3.3V Power Supply Transmitter |
| 30 | | Vcc1 | +3.3V Power Supply | 68 | | Vcc2 | +3.3V Power Supply |
| 31 | LVTTL | LPMode | Module Low Power Mode | 69 | | Reserved | Reserved for Future *(shown as ePPS in Figure 1)* |
| 32 | | GND | Ground | 70 | CML | GND | Ground |
| 33 | CML | TX3p | Transmitter Non-Inverted Data Input | 71 | CML | Tx7p | Transmitter Non-Inverted Data Input |
| 34 | CML | TX3n | Transmitter Inverted Data Input | 72 | CML | Tx7n | Transmitter Inverted Data Input |
| 35 | | GND | Ground | 73 | | GND | Ground |
| 36 | CML | TX1p | Transmitter Non-Inverted Data Input | 74 | CML | Tx5p | Transmitter Non-Inverted Data Input |
| 37 | CML | TX1n | Transmitter Inverted Data Input | 75 | CML | Tx5n | Transmitter Inverted Data Input |
| 38 | | GND | Ground | 76 | | GND | Ground |

---

### V. Mechanical Diagram

Figure 2 shows the mechanical drawing and temperature monitoring location on the QSFP-DD module (embedded CAD drawing on Page 10, including label location and dimensional callouts such as 125 MAX, 93.26 REF, 38 MAX, 13.4 REF, 18.35 ± 0.1, 8.5 ± 0.1, 16, and 8).

---

## Test Center

### I. Compatibility Testing

Each fiber optical transceiver has been tested in host device on site in FS Assured Program to ensure full compatibility with over 200 vendors.

Test bed network equipment shown (embedded photos on Page 11):

- Cisco Nexus 9000 C9316D-GX
- Arista DCS-7280DR3K-24-F
- Juniper PTX10001-36MR
- Dell Z9332F-ON
- Juniper QFX5220-32cd
- FS N9510-64D

Above is part of our test bed network equipment. For more information, please click the Test Bed PDF. It will be updated in real time as we expand our portfolio.

### II. Performance Testing

Each fiber optical transceiver has been fully tested in FS Assured Program equipped with world's most advanced analytical equipment to ensure that our transceivers work perfectly on your device.

1. **TX/RX Signal Quality Testing**
   - Equipped with the all-in-one tester integrated 4ch BERT & sampling oscilloscope, and variable optical attenuator to ensure the input and output signal quality.
   - Eye Pattern Measurements: jitter, Mask Margin, etc.
   - Average Output Power
   - OMA
   - Extinction Ratio
   - Receiver Sensitivity
   - BER Curve
2. **Reliability and Stability Testing**
   - Subject the transceivers to dramatic changes in temperature on the thermal shock chamber to ensure reliability and stability of the transceivers.
   - Commercial: $0^\circ\text{C}$ to $70^\circ\text{C}$
   - Extended: $-5^\circ\text{C}$ to $85^\circ\text{C}$
   - Industrial: $-40^\circ\text{C}$ to $85^\circ\text{C}$
3. **Transfer Rate and Protocol Testing**
   - Test the actual transfer data rate and the transmission ability under different protocols with Network Master Pro (Anritsu).
   - Ethernet
   - Fibre Channel
   - SDH/SONET *(printed as "SOH/SONET" in source)*
   - CPRI
4. **Optical Spectrum Evaluation**
   - Evaluate various important parameters with the Optical Spectrum Analyzer to meet the industry standards.
   - Center Wavelength, Level
   - OSNR
   - SMSR
   - Spectrum Width

---

## Order Information

| Part Number | Description |
| :--- | :--- |
| QDD-ZRP-400G | 400G QSFP-DD DCO DWDM Tunable Coherent >120km DOM Transceiver |

---

## Global Offices & Contact Information

- **Delaware, United States**  
  Address: 380 Centerpoint Blvd, New Castle, DE 19720, United States  
  Email: <US@fs.com>  
  Tel: +1 (888) 468-9910
- **California, United States**  
  Address: 15241 Don Julian Rd, City of Industry, CA 91745, United States  
  Email: <US@fs.com>  
  Tel: +1 (888) 468-9910
- **Germany**  
  Address: Röntgenstraße 18, 85757 Karlsfeld, Germany  
  Email: <DE@fs.com>  
  Tel: +49 (0) 8131 377 3008
- **United Kingdom**  
  Address: Unit 8, Urban Express Park, Union Way, Aston, Birmingham B6 7FH, United Kingdom  
  Email: <UK@fs.com>  
  Tel: +44 (0) 121 726 4775
- **Australia**  
  Address: 57-59 Edison Rd, Dandenong South, VIC 3175, Australia  
  Email: <AU@fs.com>  
  Tel: +61 3 5909 9990
- **Singapore**  
  Address: 7002 ANG MO KIO AVENUE 5 #05-02 Singapore 569914  
  Email: <SG@fs.com>  
  Tel: +65 31381992
- **Japan**  
  Address: JS Progress Building 5F, 4-1-23, Heiwajima, Ota Ku, Tokyo, 143-0006, Japan  
  Email: <JP@fs.com>  
  Tel: +81-3-6897-9438

FS has several offices around the world. Addresses, phone numbers are listed on the FS Website at <https://www.fs.com/contact_us.html>. FS and FS logo are trademarks or registered trademarks of FS in the U.S. and other countries.

Copyright © 2025 FS.COM All Rights Reserved  
Page 14 of 14
