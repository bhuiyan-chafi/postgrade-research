# About

This document details the simulation plan.

## Script

The `simulation.py` will be executed to start the simulation for a specific test case. I want to run the simulation with this command:

```bash
python simulator.py --network-load=50 --test-case=economic
```

## Simulation Workflow

Once the script is executed it should check the current parameters in [parameters.py](parameters.py).

### Initial load

The first task is to set the `initial_load` to what I specified. For example if the specified load is
