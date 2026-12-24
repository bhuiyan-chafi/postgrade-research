# About

Test commands to verify the executions on `main` (exact-bitrate single-path provisioning; lower-bitrate multi-path fallback is isolated on the `fallback` branch).

## Exact-bitrate QoT & blocking verification

Commands to execute from the root simulator directory:

```bash
# Infeasible 400G long-haul -> blocked with reason=path on main (splits into multiple paths on the fallback branch)
python tests/test.py --src=london --dst=milan --bitrate=400

# Feasible single-path requests -> status=SUCCESS, paths=1
python tests/test.py --src=london --dst=milan --bitrate=200
python tests/test.py --src=paris --dst=amsterdam --bitrate=400
```

See the full single-request workflow in [simulation-plan](../sim_orchestrator/plan.md#L75).
