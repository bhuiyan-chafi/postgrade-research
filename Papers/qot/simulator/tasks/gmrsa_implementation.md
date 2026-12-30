# GMRSA Implementation Plan (`gmrsa` Branch)

Implementation roadmap for **Grooming, Routing, Modulation, and Spectrum Assignment (`GMRSA`)** sitting on top of the `fallback` branch, following the finalized design in [sim_orchestrator/plan.md](sim_orchestrator/plan.md).

**Rules across all sprints:**

- Work sprint by sprint with code review and test verification before moving to the next sprint.
- Disposable sprint test scripts (`tests/_sprint*.py`) are run during the sprint and **deleted** once that sprint is verified and approved.
- Keep `eqpt_config.json` unmodified (strict GNPy `libyang` YANG validation).
- Keep all logging plain, simple `key=value` lines matching existing `app/*.py` and `tests/test.py` logs.
- Zero hard-coded pipe capacities inside GMRSA logic—drive all pipe capacities and hold-off knobs from `sim_orchestrator/parameters.py`.

---

## Sprint 1: Configuration, `_GMRSA_CACHE` Virtual Graph & Running-Mean Hold-Off Engine

**Goal:** Add dynamic GMRSA configuration parameters and build the core in-memory grooming state, Best-Fit pipe selector, bounded multi-hop BFS, and exact running-mean hold-off engine in a dedicated `app/gmrsa.py` module.

### Files to Modify / Create

- `sim_orchestrator/parameters.py` (modify)
- `app/gmrsa.py` (create)
- `app/helpers.py` (modify — hook `gmrsa.reset_gmrsa_state()` inside `update_graph_from_db()`)

### Tasks

1. **Add GMRSA parameters to `sim_orchestrator/parameters.py`:**
   - `grooming_pipe_capacities = [400]` (extensible to e.g. `[400, 800]` for future 800G studies)
   - `enable_multi_hop = True` (Step 2 toggle; `True` for main combined GMRSA runs, allows fast debugging / optional single-load ablation)
   - `enable_hybrid_stitching = True` (Step 3 toggle; `True` for main combined GMRSA runs, allows fast debugging / optional single-load ablation)
   - `hold_off_mode = "adaptive"` (`"none"` | `"fixed"` | `"adaptive"`)
   - `idle_hold_off = 10` (fixed timeout / initial seed before 2nd arrival, `0.167 H` in virtual seconds)
   - `cold_pair_threshold = initial_holding_time / 2` (Little's Law threshold $T_{\text{cold}} = H/2 = 30\text{ s}$: pairs with $\bar{\Delta}_{u,v} > T_{\text{cold}}$ skip Step 4 promotion and tear down immediately, naturally capping $\tau_{\text{hold}} \le 30\text{ s}$)
   - `random_seed = 42` (Common Random Numbers seed for deterministic cross-branch, cross-machine reproducibility)
   - `traffic_profile = "uniform"` (`"uniform"` | `"gravity"`)
   - `node_weights = { ... }` (distinct metropolitan area population weight in millions for each of the 28 COST 266 cities from Eurostat FUA / national stats—avoiding any arbitrary flat hub weight—used under `"gravity"` mode with pure population gravity $r = 0$, $P(u, v) = \frac{w_u \cdot w_v}{\sum_{a < b} w_a \cdot w_b}$, following De Maesschalck et al. 2003 and Dwivedi & Wagner OFC 2000; exact table defined in [common_adjustments.md](common_adjustments.md))
2. **Create `app/gmrsa.py` core data structures:**
   - `pair_key(u, v)` returning sorted undirected tuple `(min, max)` so `A->C` and `C->A` share the same pipe pool.
   - `get_eligible_pipe_capacities(requested_bitrate_gbps, supported_mode_bitrates_gbps)` intersecting `parameters.grooming_pipe_capacities` with `terminal_device` modes in `eqpt_config.json`, filtered to `cap >= requested_bitrate_gbps`, sorted descending (largest-feasible-first when opening new pipes).
   - Unified in-memory state:
     - `_GMRSA_CACHE: Dict[Tuple[str, str], List[Dict[str, Any]]]` — list of active/idle big-pipes per undirected pair, each storing `channel_uuid`, `pair`, `total_capacity_gbps`, `remaining_capacity_gbps`, `status` (`"active"` | `"idle"`), `hold_gen`, `pluggable_count`, `lightpath_power_w`, `occupied_fsus`, `mode_format`, and `demands` dict keyed by `demand_uuid` with `(demand_uuid, bitrate_gbps, status, start_time, end_time)`.
     - `_GMRSA_PIPES_BY_UUID` and `_GMRSA_DEMANDS` reverse indices for $\mathcal{O}(1)$ lookup and atomic multi-pipe teardown.
     - `_GMRSA_PAIR_STATS` per undirected pair tracking `first_arrival`, `last_arrival`, and `count` (in virtual time) for the exact running-mean gap $\bar{\Delta}_{u,v} = (t_{\text{arr}}^{(k)} - t_{\text{arr}}^{(1)}) / (k - 1)$ ($k \ge 2$; seed `idle_hold_off` at $k = 1$).
3. **Implement grooming lookup & running-mean hold-off functions in `app/gmrsa.py`:**
   - `record_pair_arrival(u, v, virtual_time)` updating `first_arrival`, `last_arrival`, and `count` for every demand arriving for or reusing undirected pair `(u, v)`.
   - `get_pair_mean_gap(u, v)` returning `idle_hold_off` when `count < 2`, else `(last_arrival - first_arrival) / (count - 1)`.
   - `compute_hold_off(u, v)` respecting `hold_off_mode`: `"none"` → `0.0`, `"fixed"` → `min(idle_hold_off, cold_pair_threshold)`, `"adaptive"` → `0.0` if $\bar{\Delta}_{u,v} > T_{\text{cold}}$ (`cold_pair_threshold`), else `mean_gap` (naturally $\le T_{\text{cold}}$).
   - `select_best_fit_pipe(u, v, bitrate_gbps)` enforcing strict `remaining_capacity_gbps >= bitrate_gbps` and picking the **Best-Fit (smallest `remaining_capacity_gbps`)** qualifying pipe (packing partially loaded pipes first so empty full-capacity pipes stay intact for large demands or drain cleanly).
   - `find_single_hop_pipe(src, dst, bitrate_gbps)` (Step 1).
   - `find_multi_hop_pipes(src, dst, bitrate_gbps, max_logical_hops)` (Step 2) running BFS on the simple graph of undirected pairs having a qualifying Best-Fit pipe with `remaining_capacity >= bitrate_gbps`, strictly bounded by `max_logical_hops = physical_shortest_hops`.
   - `register_big_pipe(...)`, `attach_demand_to_pipes(...)` (cancelling `idle` state, incrementing `hold_gen`, returning `idle_hits` and `idle_power_cancelled_w`), and `reset_gmrsa_state()`.
4. **Hook state reset:** Call `gmrsa.reset_gmrsa_state()` inside `helpers.update_graph_from_db()` so every `/api/graph/update` between Erlang runs starts clean.

### Sprint 1 Disposable Verification Tests (`tests/_sprint1_gmrsa_unit.py` — delete after Sprint 1)

- `py_compile` on `sim_orchestrator/parameters.py`, `app/gmrsa.py`, `app/helpers.py`.
- Verify undirected key symmetry (`("london", "paris") == ("paris", "london")`).
- Verify dynamic capacity filtering (`[400]` today; mock `[400, 800]` returns `[800, 400]` for `200G` and `[800]` for `600G`).
- Verify strict `remaining_capacity >= B_req` (a `400G` pipe with `200G` free rejects `400G`, accepts `200G` and `100G`).
- Verify Best-Fit picks the `200G`-free pipe over a `400G`-free idle pipe for a `200G` demand (while still rejecting any pipe with `< B_req` remaining).
- Verify multi-hop BFS finds 2-hop / 3-hop paths, enforces `max_logical_hops`, and skips pipes with insufficient residual capacity.
- Verify hold-off modes (`"none"` → `0 s`, `"fixed"` → `10 s`, `"adaptive"` seed `10 s` at `k=1`, exact running mean `(t_k - t_1)/(k - 1)` for `k >= 2`, and Little's Law cutoff `> cold_pair_threshold` (`30 s`) → `0 s`).
- Verify `reset_gmrsa_state()` clears all dicts and indices completely.

---

## Sprint 2: Matrix-Reduction Big-Pipe Probing, Hybrid Partial Stitching & 5-Step Provisioning

**Goal:** Implement check-before-commit big-pipe probing (reusing our existing bitwise matrix reduction + lazy QoT), Hybrid Partial Stitching (Step 3), direct big-pipe promotion (Step 4), and the full 5-step GMRSA provisioning pipeline.

### Files to Modify

- `app/qot.py` (modify)
- `app/helpers.py` (modify)
- `app/gmrsa.py` (modify)

### Tasks

1. **Add single-carrier big-pipe check helper in `app/qot.py`:**
   - `evaluate_big_pipe_segment_qot(node_candidates, spectrum_checker, slot_stager, requested_bit_rate, eligible_capacities_gbps, staged_bitmaps)`
   - Iterates `eligible_capacities_gbps` highest-first, restricts candidate modes to single-carrier (`required_transceivers == 1`) modes matching that capacity, and reuses `probe_qot_on_node_candidates_for_mode()` + `expand_node_to_parallel_for_spectrum_check(..., staged_bitmaps=staged_bitmaps)` + `_evaluate_single_path_gnpy()` (via `_QOT_COMB_CACHE`).
   - Stages slots into the caller's temporary `staged_bitmaps` (check-only; zero DB or `link_hash_map` mutation).
2. **Implement Hybrid Partial Stitching planner (Step 3) in `app/gmrsa.py` / `app/helpers.py`:**
   - Given `(src, dst, bitrate_gbps)` and distance-sorted physical candidate paths (`shortest_hops + 1`, with physical shortest-path hop count $H_{\text{phys}}$):
     - Partition a candidate node path into existing Best-Fit virtual pipes (`remaining_capacity >= bitrate_gbps`) and contiguous missing sub-path(s).
     - Enforce **at least one** existing/held pipe reused (never split from scratch) and total logical segments (`len(reused_pipes) + len(missing_segments)`) $\le H_{\text{phys}}$.
     - Run `evaluate_big_pipe_segment_qot()` across all missing segments sharing a single temporary `staged_bitmaps` (preventing cross-gap slot collisions).
     - Only if **every** missing segment passes both QoT and bitwise matrix-reduction spectrum check: commit each new bridge pipe via `spectrum_assignment()`, register them in `_GMRSA_CACHE`, and attach the single `demand_uuid` across both reused and newly committed pipes.
     - On any missing-segment failure: discard `staged_bitmaps` with zero DB/bitmap side effects and continue.
3. **Implement Step 4 (New Direct Big-Virtual-Pipe) & Step 5 (Normal `Fallback`):**
   - Step 4 tries `evaluate_big_pipe_segment_qot()` directly on `(src, dst)` for `eligible_capacities_gbps`, applying sub-rate promotion (`pipe_cap > B_req`, e.g. `100G`/`200G` → `400G-E-65`) only when `(src, dst)` is not a cold pair (`get_pair_mean_gap(src, dst) <= cold_pair_threshold`); cold pairs skip promotion and fall through to Step 5 (while full-rate demands with `B_req == pipe_cap` still try direct `400G` in Step 4). When feasible, commits via `spectrum_assignment()`, registers in `_GMRSA_CACHE`, and attaches `demand_uuid`.
   - Step 5 falls through to the existing `fallback` `path_computation_and_qot()` + `spectrum_assignment()` (not registered in `_GMRSA_CACHE`, never held idle).
4. **Add unified entry point `provision_gmrsa(src, dst, bitrate_gbps, virtual_time=0.0, holding_time=None)`:**
   - Executes Steps 1 → 2 (if `enable_multi_hop`) → 3 (if `enable_hybrid_stitching`) → 4 → 5 in strict priority order, updates running-mean arrival/reuse stats on every pair touched, and returns a structured result containing `status`, `provision_mode`, `demand_uuid`, `reused_pipes`, `new_pipes`, `logical_hops` ($L_d$), `transit_gbps` ($\max(0, L_d - 1) \cdot B_{\text{req}}$), `idle_hits`, `idle_power_cancelled_w`, `physical_delta`, `delivered_bitrate_gbps`, and `blocking_reason` (`"qot"` vs. `"spectrum"`).
   - Rename QoT blocking labels consistently (`blocking_reason = "qot"`, `skipped_for_qot` in `app/qot.py` / `app/helpers.py` / `app/routes.py`, synced with [common_adjustments.md](common_adjustments.md)).

### Sprint 2 Disposable Verification Tests (`tests/_sprint2_stitching_unit.py` — delete after Sprint 2)

- `py_compile` on `app/qot.py`, `app/helpers.py`, `app/gmrsa.py`.
- Verify Step 4 promotion (`100G` on a warm pair opens `400G-E-65` pipe with `300G` remaining, while `100G` on a cold pair with `mean_gap > cold_pair_threshold` skips promotion and provisions standalone `100G`), Step 1 single-hop grooming (`200G` reuses pipe with `physical_delta = 0`), Step 2 full multi-hop grooming across `(A, B) + (B, C)` (`physical_delta = 0`), Step 3 hybrid partial stitching (`(held A, B) + (new B, C)` commits only `(B, C)`), and Step 5 fallback on long path with 0 existing chunks.
- Verify atomic rollback when a missing bridge segment fails QoT or spectrum: `link_hash_map`, graph bitmaps, DB, and `_GMRSA_CACHE` remain completely unchanged.
- Verify shared `staged_bitmaps` prevents slot collisions when two missing gaps share a physical link.

---

## Sprint 3: Two-Event Teardown Lifecycle & Flask API Integration

**Goal:** Implement `DEMAND_END` and `PIPE_TEARDOWN` (with `hold_gen` race protection), wire `provision_gmrsa` and two-event teardown into Flask routes, and verify end-to-end HTTP API behavior against Docker.

### Files to Modify

- `app/gmrsa.py` (modify)
- `app/helpers.py` (modify)
- `app/routes.py` (modify)
- `app/qot.py` (modify — include `_GMRSA_CACHE` summary in `log_lazy_cache_stats`)

### Tasks

1. **Implement two-event teardown in `app/gmrsa.py` & `app/helpers.py`:**
   - `teardown_demand(demand_uuid, virtual_time=0.0)`:
     - If `demand_uuid` is in `_GMRSA_DEMANDS`: remove demand from every traversed pipe, restore `remaining_capacity += bitrate_gbps`, and for each pipe that now has `0` active demands:
       - Compute $\tau_{\text{hold}} = \text{compute\_hold\_off}(u, v)$.
       - If $\tau_{\text{hold}} \le 0$: immediately call `helpers.teardown_lightpath(pipe.channel_uuid)`, remove pipe from `_GMRSA_CACHE`, and append to `released_pipes`.
       - If $\tau_{\text{hold}} > 0$: set `pipe.status = "idle"`, increment `pipe.hold_gen += 1`, add `pipe.lightpath_power_w` to `idle_power_added_w`, and append `{channel_uuid, hold_gen, teardown_time: virtual_time + tau_hold, pluggable_count, lightpath_power_w, occupied_fsus}` to `scheduled_holdoffs`.
     - Otherwise (non-pipe fallback lightpath): immediately call `helpers.teardown_lightpath(demand_uuid)` and return it in `released_pipes`.
   - `teardown_idle_pipe(channel_uuid, hold_gen, virtual_time=0.0)`:
     - Look up pipe in `_GMRSA_PIPES_BY_UUID`.
     - If missing, `status != "idle"`, or `pipe.hold_gen != hold_gen`: return `released=False, skipped_reused=True` (no-op).
     - Otherwise: call `helpers.teardown_lightpath(channel_uuid)`, delete pipe from `_GMRSA_CACHE`, and return `released=True`, `released_pipes=[...]`, `idle_power_removed_w=pipe.lightpath_power_w`.
2. **Update `/api/provision` in `app/routes.py`:**
   - Read optional `virtual_time` (float, default `0.0`) and `holding_time` (optional float).
   - Time the pure decision algorithm (`algo_time_ms` via `time.perf_counter()`, excluding HTTP serialization and PostgreSQL commit I/O) and return `"algo_time_ms"` in the response JSON.
   - Delegate to `provision_gmrsa(...)`, record failed lightpath on block (`db.record_failed_lightpath`), and include `"gmrsa"` block (`provision_mode`, `demand_uuid`, `reused_pipes`, `new_pipes`, `logical_hops`, `transit_gbps`, `idle_hits`, `idle_power_cancelled_w`, `physical_delta`) alongside `"resources"`, `"spectrum_assignment"`, `"paths"`, and `"qot"`.
3. **Update `/api/teardown` in `app/routes.py`:**
   - Accept `uuid`, optional `event_type` (`"demand"` default | `"pipe"`), optional `hold_gen` (int), optional `virtual_time` (float, default `0.0`).
   - Dispatch to `teardown_demand(...)` or `teardown_idle_pipe(...)` and return `{status, event_type, channel_uuid, released_pipes, scheduled_holdoffs, skipped_reused, idle_power_added_w, idle_power_removed_w}`.
4. **Update `/api/cache/stats`:** Report active/idle pipe counts and `_GMRSA_CACHE` memory footprint alongside existing `_QOT_COMB_CACHE` stats.

### Sprint 3 Disposable Verification Tests (`tests/_sprint3_api_lifecycle.py` — delete after Sprint 3)

- `py_compile` on `app/gmrsa.py`, `app/helpers.py`, `app/routes.py`, `app/qot.py`.
- Live HTTP test against `http://localhost:5000`:
  1. `POST /api/graph/update` resets DB & `_GMRSA_CACHE`.
  2. `A->C: 100G` at `t=0.0` → opens `400G` pipe (`provision_mode="new_big_pipe"`, `physical_delta={plugs:2, power_w:45.4, occupied_fsus:6*h}`).
  3. `C->A: 200G` at `t=12.0` → bidirectional single-hop hit (`provision_mode="single_hop_groomed"`, `physical_delta={0, 0.0, 0}`).
  4. `DEMAND_END` of `100G` at `t=30.0` → pipe stays active (`released_pipes=[]`, `scheduled_holdoffs=[]`).
  5. `DEMAND_END` of `200G` at `t=57.0` → pipe becomes `idle` (`released_pipes=[]`, `scheduled_holdoffs=[{hold_gen:1, teardown_time:57+tau}]`, `idle_power_added_w=45.4`).
  6. New `A->C: 400G` at `t=60.0` (during hold-off) → reuses idle pipe (`idle_hits=1`, `idle_power_cancelled_w=45.4`).
  7. Stale `PIPE_TEARDOWN(hold_gen=1)` → `skipped_reused=True`, bitmaps untouched.
  8. `DEMAND_END` of `400G` + matching `PIPE_TEARDOWN(hold_gen=2)` → releases optical spectrum & DB back to `384/384` free FSUs.
  9. Cold-pair test (`t_arr - last_arr > cold_pair_threshold`) → `DEMAND_END` releases pipe immediately (`tau_hold=0`, `scheduled_holdoffs=[]`).

---

## Sprint 4: Continuous-Time Simulator Integrator ($O(t)$ vs. $D(t)$) & `"gmrsa"` Reporting

**Goal:** Update `sim_orchestrator/helpers.py` and `sim_orchestrator/simulator.py` to integrate physical lit channels $O(t)$ (including idle hold-off energy $E_{\text{idle}}$) separately from active client demands $D(t)$, handle the two-event heap (`DEMAND_END` and `PIPE_TEARDOWN`), and emit the `"gmrsa"` JSON telemetry block.

### Files to Modify

- `sim_orchestrator/helpers.py` (modify)
- `sim_orchestrator/simulator.py` (modify)

### Tasks

1. **Extend continuous-time window accumulators in `sim_orchestrator/helpers.py`:**
   - Add `"idle_energy_j": 0.0` and `"transit_gbit": 0.0` to `_new_window_acc()`.
   - Add `active_idle_power_w: float` and `active_transit_gbps: float` parameters to `_advance_integrator()`, integrating `idle_energy_j += active_idle_power_w * dt` and `transit_gbit += active_transit_gbps * dt` strictly clipped to `[0, t_0]` and `[t_0, t_1]`.
   - Compute `idle_energy_pct = round((idle_energy_j / energy_j) * 100.0, 2)` (when `energy_j > 0`, else `0.0`), `total_transit_gbit = round(transit_gbit, 2)`, and `avg_transit_gbps = round(transit_gbit / window_s, 2)` (when `window_s > 0`, else `0.0`) inside `_summarize_window()`.
2. **Update API helpers (`provision_lightpath`, `teardown_lightpath`) in `sim_orchestrator/helpers.py`:**
   - `provision_lightpath(src, dst, bitrate, virtual_time=0.0, holding_time=None)` sends `virtual_time` and `holding_time` to `/api/provision`.
   - `teardown_lightpath(target_uuid, event_type="demand", hold_gen=None, virtual_time=0.0)` returns the parsed JSON response (`released_pipes`, `scheduled_holdoffs`, `skipped_reused`, `idle_power_added_w`, `idle_power_removed_w`).
3. **Upgrade `run_erlang_simulation()` to the two-event heap:**
   - Heap entries: `(event_time, seq_id, event_type, target_uuid, payload)` where `event_type` is `"DEMAND_END"` or `"PIPE_TEARDOWN"`.
   - On `DEMAND_END`:
     - Advance integrator to `end_time`, subtract `demand_bitrate_gbps` from `active_bitrate_gbps` and `demand_transit_gbps` from `active_transit_gbps`.
     - Call `teardown_lightpath(demand_uuid, event_type="demand", virtual_time=end_time)`.
     - Subtract `released_pipes` from `active_plugs`, `active_power_w`, `active_occupied_fsus`.
     - Add `idle_power_added_w` to `active_idle_power_w` and push a `"PIPE_TEARDOWN"` event for each entry in `scheduled_holdoffs`.
   - On `PIPE_TEARDOWN`:
     - Advance integrator to `teardown_time`, call `teardown_lightpath(channel_uuid, event_type="pipe", hold_gen=hold_gen, virtual_time=teardown_time)`.
     - If not `skipped_reused`: subtract `released_pipes` from `active_plugs`, `active_power_w`, `active_occupied_fsus`, subtract `idle_power_removed_w` from `active_idle_power_w`, and increment steady-state `idle_pipe_timeouts` (when `teardown_time >= transient_duration`).
   - On successful `provision_lightpath`:
     - Use `gmrsa["physical_delta"]` to increment `active_plugs`, `active_power_w`, `active_occupied_fsus`.
     - Subtract `gmrsa["idle_power_cancelled_w"]` from `active_idle_power_w`.
     - Add `delivered_bitrate_gbps` ONCE to `active_bitrate_gbps`, add `gmrsa["transit_gbps"]` (`max(0, L_d - 1) * bitrate_gbps`) to `active_transit_gbps`, and push `"DEMAND_END"` onto `active_heap`.
     - In steady state (`virtual_time >= transient_duration`), increment the matching `provision_mode` counter (`single_hop_groomed`, `multi_hop_groomed`, `hybrid_stitched`, `new_big_pipe`, `fallback`), `optical_pipe_setups += len(gmrsa["new_pipes"])`, and `idle_pipe_hits += gmrsa["idle_hits"]`.
   - **Common Random Numbers (`random_seed`) & `algo_time_ms`:** Instantiate a dedicated local `rng = random.Random(random_seed)` per Erlang run (isolated from global `random`, deterministic across OS/CPU architectures), pass `rng` into `_sample_src_dst()`, and **draw `duration = rng.expovariate(holding_rate)` unconditionally BEFORE calling `provision_lightpath()`** so blocked vs. accepted differences never desynchronize the arrival stream across `Base`, `Fallback`, and `GMRSA`. Accumulate `res.get("algo_time_ms", 0.0)` across all requests to report `avg_algo_time_ms` alongside `avg_execution_time_ms`.
   - Support `traffic_profile`: `"uniform"` via `rng.sample(nodes, 2)` vs. `"gravity"` via an exact precomputed 378-pair cumulative-weight sampler (`_build_gravity_sampler` + `_sample_src_dst`) using `parameters.node_weights`, yielding exact $P(\{u, v\}) = \frac{w_u \cdot w_v}{\sum_{a < b} w_a \cdot w_b}$ ($r = 0$, pure population gravity) in $\mathcal{O}(\log 378)$ per request.
   - Track **Bandwidth Blocking Probability (`BBP`)** (`offered_bitrate_gbps`, `blocked_bitrate_gbps`) and **per-bitrate blocking** (`requests`, `blocked`, `blocking_probability` per rate class `100G`/`200G`/`400G`) during steady state, and rename `blocked_due_to_path` / `blocked_requests_path` → `blocked_due_to_qot` / `blocked_requests_qot` (synced with [common_adjustments.md](common_adjustments.md)).
   - Preserve `max_requests`, `stop_reason`, `execution_time_sec`, and `avg_execution_time_ms`.
   - Clamp counters cleanly (`max(0, ...)`) and snap all physical/idle/transit counters to `0` when `active_heap` drains empty.
4. **Update `write_erlang_result()` and `sim_orchestrator/simulator.py`:**
   - Include `traffic_profile`, `random_seed`, `bandwidth_blocking_probability`, `per_bitrate_blocking`, `avg_algo_time_ms`, and `"gmrsa"` dict (`single_hop_groomed`, `multi_hop_groomed`, `hybrid_stitched`, `new_big_pipe`, `fallback`, `optical_pipe_setups`, `setups_per_accepted_demand`, `idle_pipe_hits`, `idle_pipe_timeouts`, `idle_energy_pct`, `total_transit_gbit`, `avg_transit_gbps`) in JSON output.
   - Keep checkpoint and per-Erlang summary logs simple plain-text `key=value` format (appending `idle_e=%.2f%%` in `simulator.py`).

### Sprint 4 Disposable Verification Tests (`tests/_sprint4_sim_verify.py` — delete after Sprint 4)

- `py_compile` on `sim_orchestrator/helpers.py`, `sim_orchestrator/simulator.py`.
- Deterministic analytical timeline test (exact hand-calculated assertions):
  - `t=0..10`: `100G` in `400G` pipe (`45.4 W`, `100 Gbps`, `0 W` idle, `0 Gbps` transit)
  - `t=10..20`: `200G` 2-hop multi-hop groomed (`L_d = 2`, `45.4 W`, `300 Gbps`, `0 W` idle, `200 Gbps` transit)
  - `t=20..30`: pipe idle hold-off (`45.4 W`, `0 Gbps`, `45.4 W` idle, `0 Gbps` transit)
  - Verify exact `total_energy_j = 1362.0`, `idle_energy_j = 454.0`, `idle_energy_pct = 33.33`, `total_data_gbit = 4000.0`, `total_transit_gbit = 2000.0`, `avg_transit_gbps = 66.67`, `e_bit = 0.3405`, `avg_occupied_fsus = 12.0`, `occupied_fsus_per_gbps = 0.09`.
- Gravity sampling + BBP / per-bitrate unit assertions: verify `src != dst`, empirical gravity frequencies match exact $P(\{u, v\}) \propto w_u \cdot w_v$ (`(london, paris)` `> 100×` `(strasbourg, zagreb)`), and `8` passed `100G` + `2` blocked `400G` gives `BP = 0.2`, `BBP = 0.5`, `BP_100G = 0.0`, `BP_400G = 1.0`.
- Live in-memory smoke run (`500–1000` steady requests, mixed `100G/200G/400G` at `load=1500`):
  - Assert `single_hop_groomed + multi_hop_groomed + hybrid_stitched + new_big_pipe + fallback == successful_requests`.
  - Assert `0.0 <= idle_energy_pct <= 100.0`, `avg_power_w > 0`, `avg_occupied_fsus > 0`, `bandwidth_blocking_probability`, `per_bitrate_blocking`, `traffic_profile`, and `stop_reason` are present.
  - Assert `reset_topology()` restores DB cleanly afterward.

---

## Sprint 5: Permanent End-to-End Test Suite (`tests/test.py`) & Test Plan (`tests/test_plan.md`)

**Goal:** Update `tests/test.py` so the user can verify both single requests and a comprehensive end-to-end GMRSA test suite covering every mechanism discussed, and update `tests/test_plan.md` to document the new test approach.

### Files to Modify

- `tests/test.py` (modify)
- `tests/test_plan.md` (modify)

### Tasks

1. **Update `tests/test.py`:**
   - Keep existing single-request CLI (`python tests/test.py --src=... --dst=... --bitrate=...`), adding optional `--virtual-time` (default `0.0`) and logging `gmrsa_mode` + `physical_delta` alongside `mode`, `paths`, `total_slots`, `occupied_fsus`, `plugs`, `power_w`, and `uuid` in the existing plain `key=value` format.
   - Add `--gmrsa-suite` flag (`python tests/test.py --gmrsa-suite`) that runs a deterministic, self-contained verification suite against `http://localhost:5000` (starting and ending with `/api/graph/update` topology reset) verifying all 7 GMRSA pillars with explicit assertions:
     1. **Step 4 — Big-Virtual-Pipe Promotion:** `100G` on a short QoT-feasible pair opens a `400G-E-65` pipe (`300G` remaining, `2` plugs, `45.4 W`, `6*h` FSUs).
     2. **Step 1 — Bidirectional Single-Hop Grooming:** reverse `200G` demand grooms into the same undirected pipe (`physical_delta = 0`, `100G` remaining).
     3. **Strict Capacity + Best-Fit Selection:** `400G` demand cannot use the `100G`-remaining pipe (opens a 2nd `400G` pipe), and a subsequent `100G` demand picks the Best-Fit qualifying pipe (the 1st pipe with `100G` free over the 2nd pipe with `400G` free).
     4. **Step 2 — Full Multi-Hop Grooming:** two existing `400G` pipes `(A, B)` and `(B, C)` carry an `A->C` demand (`physical_delta = 0`), and `DEMAND_END` releases capacity on both pipes atomically.
     5. **Step 3 — Hybrid Partial Stitching (Matrix Reduction):** reusing an existing `(A, B)` pipe while bridging missing `(B, C)` via bitwise matrix reduction commits physical delta ONLY for `(B, C)` and counts throughput once.
     6. **Step 5 — Fallback (Non-Pipe):** long-haul `400G` (`london -> milan`) with no usable chunks falls back to `2 × 200G-E-60` and releases optical spectrum immediately on `DEMAND_END` (no hold-off).
     7. **Adaptive Idle Hold-Off Lifecycle:** verifies `DEMAND_END` → `idle` hold-off (`hold_gen=1`), running-mean gap update, reuse hit during hold-off (`idle_hits=1`, `hold_gen=2`), stale `PIPE_TEARDOWN(hold_gen=1)` ignored (`skipped_reused=True`), active `PIPE_TEARDOWN(hold_gen=2)` releases spectrum/DB cleanly, and cold gap (`> cold_pair_threshold`, `30 s`) tears down immediately (`tau_hold=0`).
2. **Update `tests/test_plan.md`:**
   - Document single-request verification commands (including `london -> milan 400G` fallback check and short-pair big-pipe promotion check).
   - Document the `python tests/test.py --gmrsa-suite` command and list the 7 verified GMRSA behaviors with links to [sim_orchestrator/plan.md](../sim_orchestrator/plan.md).

### Final Verification

- Confirm zero leftover disposable `tests/_sprint*.py` files exist.
- Run `python tests/test.py --src=london --dst=milan --bitrate=400` and `python tests/test.py --gmrsa-suite` cleanly with exit code `0`.
- Run `git status` and review final diffs across all touched files before committing to `gmrsa`.
