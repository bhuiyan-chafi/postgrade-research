# Common Cross-Branch Adjustments (`main`, `fallback`, `gmrsa`)

This document tracks the shared simulator, metric, and documentation upgrades that must stay identical across **`main` (Base)**, **`fallback`**, and **`gmrsa`** so all three branches remain strictly apples-to-apples comparable for paper experiments.

> **Important:** Do **not** modify `eqpt_config.json` with non-YANG keys (GNPy validates it strictly via `libyang`). Keep logging plain `key=value` text matching existing `sim_orchestrator/` logs.

---

## 1. Traffic Profile (`uniform` vs. COST 266 Population `gravity`)

### Why

Under `"uniform"` traffic (`random.sample(nodes, 2)`), all 378 city pairs receive identical arrival rates. Real Pan-European backbones exhibit strong city-size skew. Supporting both `"uniform"` and `"gravity"` across **all three branches** ensures fair comparison (all three branches must use the exact same `traffic_profile` and `node_weights` on every comparison plot/table).

### Weight-Selection Rationale, Model & Citations

- **Why distinct per-city weights (not a flat hub weight):** Rather than arbitrarily declaring a binary "busy vs. non-busy" subset and giving every hub the same flat weight (e.g., `4.0`), **each of the 28 COST 266 cities receives its own individual weight $w_i$** taken directly from published metropolitan area populations (in millions, from Eurostat Functional Urban Areas supplemented by UK ONS, Swiss FSO, and Serbian SORS national statistics for non-EU cities). Because pair probabilities are normalized across all 378 pairs, only relative population ratios matter—producing a natural, objective hot-to-cold hierarchy (`london`, `paris`, `madrid`, ..., `zagreb`, `strasbourg`) with zero arbitrary hand-tuned weights.
- **Why pure population gravity ($r = 0$, no distance decay):** The general gravity formula is $P(u, v) \propto \frac{w_u \cdot w_v}{D_{u,v}^r}$. Setting $r = 0$:
  $$P(\{u, v\}) = \frac{w_u \cdot w_v}{\sum_{a < b} w_a \cdot w_b} \qquad (u \ne v)$$
  generates realistic hot-vs.-cold pair skew without artificially shortening average path lengths (whereas $r > 0$ shifts traffic toward short hops, which could unfairly favor `400G` QoT feasibility).

**References to cite:**

- S. De Maesschalck, D. Colle, I. Lievens, M. Pickavet, P. Demeester, C. Mauz, M. Jaeger, R. Inkret, B. Mikac, and J. Derkacz, *"Pan-European Optical Transport Networks: An Availability-based Comparison,"* *Photonic Network Communications*, vol. 5, no. 3, pp. 203–225, 2003 (doi: `10.1023/A:1023088418684`).
- A. Dwivedi and R. E. Wagner, *"Traffic model for USA long-distance optical network,"* in *Proc. Optical Fiber Communication Conference (OFC)*, 2000, pp. 156–158.
- Eurostat Functional Urban Areas (FUA) metropolitan population statistics (plus UK ONS, Swiss FSO, and Serbian SORS for non-EU COST 266 cities).

### Code Changes

1. **`sim_orchestrator/parameters.py`** (add identically on `main`, `fallback`, `gmrsa`):

   ```python
   # Traffic distribution profile: "uniform" (all weights = 1.0) | "gravity" (COST 266 metro population weights)
   traffic_profile = "uniform"

   # Metropolitan area population weights (millions) for the 28 COST 266 BT cities (Eurostat FUA / national stats)
   node_weights = {
       "london": 14.3,
       "paris": 12.4,
       "madrid": 6.8,
       "barcelona": 5.5,
       "berlin": 5.3,
       "milan": 5.0,
       "rome": 4.3,
       "athens": 3.6,
       "hamburg": 3.3,
       "warsaw": 3.1,
       "budapest": 3.0,
       "amsterdam": 2.9,
       "munich": 2.9,
       "vienna": 2.9,
       "frankfurt": 2.7,
       "brussels": 2.5,
       "stockholm": 2.4,
       "lyon": 2.3,
       "prague": 2.2,
       "copenhagen": 2.1,
       "dublin": 2.1,
       "glasgow": 1.8,
       "belgrade": 1.7,
       "zurich": 1.6,
       "oslo": 1.5,
       "bordeaux": 1.4,
       "zagreb": 1.1,
       "strasbourg": 0.9,
   }
   ```

   *(Verify/adjust individual numbers against the exact Eurostat table version you cite in the paper—keeping the exact same dict across all three branches.)*

2. **`sim_orchestrator/helpers.py`** (precompute the 378 undirected pairs + cumulative weights once per Erlang run so sampling is both $\mathcal{O}(\log 378)$ fast and mathematically exact—avoiding the $W - w_u$ distortion of sequential 2-step `random.choices`):

   ```python
   def _build_gravity_sampler(
       nodes: list[str],
       node_weights: Dict[str, float],
   ) -> tuple[list[tuple[str, str]], list[float]]:
       pairs: list[tuple[str, str]] = []
       cum_weights: list[float] = []
       total = 0.0
       for i in range(len(nodes)):
           wi = float(node_weights.get(nodes[i], 1.0))
           for j in range(i + 1, len(nodes)):
               wj = float(node_weights.get(nodes[j], 1.0))
               total += wi * wj
               pairs.append((nodes[i], nodes[j]))
               cum_weights.append(total)
       return pairs, cum_weights


   def _sample_src_dst(
       nodes: list[str],
       traffic_profile: str,
       rng: random.Random,
       gravity_pairs: Optional[list[tuple[str, str]]] = None,
       gravity_cum_weights: Optional[list[float]] = None,
   ) -> tuple[str, str]:
       if traffic_profile == "gravity" and gravity_pairs and gravity_cum_weights:
           u, v = rng.choices(gravity_pairs, cum_weights=gravity_cum_weights, k=1)[0]
           return (u, v) if rng.random() < 0.5 else (v, u)
       src, dst = rng.sample(nodes, 2)
       return src, dst
   ```

   - Read `traffic_profile = str(getattr(parameters, "traffic_profile", "uniform")).strip().lower()` and `node_weights = dict(getattr(parameters, "node_weights", {}))` once at the start of `run_erlang_simulation()`, precomputing `gravity_pairs, gravity_cum_weights = _build_gravity_sampler(nodes, node_weights)` when `traffic_profile == "gravity"`.
   - Include `"traffic_profile": traffic_profile` in `run_erlang_simulation()` return dict and `write_erlang_result()` JSON output.

3. **`sim_orchestrator/simulator.py`**:
   - Add `traffic_profile=%s` to the startup `Simulation Parameters:` log line.

---

## 2. Bandwidth Blocking Probability (`BBP`) & Per-Bitrate Blocking (`per_bitrate_blocking`)

### Why

With heterogeneous bitrates (`100G`, `200G`, `400G`), Request Blocking Probability (`BP`) treats a blocked `400G` demand the same as a blocked `100G` demand, masking traffic volume loss and per-rate unfairness (e.g., `400G` starving under `Base`). Journal papers in EONs require **BBP** and **per-bitrate blocking** alongside `BP`.

### Equations

During steady state:
$$\text{BBP} = \frac{\sum_{i \in \text{blocked}} B_{\text{req}, i}}{\sum_{i \in \text{steady}} B_{\text{req}, i}}, \qquad \text{BP}_r = \frac{N_{\text{blocked}, r}}{N_{\text{steady}, r}} \quad (r \in \{100, 200, 400\}\text{ Gbps})$$

### Code Changes (`sim_orchestrator/helpers.py`)

1. Initialize steady-state accumulators in `run_erlang_simulation()`:

   ```python
   offered_bitrate_gbps = 0.0
   blocked_bitrate_gbps = 0.0
   per_bitrate_counts: Dict[str, Dict[str, int]] = {
       f"{int(br)}G": {"requests": 0, "blocked": 0}
       for br in bit_rates
   }
   ```

2. On every steady-state request (`bitrate`):

   ```python
   br_key = f"{int(bitrate)}G"
   offered_bitrate_gbps += float(bitrate)
   per_bitrate_counts[br_key]["requests"] += 1
   if res.get("status") != "SUCCESS":
       blocked_bitrate_gbps += float(bitrate)
       per_bitrate_counts[br_key]["blocked"] += 1
   ```

3. Compute summary at the end of `run_erlang_simulation()`:

   ```python
   bbp = round(blocked_bitrate_gbps / offered_bitrate_gbps, 6) if offered_bitrate_gbps > 0.0 else 0.0
   per_bitrate_blocking = {
       k: {
           "requests": v["requests"],
           "blocked": v["blocked"],
           "blocking_probability": round(v["blocked"] / v["requests"], 6) if v["requests"] > 0 else 0.0,
       }
       for k, v in per_bitrate_counts.items()
   }
   ```

4. Add `"bandwidth_blocking_probability": bbp` and `"per_bitrate_blocking": per_bitrate_blocking` to both `run_erlang_simulation()` return dict and `write_erlang_result()` JSON output (keep all existing keys intact).

---

## 3. Rename `"path"` Blocking → `"qot"` (QoT / Reach) Blocking Across All Branches

### Why

Calling QoT/OSNR reach infeasibility `"path"` blocking is non-standard in optical networking papers (where "path blocking" can be misread as disconnected topology). Renaming it consistently to `"qot"` across `main`, `fallback`, and `gmrsa` keeps logs, JSON results, and paper terminology aligned.

### Code & Output Renames (Apply Identically on `main`, `fallback`, `gmrsa`)

- **`app/qot.py` & `app/helpers.py`:** `blocking_reason = "path"` → `"qot"`, `skipped_for_path` → `skipped_for_qot`.
- **`app/routes.py`:** default `blocking_reason` `"path"` → `"qot"`, and update error message to `"No QoT-feasible path found between '{src}' and '{dst}'."`.
- **`sim_orchestrator/helpers.py`:**
  - `transient_blocked_path` → `transient_blocked_qot`, `blocked_due_to_path` → `blocked_due_to_qot`.
  - Transient and `[1000]` checkpoint log keys: `blocked_requests_path=` → `blocked_requests_qot=`.
  - JSON record key: `"blocked_due_to_path"` → `"blocked_due_to_qot"`.
- *(Optional for existing `sim_orchestrator/results/*.txt` files: replace `"blocked_due_to_path"` → `"blocked_due_to_qot"` so prior results match the new schema without re-running.)*

---

## 4. Documentation & Terminology Fixes in `sim_orchestrator/plan.md`

Sync these documentation fixes from `gmrsa` back to `main` and `fallback`:

1. **`## Idea` (Physics & Mode Justification — M1 / M2):**
   - Replace *"higher bandwidth enables 8/16/32/64 QAM / too many constellation points creates noise"* with accurate physics: symbol rate (bandwidth) and modulation order are independent knobs ($R_b \approx 2 \cdot \log_2(M) \cdot R_s$ net of overhead); higher-order QAM (`16QAM` in `400G-E-65` vs. `QPSK` in `100G-O-31.5` / `200G-E-60`) shrinks Euclidean constellation spacing and requires higher received GSNR (shorter reach).
   - Ensure consistent mode mapping (`100G -> 3 FSUs`, `200G -> 6 FSUs`, `400G -> 6 FSUs`).
   - Add the datasheet justification for excluding `200G-O-31.5` (`3 FSUs`, `19.7 W`): long-haul QPSK `200G` requires `60.5 GBd` (`6 FSUs`, `200G-E-60`), while `200G-O-31.5` (16QAM, OpenROADM FEC) requires `19.1 dB/12.5 GHz` ROSNR = **`15.07 dB` in-band SNR** (`+1.60 dB` stricter and shorter reach than even `400G-E-65`'s `13.47 dB`, which already fails QoT on ~70% of COST 266 pairs).
2. **QoT Approximation & Blocking Wording (M8 / m4):**
   - State *"per-frequency GSNR under a full-load homogeneous comb approximation"* (rather than overclaiming *"exact"* or *"worst-case"* under mixed-mode loading).
   - Update `blocking_reason = "path"` / `blocked_due_to_path` / `blocked_requests_path` → `"qot"` / `blocked_due_to_qot` / `blocked_requests_qot` (QoT / reach blocking).
3. **Multi-Path Differential Delay / Zero-Skew Priority (`fallback` / `gmrsa` — m1):**
   - Note that `runtime_paths` exhausts all parallel fibers and disjoint slot blocks on the same node path (`Candidate[1]`, identical fiber bundle lengths $\implies 0\text{ ms}$ skew) before spilling onto alternate node combinations (`Candidate[2..N]`), so differential propagation delay occurs only in the last-resort cross-route spill-over case (accommodated by flow-level IP ECMP/LAG or OTN VCAT deskew buffers across `shortest_hops + 1` paths).
4. **System Boundary (`##### Power Consumption`):**
   - Standardize on **IP-over-DWDM (`400GE` router ports, $\delta_{\text{client}} = 0\text{ W}$, bidirectional symmetric demands)** while excluding static always-on OLS hardware (ROADMs/EDFAs).
5. **Common Random Numbers (`random_seed`, m7) & Pure Algorithm Timing (`avg_algo_time_ms`, m8):**
   - Add `random_seed = 42` to `sim_orchestrator/parameters.py` across all three branches.
   - Instantiate a dedicated `rng = random.Random(random_seed)` per Erlang run (deterministic Mersenne Twister across Linux/macOS/Windows/x86/ARM) and **draw `duration = rng.expovariate(holding_rate)` unconditionally BEFORE calling `provision_lightpath()`** so blocked vs. accepted differences never desynchronize the arrival stream across `Base`, `Fallback`, and `GMRSA`.
   - Measure pure controller decision time (`algo_time_ms`, excluding HTTP serialization & PostgreSQL commit I/O) inside `app/routes.py` `/api/provision` and report `"random_seed"` and `"avg_algo_time_ms"` in `write_erlang_result()` JSON.
6. **Add `BBP`, `per_bitrate_blocking`, and `traffic_profile` (`uniform` / `gravity`)** sections + citations to `plan.md`.

---

## 5. Branch Sync Checklist

| Item | `main` (Base) | `fallback` | `gmrsa` |
| --- | --- | --- | --- |
| `traffic_profile` + `node_weights` in `parameters.py` & `helpers.py` | To implement | To implement | Planned in Sprint 1 & 4 |
| `random_seed` (CRN with pre-drawn `duration`) + `avg_algo_time_ms` | To implement | To implement | Planned in Sprint 1, 3 & 4 |
| `BBP` + `per_bitrate_blocking` in `sim_orchestrator/helpers.py` | To implement | To implement | Planned in Sprint 4 |
| Rename `"path"` blocking → `"qot"` (`blocked_due_to_qot`) in code & logs | To implement | To implement | Planned in Sprint 2–4 |
| `plan.md` physics/mode/QoT/skew/boundary/BBP/gravity fixes | To sync | To sync | Already updated |
| `max_requests` & `stop_reason` | Already done | Already done | Already done |
| `avg_occupied_fsus`, `occupied_fsus_per_gbps`, $u_{\text{Gbps}}$ | Already done | Already done | Already done |

---

## 6. Verification Checklist (Run on Each Branch After Porting)

1. `python3 -m py_compile app/qot.py app/helpers.py app/routes.py sim_orchestrator/parameters.py sim_orchestrator/helpers.py sim_orchestrator/simulator.py`
2. **Gravity sampling unit test:** Draw `100,000` samples under `traffic_profile = "gravity"` and assert:
   - `src != dst` always.
   - Empirical pair frequencies match theoretical $P(\{u, v\}) \propto w_u \cdot w_v$ (e.g., `(london, paris)` frequency is `> 100×` `(strasbourg, zagreb)`).
   - Under `traffic_profile = "uniform"`, empirical frequencies across pairs are uniform.
3. **BBP & per-bitrate blocking unit test:** Verify that `8` passed `100G` + `2` blocked `400G` gives `blocking_probability = 0.2`, `bandwidth_blocking_probability = 0.5`, `per_bitrate_blocking["100G"]["blocking_probability"] = 0.0`, and `per_bitrate_blocking["400G"]["blocking_probability"] = 1.0`.
4. **JSON schema check:** Run a compact smoke test (`min_requests = 100`, `max_requests = 200`) and verify `"blocked_due_to_qot"`, `"traffic_profile"`, `"bandwidth_blocking_probability"`, `"per_bitrate_blocking"`, `"stop_reason"`, `"resources_and_power"`, and `"spectrum"` all appear and parse cleanly (with zero `"blocked_due_to_path"` keys).
