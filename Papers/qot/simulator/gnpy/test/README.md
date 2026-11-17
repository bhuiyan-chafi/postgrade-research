# GNPy Optical Path Simulator for TeraFlowSDN (TFS)

## 1. Environment Setup with Pyenv (Python 3.11.8)

We recommend using [`pyenv`](https://github.com/pyenv/pyenv) with `pyenv-virtualenv` to manage an isolated Python 3.11.8 environment without affecting system-level Python.

### Step 1.1: Install Python 3.11.8

Ensure prerequisite system build libraries are installed (`libssl-dev`, `zlib1g-dev`, `libbz2-dev`, `libreadline-dev`, `libsqlite3-dev`, `libffi-dev`), then install Python 3.11.8:

```bash
pyenv install 3.11.8
```

### Step 1.2: Create the `gnpy` Virtual Environment

Create a virtualenv named `gnpy` bound to Python 3.11.8:

```bash
pyenv virtualenv 3.11.8 gnpy
```

### Step 1.3: Activate the Virtual Environment

You can activate the virtual environment manually:

```bash
pyenv activate gnpy
```

Or configure the directory to auto-activate when entering `gnpy/test`:

```bash
cd ~/teraflow-sdn/gnpy/test
pyenv local gnpy
```

Verify your active Python version:

```bash
python --version
# Expected output: Python 3.11.8

which python
# Expected output: /home/chafi/.pyenv/versions/3.11.8/envs/gnpy/bin/python
```

---

## 2. Cloning & Installing GNPy (Target Version)

The current simulator is aligned with **GNPy 3.0+** (`gnpy 3.0.2.dev1` / commit `3b0cf09`).

### Step 2.1: Clone the Official GNPy Repository

Navigate to the `gnpy` directory and clone the Telecom Infra Project repository:

```bash
cd ~/teraflow-sdn/gnpy
git clone https://github.com/Telecominfraproject/oopt-gnpy.git
cd oopt-gnpy
```

### Step 2.2: Checkout Current Working Version

Checkout the current verified commit (or tag `v3.0.1` / `master`):

```bash
git checkout 3b0cf09ce8375f3cfbf6ebfd2548957dfb767390
```

> **Repository Info:**
>
> - Remote: `https://github.com/Telecominfraproject/oopt-gnpy.git`
> - Branch: `master`
> - Verified Tag: `v3.0.1`
> - Commit SHA: `3b0cf09ce8375f3cfbf6ebfd2548957dfb767390`

### Step 2.3: Install GNPy in Editable Mode

Make sure your `gnpy` pyenv virtual environment is active, then install the package:

```bash
pyenv activate gnpy
pip install --upgrade pip setuptools wheel
pip install -e .
```

### Step 2.4: Verify the Installation

Ensure GNPy imports properly and the CLI utilities are accessible:

```bash
python -c "import gnpy; print('GNPy installed at:', gnpy.__file__)"
gnpy-transmission-example --help
```

---

## 3. Running `simulator.py` with Available Options

`simulator.py` is the main entry point for running optical path QoT simulations on TFS topologies.

### Command-Line Options Reference

| Option | Flag | Type | Default | Description |
| --- | --- | --- | --- | --- |
| `--topology` | `-t` | `str` | `2-hop-100KM.json` | Path to TFS topology JSON file (relative or absolute). |
| `--bitrate` | `-b` | `str` | `all` | Service bitrate in Gbps: `100`, `200`, `400`, `800`, or `all`. |
| `--source` | `-s` | `str` | `T1` | Source transponder node UID in topology. |
| `--destination` | `-d` | `str` | `T2` | Destination transponder node UID in topology. |
| `--band` | | `str` | `C` | Optical transmission band: `C`, `L`, or `S`. |
| `--power` | `-p` | `float` | `0.0` | Channel optical launch power in dBm. |
| `--baud-rate` | `--baud` | `float` | `None` | Fixed symbol rate in Baud (e.g. `66e9` = 66 Gbaud). Triggers forced mode. |
| `--mode` | `-m` | `str` | `None` | Transponder format or alias (`mode 1` - `mode 6`, `DP-QPSK`, `DP-16QAM`). Triggers forced mode. |
| `--itu-n` | | `int` | `None` | ITU center frequency slot index $N$ ($f_c = 193.1\text{ THz} + N \times 6.25\text{ GHz}$). |
| `--itu-m` | | `int` | `None` | Fixed flex-grid slot count $M$ slices ($B = M \times 12.5\text{ GHz}$). |
| `--slot-granularity` | | `float` | `12.5e9` | Flex-grid base slot granularity in Hz (default: 12.5 GHz). |

---

### Usage Examples

Make sure your virtualenv is active before running:

```bash
pyenv activate gnpy
cd ~/teraflow-sdn/gnpy/test
```

#### Example 1: Multi-Bitrate Dynamic Benchmark (Default)

Runs dynamic optimization across all standard bitrates (100G, 200G, 400G, 800G):

```bash
python simulator.py --bitrate all
```

#### Example 2: Target Single Bitrate Simulation (400 Gbps)

```bash
python simulator.py --bitrate 400
```

#### Example 3: Different Topology (3-Hop 500 KM Network)

Simulates transmission across the 3-hop 500 km link:

```bash
python simulator.py --topology 3-hop-500KM.json --bitrate 200 --source T1 --destination T2
```

#### Example 4: Forced Mode Simulation (`mode 5` / 400G DP-16QAM)

Forces forward simulation for a specific hardware mode format:

```bash
python simulator.py --bitrate 400 --mode "mode 5"
```

Or by modulation name:

```bash
python simulator.py --bitrate 400 --mode "DP-16QAM" --baud-rate 66e9
```

#### Example 5: Custom Launch Power and Fixed ITU Flex-Grid Allocation

Sets channel launch power to $+2.0\text{ dBm}$ and assigns ITU slot $N = 10$, $M = 7$:

```bash
python simulator.py --bitrate 200 --power 2.0 --itu-n 10 --itu-m 7
```

#### Example 6: Running from Repository Root Directory

The simulator handles relative paths automatically:

```bash
cd ~/teraflow-sdn
python gnpy/test/simulator.py --topology gnpy/test/2-hop-100KM.json --bitrate 100
```

---

## 4. Interpreting Output Reports

When executed, `simulator.py` prints three structured sections:

### 1. Optical Link Transmission Report

Detailed physical layer metrics for the simulated path:

```text
======================================================================
             GNPy DYNAMIC OPTICAL SIMULATION REPORT
======================================================================
Transmission Path:             Transceiver (T1) -> Fiber -> Edfa -> Roadm -> ... -> Transceiver (T2)
Requested Service Bitrate:     400.00 Gbps
Optimized Transponder Mode:    mode 5 (400.00 Gbps)
Selected Symbol Baud Rate:     66.00 Gbaud
Signal Optical Bandwidth:      75.90 GHz
Flex-Grid Slots Allocated (M): 7 slices (87.50 GHz)
Measured Link GSNR (0.1 nm):   29.30 dB
Required GSNR Threshold:       20.00 dB (incl. 2 dB margin)
GSNR Net Margin:               9.30 dB
Accumulated Chromatic Disp.:   1670.00 ps/nm
Polarization Mode Disp. (PMD): 0.40 ps
Estimated Optical Latency:     0.4897 ms
Overall Service Status:        >>> FEASIBLE <<<
```

### 2. Transponder Modes Feasibility & Blocking Analysis

Explains why each available mode was selected, rejected due to low GSNR, or skipped due to capacity mismatch:

```text
Mode    | Bitrate   | Baud       | Slots   | Req. GSNR  | Margin    | Status & Blocking Reason
--------------------------------------------------------------------------------------------------------------
mode 1  | 100 Gbps  | 32.0 Gbaud | M = 3   | 13.0 dB    | +16.30 dB | NOT REQUESTED: Capacity below requested service
mode 4  | 200 Gbps  | 66.0 Gbaud | M = 7   | 17.0 dB    | +12.30 dB | NOT REQUESTED: Capacity below requested service
mode 5  | 400 Gbps  | 66.0 Gbaud | M = 7   | 20.0 dB    | +9.30 dB  | FEASIBLE (SELECTED): Meets GSNR threshold
mode 6  | 800 Gbps  | 96.0 Gbaud | M = 9   | 24.0 dB    | +5.30 dB  | NOT REQUESTED: Capacity exceeds requested service
```

### 3. Multi-Bitrate Benchmark Table (when using `--bitrate all`)

```text
======================================================================================================================
                    GNPy MULTI-BITRATE DYNAMIC OPTIMIZATION COMPARATIVE BENCHMARK
======================================================================================================================
Target     | Auto-Selected Mode | Baud Rate  | Optical BW  | Slots (M)     | Width     | GSNR      | Req. OSNR  | Margin    | Status
----------------------------------------------------------------------------------------------------------------------
100 Gbps   | mode 1             | 32.0 Gbaud | 36.8 GHz    | M = 3 (12.5G) | 37.5 GHz  | 28.88 dB  | 13.0 dB    | +15.88 dB | FEASIBLE
200 Gbps   | mode 4             | 66.0 Gbaud | 75.9 GHz    | M = 7 (12.5G) | 87.5 GHz  | 29.30 dB  | 17.0 dB    | +12.30 dB | FEASIBLE
400 Gbps   | mode 5             | 66.0 Gbaud | 75.9 GHz    | M = 7 (12.5G) | 87.5 GHz  | 29.30 dB  | 20.0 dB    | +9.30 dB  | FEASIBLE
800 Gbps   | mode 6             | 96.0 Gbaud | 110.4 GHz   | M = 9 (12.5G) | 112.5 GHz | 29.37 dB  | 24.0 dB    | +5.37 dB  | FEASIBLE
======================================================================================================================
```

---

## 5. Available Topologies & Equipment Library

- **Topologies**:
  - `2-hop-100KM.json`: 2 spans $\times$ 50 km SSMF with in-line EDFAs and an intermediate ROADM.
  - `3-hop-500KM.json`: 3-hop multi-span link spanning 500 km.
  - `2-hop-1000KM.json`: Long-haul 1,000 km link for stress-testing higher baud rates and modulation margins.
- **Equipment Library** ([`eqpt_config.json`](file:///home/chafi/teraflow-sdn/gnpy/test/eqpt_config.json)):
  - Contains standardized transceiver definitions (`vendorA_trx-type1`), fiber models (`SSMF`), amplifier gain curves (`std_low_gain`, `std_medium_gain`), and ROADM filtering masks.

---

## 6. Troubleshooting & FAQ

### Issue: `Failed to import GNPy modules`

- **Cause**: The current shell does not have the `gnpy` virtual environment activated.
- **Solution**: Run `pyenv activate gnpy` before executing the script.

### Issue: `Topology file not found`

- **Cause**: Incorrect filename or relative path.
- **Solution**: The script automatically checks both the working directory and the script's local directory (`gnpy/test/`). Provide the filename directly (e.g. `-t 2-hop-100KM.json`) or an absolute path.
