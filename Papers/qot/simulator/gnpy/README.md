# About

The basics are detailed in these following documents: [SNR](./SNR.md), [OSNR](./OSNR.md).

## Installation of GNPy

### Python Virtual Environment

I always prefer using python's virtual environment `venev` because it doesn't affect native python configurations.

```bash
# make sure you have venv installed
python3 -m venv gnpy-env
source gnpy-env/bin/activate
```

### Installation

- First we are going to clone the repo:

  ```bash
  git clone https://github.com/Telecominfraproject/oopt-gnpy.git
  cd oopt-gnpy
  ```

- Then we will install the dependencies:

  ```bash
  pip install .
  ```

### Example

- From the directory `oopt-gnpy` execute this command:

  ```bash
  gnpy-transmission-example gnpy/example-data/edfa_example_network.json -e gnpy/example-data/eqpt_config.json
  ```
