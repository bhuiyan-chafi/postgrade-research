# Nokia 400G ZR/ZR+ Pluggable Coherent Modules

**Compatible coherent optics for the Nokia 7250 IXR and 7750 SR**  
*Data sheet*

Relentless demand for increased capacity at a lower cost per bit is compelling network operators to continuously upgrade and optimize their IP-optical network designs. Nokia coherent routing utilizes a new generation of digital coherent optics (DCOs) equipped in router interface ports to connect directly over DWDM wavelengths.

---

## 400G Modules and Applications

**400G ZR** is a standardized, interoperable 400G coherent interface specification available in the router-pluggable QSFP-DD format. Developed by the Optical Internetworking Forum (OIF) and released in March 2020, 400ZR is profile-optimized for high-density access and point-to-point DCI applications. It can deliver 400 Gb/s up to 40 km over a single dark fiber span without external amplification. With external amplification, it supports up to 64-channel WDM in the C-band over distances up to 120 km.

**400G ZR+ -10dBm** expands the applications for router-pluggable coherent optics in QSFP-DD format. It offers enhanced optical performance compared to 400ZR by utilizing high-gain forward error correction (FEC), flexible 100G–400G line rates, and support for extended reaches through multiple modulation types (16QAM, 8QAM, and QPSK). In 400G/16QAM mode, depending on optical link characteristics, 400ZR+ can achieve distances up to 600 km with external amplification. Even greater distances are possible when operating at sub-rates below 400G using QPSK or 8QAM modulation. Additionally, 400ZR+ can traverse a limited number of reconfigurable optical add-drop multiplexer (ROADM) nodes, enabling efficient router bypass when necessary.

**400G ZR+ 0dBm** supports line rates from 100 to 400 Gb/s using QPSK, 8QAM, and 16QAM modulation. With its higher launch power, it achieves reaches up to 750 km and can traverse multiple ROADM hops. These 400G ZR+ 0dBm modules are optimal for metro/regional edge and core applications, serving as pluggable router interfaces to facilitate IP-optical integration.

**400G ZR+ 0dBm w/ToF** integrates a Tunable Optical Filter (ToF) to support colorless Add/Drop applications. This 400G ZR+ 0dBm w/ToF also supports 100–400 Gb/s line rates using QPSK, 8QAM, and 16QAM modulation. 400G ZR+ 0dBm w/ToF modules are ideal for metro/regional edge and core applications.

---

## Technical Specifications

### Operating Environment
* **Temperature:** $0\text{--}75^{\circ}\text{C}$ ($32^{\circ}\text{F}$ to $167^{\circ}\text{F}$)
* **Relative humidity:** 5% to 95%

### Table 1. Nokia 400G Coherent Tunable DWDM Optics Ordering Information

| Part Number | Description | Interface |
| :--- | :--- | :--- |
| 3HE16564AA | QSFP56-DD-400G ZR 0/70C | 400GBase-ZR |
| 3HE16565AA | QSFP56-DD-400G ZR+ 0/70C | 400GBase-ZR+ |
| 3HE18360AA | QSFP-DD-400G ZR+ 0dBm 0/70C | 400GBase-ZR+ |
| 3HE18358AA | QSFP56-DD-400G ZR+ 0dBm 0/70C | 400GBase-ZR+ |

---

### Table 2. Nokia QSFP56-DD 400G ZR Pluggable Coherent Optic Specifications
**Model:** 3HE16564AA QSFP56-DD - 400G ZR 0/70C

| Parameter | Unit | 400G |
| :--- | :--- | :--- |
| Compatibility mode (config) | | oif-400g-zr |
| Modulation format | | 400G 16QAM |
| Breakout (config) | | c1-400g |
| Baud Rate | Gbaud | 59.844 |
| FEC type/mode | FEC | CFEC |
| Transmitter optical characteristics | nm | 1528.77 to 1563.86 nm DWDM Grid |
| Center frequency | THz | ITU 196.1 to 191.7 THz |
| Center frequency deviation (tuning accuracy) | GHz | $\pm 1.8$ GHz |
| Channel spacing | GHz | • 100 GHz Grid Supported with Min/Max Freq: 191.300000 / 196.100000 THz<br>• 75 GHz Grid Supported with Min/Max Freq: 191.300000 / 196.100000 THz<br>• 50 GHz Grid Supported with Min/Max Freq: 191.300000 / 196.100000 THz<br>• 25 GHz Grid Supported with Min/Max Freq: 191.275000 / 196.125000 THz<br>• 12.5 GHz Grid Supported with Min/Max Freq: 191.275000 / 196.125000 THz<br>• 6.25 GHz Grid Supported with Min/Max Freq: 191.275000 / 196.125000 THz<br>• Fine Frequency Tuning is supported with a range from -6000 to 6000 MHz and a resolution of 1 MHz |
| Number of tunable channels | | 64 (75 GHz) or 48 (100 GHz) |
| Range of the adjustable optical power | dBm | -10 dBm to -6 dBm |
| Default optical power | dBm | -10 dBm to -6 dBm |
| Optical power adjustment precision | dB | 0.01 |
| Max -10dB spectral width | GHz | 68 GHz |
| Max -3dB spectral width | GHz | 52 GHz |
| Optical power out of the TX port during tuning | dBm | -20 dBm |
| TX In Band Optical Signal-to-Noise Ratio (IB OSNR) | dB | 34 dB |
| TX Out of Band Optical Signal-to-Noise Ratio (OB OSNR) | dB | 23 dB |
| Receiver OSNR sensitivity | dB | 26 dB |
| Receiver optical power sensitivity | dBm | -12 dBm |
| Overload power (total input power allowed on the RX port of the interface) | dBm | 0 dBm |
| CD tolerance | $\text{ps/nm}$ | $2,400\text{ ps/nm}$ Chromatic Dispersion tolerance |
| CD penalty (referenced to OSNR) | dB | 0.5 dB |
| PMD tolerance | ps | 10 ps |
| PMD penalty (referenced to OSNR) | dB | 0.5 dB |
| PDL tolerance | dB | 2.0 dB |
| PDL penalty (referenced to OSNR) | dB | 1.8 dB |
| SOP tolerance | $\text{krad/s}$ | $50\text{ krad/s}$ |
| SOP penalty (referenced to OSNR) | dB | 0.5 dB |

---

### Table 3. Nokia QSFP56-DD 400G ZR+ Pluggable Coherent Optic Specifications
**Model:** 3HE16565AA - QSFP56-DD - 400G ZR+ 0/70C

| Parameter | Unit | 400G | 400G | 400G | 300G | 200G | 100G |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Compatibility mode (config) | | oif-400g-zr | open-zrp-ofec1 | open-zrp-ofec2 | Long Haul | Long Haul | Long haul |
| Modulation format | | 400G 16QAM | 400G 16QAM | 400G 16QAM | 300G 8QAM | 200G QPSK | 100G QPSK |
| Breakout (config) | | c1-400g | c1-400g | c1-400g | c3-100g | c2-100g | c1-100g |
| Baud Rate | Gbaud | 59.844 | 60.139 | 60.139 | 60.139 | 60.139 | 30.069 |
| FEC type/mode | FEC | CFEC | OFEC | OFEC | OFEC | OFEC | OFEC |
| Transmitter optical characteristics | nm | 1528.77 to 1563.86 nm DWDM Grid | 1528.77 to 1563.86 nm DWDM Grid | 1528.77 to 1563.86 nm DWDM Grid | 1528.77 to 1563.86 nm DWDM Grid | 1528.77 to 1563.86 nm DWDM Grid | 1528.77 to 1563.86 nm DWDM Grid |
| Center frequency | THz | ITU 196.1 to 191.7 THz | ITU 196.1 to 191.7 THz | ITU 196.1 to 191.7 THz | ITU 196.1 to 191.7 THz | ITU 196.1 to 191.7 THz | ITU 196.1 to 191.7 THz |
| Center frequency deviation (tuning accuracy) | GHz | $\pm 1.8$ GHz | $\pm 1.8$ GHz | $\pm 1.8$ GHz | $\pm 1.8$ GHz | $\pm 1.8$ GHz | $\pm 1.8$ GHz |
| Channel spacing | GHz | *All modes:*<br>• 100 GHz Grid Supported with Min/Max Freq: 191.300000 / 196.100000 THz<br>• 75 GHz Grid Supported with Min/Max Freq: 191.300000 / 196.100000 THz<br>• 50 GHz Grid Supported with Min/Max Freq: 191.300000 / 196.100000 THz<br>• 25 GHz Grid Supported with Min/Max Freq: 191.275000 / 196.125000 THz<br>• 12.5 GHz Grid Supported with Min/Max Freq: 191.275000 / 196.125000 THz<br>• 6.25 GHz Grid Supported with Min/Max Freq: 191.275000 / 196.125000 THz<br>• Fine Frequency Tuning is supported with a range from -6000 to 6000 MHz and a resolution of 1 MHz | *(Same)* | *(Same)* | *(Same)* | *(Same)* | *(Same)* |
| Number of tunable channels | | 64 (75 GHz) or 48 (100 GHz) | 64 (75 GHz) or 48 (100 GHz) | 64 (75 GHz) or 48 (100 GHz) | 64 (75 GHz) or 48 (100 GHz) | 64 (75 GHz) or 48 (100 GHz) | 64 (75 GHz) or 48 (100 GHz) |
| Range of the adjustable optical power | dBm | -10 dBm to -6 dBm | -10 dBm to -6 dBm | -10 dBm to -6 dBm | -10 dBm to -6 dBm | -10 dBm to -6 dBm | -10 dBm to -6 dBm |
| Default optical power | dBm | -10 dBm to -6 dBm | -10 dBm to -6 dBm | -10 dBm to -6 dBm | -10 dBm to -6 dBm | -10 dBm to -6 dBm | -10 dBm to -6 dBm |
| Optical power adjustment precision | dB | 0.01 | 0.01 | 0.01 | 0.01 | 0.01 | 0.01 |
| Max -10dB spectral width | GHz | 68 GHz | 65 GHz | 65 GHz | 65 GHz | 65 GHz | 65 GHz |
| Max -3dB spectral width | GHz | 52 GHz | 60 GHz | 60 GHz | 60 GHz | 60 GHz | 60 GHz |
| Optical power out of the TX port during tuning | dBm | -20 dBm | -20 dBm | -20 dBm | -20 dBm | -20 dBm | -20 dBm |
| TX In Band Optical Signal-to-Noise Ratio (IB OSNR) | dB | 34 dB | 34 dB | 34 dB | 34 dB | 34 dB | 34 dB |
| TX Out of Band Optical Signal-to-Noise Ratio (OB OSNR) | dB | 23 dB | 23 dB | 23 dB | 23 dB | 23 dB | 23 dB |
| Receiver OSNR sensitivity | dB | 26 dB | 24 dB | 24 dB | 24 dB | 24 dB | 24 dB |
| Receiver optical power sensitivity | dBm | -12 dBm | -12 dBm | -12 dBm | -12 dBm | -12 dBm | -12 dBm |
| Overload power (total input power allowed on the RX port of the interface) | dBm | 0 dBm | 0 dBm | 0 dBm | 0 dBm | 0 dBm | 0 dBm |
| CD tolerance | $\text{ps/nm}$ | $2,400\text{ ps/nm}$ Chromatic Dispersion tolerance | $20,000\text{ ps/nm}$ Chromatic Dispersion tolerance | Low PMD, Low Pwr Consumption, CD = $13,000\text{ ps/nm}$ | $50,000\text{ ps/nm}$ Chromatic Dispersion tolerance | $80,000\text{ ps/nm}$ Chromatic Dispersion tolerance | $100,000\text{ ps/nm}$ Chromatic Dispersion tolerance |
| CD penalty (referenced to OSNR) | dB | 0.5 dB | 0.5 dB | 0.5 dB | 0.5 dB | 0.5 dB | 0.5 dB |
| PMD tolerance | ps | 10 ps | 15 ps | 15 ps | 15 ps | 15 ps | 15 ps |
| PMD penalty (referenced to OSNR) | dB | 0.5 dB | 0.5 dB | 0.5 dB | 0.5 dB | 0.5 dB | 0.5 dB |
| PDL tolerance | dB | 2.0 dB | 3.5 dB | 3.5 dB | 3.5 dB | 3.5 dB | 3.5 dB |
| PDL penalty (referenced to OSNR) | dB | 1.8 dB | 1.8 dB | 1.8 dB | 1.8 dB | 1.8 dB | 1.8 dB |
| SOP tolerance | $\text{krad/s}$ | $50\text{ krad/s}$ | $50\text{ krad/s}$ | $50\text{ krad/s}$ | $50\text{ krad/s}$ | $50\text{ krad/s}$ | $50\text{ krad/s}$ |
| SOP penalty (referenced to OSNR) | dB | 0.5 dB | 0.5 dB | 0.5 dB | 0.5 dB | 0.5 dB | 0.5 dB |

---

### Table 4. Nokia QSFP56-DD 400G ZR+ Pluggable Coherent Optic Specifications (0dBm)
**Model:** 3HE18360AA QSFP-DD 400G ZR+ 0dBm

| Parameter | Unit | 400G | 400G | 4x100G | 4x100G | 300G | 300G | 200G | 200G | 100G | 100G |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Compatibility mode (config) | | metro or open-zrp-ofec1 | long haul or open-zrp-ofec2 | metro or open-zrp-ofec1 | long haul or open-zrp-ofec2 | metro or open-zrp-ofec1 | long haul or open-zrp-ofec2 | metro or open-zrp-ofec1 | long haul or open-zrp-ofec2 | Access | long haul or open-zrp-ofec2 |
| Spectral Shaping & Phase Optimization | | off | on | off | on | off | on | off | on | off | off |
| Modulation format | | 400G 16QAM | 400G 16QAM | 400G 16QAM | 400G 16QAM | 300G 8QAM | 300G 8QAM | 200G QPSK | 200G QPSK | 100G dQPSK | 100G QPSK |
| Breakout (config) | | c1-400g | c1-400g | c4-100g | c4-100g | c3-100g | c3-100g | c2-100g | c2-100g | c1-100g-aui2 | c1-100g-aui2 |
| Baud Rate | Gbaud | 60.13 | 60.13 | 60.13 | 60.13 | 60.13 | 60.13 | 60.13 | 60.13 | 27.95 | 30.07 |
| Signal Spectral Width at 3dB down from Peak | GHz | ~48 | ~60 | ~48 | ~60 | ~48 | ~60 | ~48 | ~60 | ~36 | ~38 |
| Signal Spectral Width at 10dB down from Peak | GHz | ~78 | ~70 | ~78 | ~70 | ~78 | ~70 | ~78 | ~70 | ~42 | ~55 |
| Signal Spectral Width - Min Tx Spectral excursion | GHz | -1.5 GHz | -1.5 GHz | -1.5 GHz | -1.5 GHz | -1.5 GHz | -1.5 GHz | -1.5 GHz | -1.5 GHz | -1.5 GHz | -1.5 GHz |
| Channel spacing | GHz | *All modes:*<br>• 100 GHz Grid Supported with Min/Max Freq: 191.300000 / 196.100000 THz<br>• 75 GHz Grid Supported with Min/Max Freq: 191.300000 / 196.100000 THz<br>• 50 GHz Grid Supported with Min/Max Freq: 191.300000 / 196.100000 THz<br>• 25 GHz Grid Supported with Min/Max Freq: 191.275000 / 196.125000 THz<br>• 12.5 GHz Grid Supported with Min/Max Freq: 191.275000 / 196.125000 THz<br>• 6.25 GHz Grid Supported with Min/Max Freq: 191.275000 / 196.125000 THz<br>• Fine Frequency Tuning is supported with a range from -6000 to 6000 MHz and a resolution of 1 MHz | *(Same)* | *(Same)* | *(Same)* | *(Same)* | *(Same)* | *(Same)* | *(Same)* | *(Same)* | *(Same)* |
| Number of tunable channels | | 64 (75 GHz) or 48 (100 GHz) | 64 (75 GHz) or 48 (100 GHz) | 64 (75 GHz) or 48 (100 GHz) | 64 (75 GHz) or 48 (100 GHz) | 64 (75 GHz) or 48 (100 GHz) | 64 (75 GHz) or 48 (100 GHz) | 64 (75 GHz) or 48 (100 GHz) | 64 (75 GHz) or 48 (100 GHz) | 64 (75 GHz) or 48 (100 GHz) | 64 (75 GHz) or 48 (100 GHz) |
| Signal Spectral Width - Max Tx Spectral excursion | GHz | +1.5 GHz | +1.5 GHz | +1.5 GHz | +1.5 GHz | +1.5 GHz | +1.5 GHz | +1.5 GHz | +1.5 GHz | +1.5 GHz | +1.5 GHz |
| Roll off parameter of the Tx pulse shaping filter (Assume a raised-cosine filter) | $\beta$ | 0.2 | 0.2 | 0.2 | 0.2 | 0.2 | 0.2 | 0.2 | 0.2 | 0.2 | 0.2 |
| Single or Dual Polarization | | dual | dual | dual | dual | dual | dual | dual | dual | dual | dual |
| Number of subcarriers | | single | single | single | single | single | single | single | single | single | single |
| Inband Transmit OSNR | dB | 43 | 43 | 43 | 43 | 43 | 43 | 43 | 43 | 43 | 43 |
| Out of Band Transmit OSNR | dB | 40 | 40 | 40 | 40 | 40 | 40 | 40 | 40 | 40 | 40 |
| Minimum configurable Transmit power | dBm | -6 | -6 | -6 | -6 | -6 | -6 | -6 | -6 | -6 | -6 |
| Maximum configurable Transmit power | dBm | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 |
| Minimum configurable Frequency | GHz | 191.275 | 191.275 | 191.275 | 191.275 | 191.275 | 191.275 | 191.275 | 191.275 | 191.275 | 191.275 |
| Maximum configurable Frequency | GHz | 196.125 | 196.125 | 196.125 | 196.125 | 196.125 | 196.125 | 196.125 | 196.125 | 196.125 | 196.125 |
| Configurable Frequency Resolution | GHz | 0.1 GHz | 0.1 GHz | 0.1 GHz | 0.1 GHz | 0.1 GHz | 0.1 GHz | 0.1 GHz | 0.1 GHz | 0.1 GHz | 0.1 GHz |
| Minimum Receive OSNR | dB | 23.5 | 23.5 | 23.5 | 23.5 | 20 | 20 | 15 | 15 | 12 | 12 |
| Pre FEC BER required to achieve $1\times 10^{-15}$ post FEC BER | | 0.02 | 0.02 | 0.02 | 0.02 | 0.02 | 0.02 | 0.02 | 0.02 | 0.02 | 0.02 |
| FEC Type | | OFEC | OFEC | OFEC | OFEC | OFEC | OFEC | OFEC | OFEC | SC-FEC | OFEC |
| Minimum Grid Spacing (i.e., effective channel spectral bandwidth) | GHz | 6.25 | 6.25 | 6.25 | 6.25 | 6.25 | 6.25 | 6.25 | 6.25 | 6.25 | 6.25 |
| Minimum Receiver Signal Power | dBm | -12 | -12 | -12 | -12 | -12 | -12 | -12 | -12 | -12 | -12 |
| Maximum Receiver Signal Power | dBm | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| CD tolerance | $\text{ps/nm}$ | 20,000 | 20,000 | 20,000 | 20,000 | 26,000 | 26,000 | 40,000 | 40,000 | 100,000 | 100,000 |
| Chromatic Dispersion penalty for maximum compensation | dB | <0.5 | <0.5 | <0.5 | <0.5 | <0.5 | <0.5 | <0.5 | <0.5 | <0.5 | <0.5 |
| Maximum allowed Polarization Mode Dispersion | ps | 20 | 20 | 20 | 20 | 25 | 25 | 25 | 25 | 30 | 30 |
| Polarization Mode Dispersion penalty for maximum compensation | dB | <0.5 | <0.5 | <0.5 | <0.5 | <0.5 | <0.5 | <0.5 | <0.5 | <0.5 | <0.5 |
| Maximum allowed Polarization Dependent Loss | dB | 4 | 4 | 4 | 4 | 4 | 4 | 4 | 4 | 4 | 4 |
| Polarization Dependent Loss penalty for maximum compensation | dB | 2 | 2 | 2 | 2 | 2 | 2 | 1.5 | 1.5 | 1.5 | 1.5 |
| Polarization Dependent Loss penalty curve | dB | 2 dB OSNR penalty | 2 dB OSNR penalty | 2 dB OSNR penalty | 2 dB OSNR penalty | 2 dB OSNR penalty | 2 dB OSNR penalty | 1.5 dB OSNR penalty | 1.5 dB OSNR penalty | 1.5 dB OSNR penalty | 1.5 dB OSNR penalty |
| Maximum allowed State of Polarization change | $\text{krad/s}$ | 100 | 100 | 100 | 100 | 180 | 180 | 300 | 300 | 600 | 600 |
| State of Polarization penalty for maximum tracking speed | dB | <0.5 | <0.5 | <0.5 | <0.5 | <0.5 | <0.5 | <0.5 | <0.5 | <0.5 | <0.5 |
| Maximum Receiver Total Power | dBm | 13 | 13 | 13 | 13 | 13 | 13 | 13 | 13 | 13 | 13 |
| Power consumption | W | 24.5 | 24.5 | 24.5 | 24.5 | 24.5 | 24.5 | 24.5 | 24.5 | 24.5 | 24.5 |

---

### Table 5. Nokia QSFP56-DD 400G ZR+ Pluggable Coherent Optic with Integrated Tunable Optical Filter (ToF) Specifications
**Model:** 3HE18358AA QSFP-DD - 400G ZR+ 0dBm w/ToF 0/75C

| Parameter | Unit | 400G | 400G | 4x100G | 4x100G | 300G | 200G | 200G | 100G | 100G |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Compatibility mode (config) | | metro or open-zrp-ofec1 | long haul or open-zrp-ofec2 | metro or open-zrp-ofec1 | long haul or open-zrp-ofec2 | metro or open-zrp-ofec1 | metro or open-zrp-ofec1 | long haul or open-zrp-ofec2 | access | long haul or open-zrp-ofec2 |
| Spectral Shaping & Phase Optimization | | off | on | off | on | off | off | on | off | off |
| Modulation format | | 400G 16QAM | 400G 16QAM | 400G 16QAM | 400G 16QAM | 300G 8QAM | 200G QPSK | 200G QPSK | 100G QPSK | 100G dQPSK |
| Breakout (config) | | c1-400g | c1-400g | c4-100g | c4-100g | c3-100g | c2-100g-aui2 | c2-100g-aui2 | c1-100g-aui2 | c1-100g-aui2 |
| Baud Rate | Gbaud | 60.14 | 60.14 | 60.14 | 60.14 | 60.14 | 60.14 | 60.14 | 30.07 | 30.07 |
| Signal Spectral Width at 3dB down from Peak | GHz | ~48 | ~60 | ~48 | ~60 | ~48 | ~48 | ~60 | ~32 | ~32 |
| Signal Spectral Width at 10dB down from Peak | GHz | ~78 | ~70 | ~78 | ~70 | ~78 | ~78 | ~70 | ~36 | ~36 |
| Signal Spectral Width - Min Tx Spectral excursion | GHz | -1.5 GHz | -1.5 GHz | -1.5 GHz | -1.5 GHz | -1.5 GHz | -1.5 GHz | -1.5 GHz | -1.5 GHz | -1.5 GHz |
| Signal Spectral Width - Max Tx Spectral excursion | GHz | +1.5 GHz | +1.5 GHz | +1.5 GHz | +1.5 GHz | +1.5 GHz | +1.5 GHz | +1.5 GHz | +1.5 GHz | +1.5 GHz |
| Roll off parameter of the Tx pulse shaping filter (Assume a raised-cosine filter) | $\beta$ | 0.2 | 0.2 | 0.2 | 0.2 | 0.2 | 0.2 | 0.2 | 0.2 | 0.2 |
| Single or Dual Polarization | | Dual | Dual | Dual | Dual | Dual | Dual | Dual | Dual | Dual |
| Number of subcarriers | | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 |
| Inband Transmit OSNR | dB | 38 | 38 | 38 | 38 | 38 | 38 | 38 | 38 | 38 |
| Out of Band Transmit OSNR | dB | 38 | 38 | 38 | 38 | 38 | 38 | 38 | 38 | 38 |
| Minimum configurable Transmit power | dBm | -9 | -9 | -9 | -9 | -9 | -9 | -9 | -9 | -9 |
| Maximum configurable Transmit power | dBm | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 |
| Minimum configurable Frequency | GHz | 191.275 | 191.275 | 191.275 | 191.275 | 191.275 | 191.275 | 191.275 | 191.275 | 191.275 |
| Maximum configurable Frequency | GHz | 196.125 | 196.125 | 196.125 | 196.125 | 196.125 | 196.125 | 196.125 | 196.125 | 196.125 |
| Configurable Frequency Resolution | GHz | 0.1 GHz | 0.1 GHz | 0.1 GHz | 0.1 GHz | 0.1 GHz | 0.1 GHz | 0.1 GHz | 0.1 GHz | 0.1 GHz |
| Minimum Receive OSNR | dB | 23 | 23 | 23 | 23 | 20.3 | 14.8 | 14.8 | 11.5 | 11.5 |
| Pre FEC BER required to achieve $1\times 10^{-15}$ post FEC BER | | $2.0\times 10^{-2}$ | $2.0\times 10^{-2}$ | $2.0\times 10^{-2}$ | $2.0\times 10^{-2}$ | $2.0\times 10^{-2}$ | $2.0\times 10^{-2}$ | $2.0\times 10^{-2}$ | $2.0\times 10^{-2}$ | $2.0\times 10^{-2}$ |
| FEC Type | | OFEC | OFEC | OFEC | OFEC | OFEC | OFEC | OFEC | OFEC | OFEC |
| Minimum Grid Spacing (i.e., effective channel spectral bandwidth) | GHz | 75 GHz | 75 GHz | 75 GHz | 75 GHz | 75 GHz | 75 GHz | 75 GHz | 75 GHz | 75 GHz |
| Minimum Receiver Signal Power | dBm | -12 | -12 | -12 | -12 | -15 | -18 | -18 | -20 | -20 |
| Maximum Receiver Signal Power | dBm | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| CD tolerance | $\text{ps/nm}$ | 20,000 | 20,000 | 20,000 | 20,000 | 50,000 | 50,000 | 50,000 | 77,000 | 77,000 |
| Chromatic Dispersion penalty for maximum compensation | dB | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 |
| Maximum allowed Polarization Mode Dispersion | ps | 30 | 30 | 30 | 30 | 30 | 30 | 30 | 40 | 40 |
| Polarization Mode Dispersion penalty for maximum compensation | dB | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 | 0.5 |
| Maximum allowed Polarization Dependent Loss | dB | 6 | 6 | 6 | 6 | 6 | 6 | 6 | 6 | 6 |
| Polarization Dependent Loss penalty for maximum compensation | dB | 5 | 5 | 5 | 5 | 5 | 5 | 5 | 5 | 5 |
| Maximum allowed State of Polarization change | $\text{krad/s}$ | 80 | 80 | 80 | 80 | 100 | 800 | 800 | 400 | 400 |
| Maximum Inter-Channel Crosstalk at Receiver | dB | -40 | -40 | -40 | -40 | -40 | -40 | -40 | -40 | -40 |
| Maximum Receiver Total Power | dBm | 13 | 13 | 13 | 13 | 13 | 13 | 13 | 13 | 13 |
| Power consumption | W | 24.5 | 24.5 | 24.5 | 24.5 | 24.5 | 24.5 | 24.5 | 24.5 | 24.5 |

---

## About Nokia

At Nokia, we create technology that helps the world act together.

As a B2B technology innovation leader, we are pioneering networks that sense, think and act by leveraging our work across mobile, fixed and cloud networks. In addition, we create value with intellectual property and long-term research, led by the award-winning Nokia Bell Labs.

Service providers, enterprises and partners worldwide trust Nokia to deliver secure, reliable and sustainable networks today – and work with us to create the digital services and applications of the future.

*Nokia operates a policy of ongoing development and has made all reasonable efforts to ensure that the content of this document is adequate and free of material errors and omissions. Nokia assumes no responsibility for any inaccuracies in this document and reserves the right to change, modify, transfer, or otherwise revise this publication without notice.*

© 2026 Nokia  
**Nokia OYJ**  
Karakaari 7  
02610 Espoo  
Finland  
Tel. +358 (0) 10 44 88 000  

**Document code:** (November) CID213433