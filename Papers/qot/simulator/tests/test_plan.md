# About

Test commands to verify the executions.

## Multi path detection from QoT

Command to execute the test:

```bash
python tests/test.py --src=london --dst=milan --bitrate=400 # from root simulator directory
```

At this point we can see multiple paths required (`fallback`, `2 x 200G-E-60`). Then we start from [simulation-plan](../sim_orchestrator/plan.md#75).

## Single-Request GMRSA Provisioning

```bash
python tests/test.py --src=london --dst=milan --bitrate=400                    # fallback (2 x 200G-E-60)
python tests/test.py --src=london --dst=paris --bitrate=100 --virtual-time=0   # new_big_pipe (400G-E-65)
```

Logs include `gmrsa_mode` and `physical_delta=(plugs=...,power_w=...,fsus=...)` alongside `mode`, `paths`, `total_slots`, `occupied_fsus`, `plugs`, `power_w`, and `uuid`. Optional `--api-url` defaults to `http://localhost:5000`.

## End-to-End GMRSA 7-Pillar Suite

Run the self-contained 7-pillar suite against the live API and reset the DB/graph afterward:

```bash
python tests/test.py --gmrsa-suite
```

Pillars verified against [sim_orchestrator/plan.md](../sim_orchestrator/plan.md):

1. **Step 4 — Big-Virtual-Pipe Promotion:** `london->paris: 100G` at `t=0.0` opens `400G-E-65` (`rem=300G`, `physical_delta={2, 45.4, 6}`).
2. **Step 1 — Bidirectional Single-Hop Grooming:** reverse `paris->london: 200G` grooms into the same pipe (`physical_delta={0, 0.0, 0}`, `rem=100G`).
3. **Strict Capacity + Best-Fit Selection:** `london->paris: 400G` rejects Pipe 1 (`100G` free) and opens Pipe 2; after releasing `400G`, `paris->london: 100G` picks active Pipe 1 (`idle_hits=0`).
4. **Step 2 — Full Multi-Hop Grooming & Atomic Teardown:** `amsterdam->paris: 200G` grooms across `(amsterdam, brussels)` + `(brussels, paris)` (`logical_hops=2`, `transit_gbps=200.0`), and `DEMAND_END` atomically restores `+200G` on both pipes (verified by reverse `paris->amsterdam: 200G`).
5. **Step 3 — Hybrid Partial Stitching:** `london->milan: 200G` reuses `(london, paris)` and bridges `(paris, milan)` (`400G-E-65`, `3` hops, `physical_delta={2, 45.4, 18}`).
6. **Step 5 — Fallback (Non-Pipe):** `london->milan: 400G` uses `2 x 200G-E-60` (`4 plugs, 86.0 W, 48 FSUs`, `total_pipes=0`) and releases immediately on `DEMAND_END` (`123/123` fibers `384/384` free, `0` active DB channels).
7. **Adaptive Idle Hold-Off Lifecycle:** warm `london<->paris` hold-off entry (`hold_gen=1, t=69.0`), idle reuse (`idle_hits=1, hold_gen=2`), stale `PIPE_TEARDOWN(hold_gen=1)` rejection (`skipped_reused=True`), active `PIPE_TEARDOWN(hold_gen=2)` release, and cold `berlin<->hamburg` immediate teardown (`45.0s > 30.0s`).

## GMRSA Sprint Verification

Command to verify each implemented GMRSA sprint with plain `key=value` logs (alongside `tests/test.py`):

```bash
python tests/test_gmrsa.py --sprint=1 # run Sprint 1 checks only
python tests/test_gmrsa.py --sprint=2 # run Sprint 2 checks only
python tests/test_gmrsa.py --sprint=3 # run Sprint 3 live HTTP lifecycle checks only
python tests/test_gmrsa.py --sprint=4 # run Sprint 4 simulator integrator & live 500-req checks only
python tests/test_gmrsa.py            # run all available sprint checks
```

Each sprint appends its verification stage to [tests/test_gmrsa.py](test_gmrsa.py), matching the roadmap in [tasks/gmrsa_implementation.md](../tasks/gmrsa_implementation.md).
