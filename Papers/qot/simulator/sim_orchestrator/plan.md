# About

This document details the simulation plan.

## Idea

We are going to collect:

1. Modern ZR and ZR+ coherent pluggable transceivers provide discrete, vendor-fixed operational modes trading spectral efficiency against optical reach (required GSNR) and per-mode electrical power.
2. Specifically, our `FS_Ciena_QDD-ZRP-400G` transceiver is modeled in `eqpt_config.json` with three backbone-capable modes: `100G-O-31.5` (`31.6 GBd`, QPSK, `3 FSUs`), `200G-E-60` (`60.5 GBd`, QPSK, `6 FSUs`), and `400G-E-65` (`64.6 GBd`, 16QAM, `6 FSUs`).
   - *Exclusion of `200G-O-31.5` (`3 FSUs`, `19.7 W`):* Long-haul QPSK `200G` cannot fit in `37.5 GHz` or `50 GHz` and requires `60.5 GBd` (`75 GHz` / `6 FSUs`, `200G-E-60`). Although the datasheet lists a `3`-FSU `200G-O-31.5` (16QAM, OpenROADM FEC) mode, its `19.1 dB/12.5 GHz` ROSNR equals **`15.07 dB` in-band SNR**—`+1.60 dB` stricter (shorter reach) than even `400G-E-65` (`20.6 dB/12.5 GHz` = `13.47 dB` in-band SNR, which already fails QoT on ~70% of COST 266 pairs). Thus `200G-O-31.5` is unsuitable for European backbone reach and is excluded from the primary mode set.
3. Symbol rate (channel bandwidth) and modulation order are independent physical knobs ($R_b \approx 2 \cdot \log_2(M) \cdot R_s$ net of FEC/pilot overhead). Increasing constellation order (from QPSK in `200G-E-60` to 16QAM in `400G-E-65` within the same `6`-FSU / `75 GHz` channel) doubles bit-rate per FSU, but shrinks minimum Euclidean constellation spacing and therefore requires higher received GSNR—shortening optical reach.
4. This creates a core fixed-mode IP-over-DWDM trade-off across provisioning schemes evaluated in this research:
    - **Base:** exact-rate single-carrier provisioning (`100G -> 3 FSUs`, `200G -> 6 FSUs`, `400G -> 6 FSUs`), blocking immediately when QoT (reach) or contiguous spectrum fails.
    - **Fallback:** adaptive lower-rate multi-path splitting (`400G -> 2×200G -> 4×100G`) when a higher-rate mode fails QoT or spectrum, trading extra FSUs and transceivers to reduce QoT blocking.
5. Across schemes, we evaluate request and bandwidth blocking probabilities (`BP`, `BBP`, per-bitrate blocking, QoT vs. spectrum blocking), transceiver count and electrical power/energy per useful bit ($e_{\text{bit}}$), occupied FSUs and spectrum utilization ($u_{\text{Gbps}}$), controller decision latency (`avg_algo_time_ms`), and memory consumption for caching.

***Maybe other ideas will pop-up during the research***

## Topology Design

The topology will contain ROADMs only. Why? In this simulation we are focusing on spectrum efficiency and execution time of the decision phases. The path blocking is expected only in terms of spectrum unavailability not physical lackings. So we are going to assume that we have enough number of transponders/transceivers available. But QoT requires a specific model for GSNR calculation. This is why in the simulation parameters we will hard code a fixed model of terminal device.

1. How many nodes we are going to have?

    We are keeping the number of nodes we have right now in [sql-data](../sql/02_data.sql). But we are going to remove the transceivers (where the type says `transceiver`). So, there will be no `pos-X`.
2. What about endpoints?

    Since we are removing the transceivers, we have to remove the endpoints related to them. Only the endpoints with `device_id` belonging to `optical-roadm` will remain.

3. Links?

    Goes same. Remove the links that has transceiver device ids.

## Initialization

When the application is launched (built with docker hub and @main.py#46 executes):

### Graph, graph-cache and link_hash_map

1. creates the networkX graph
2. caches the graph
3. a hash-map preferably using python's `dict` which stores items in this format: {(src, dst), bitmap}. Where (src,dst) is a tuple of string and the bitmap is a python integer that expands from 0~383 (because each link has 384 FSUs @12.5GHz width). The hash-map will be called `link_hash_map`. This hash-map will be accessible from any phase during the simulation. This means the `link_hash_map` is global.
4. Once the hash-map is generated a log must be put to show how much time it took to generate the map and how much space it took (in terms of bytes).

### QoT cache

The problem was discovered after [simulation-planner](./plan.md#algorithm-simulation) phase. QoT phase was consuming `>206ms` which is significant. Then I ran the test for the second time and noticed the consumption reduced to `<100ms`. The reason is, after the first request we are caching [equipment-details](../eqpt_config.json). This reduces number of file read/write, then the device types are also cached for frequent access (but its negligible).

But most of the time was consumed by rebuilding/redesigning the GNPy network and re-running full-band comb propagation on every call, plus deep-copying equipment config per request and per mode. To solve this without excessive memory overhead, we cache equipment config (`_EQUIPMENT_CACHE`), device types (`DEVICE_TYPE_CACHE`), and the propagated full-band comb metrics (`_QOT_COMB_CACHE`, keyed by `(trx_type, route_distances, mode_format, starting_index % cand_m_slots)`) so repeated QoT evaluations resolve in $\mathcal{O}(1)$ time (`~0.2–2 ms`) while preserving per-frequency GSNR under a full-load homogeneous comb approximation. We intentionally removed `_DESIGNED_NETWORK_CACHE` because storing full designed GNPy graphs (~1–1.5 MB/route) scaled to several GB of RAM and slowed down cache-size telemetry; instead, GNPy builds and designs the network on demand only on a `_QOT_COMB_CACHE` miss (at most 5 times per route for 3/6-slot modes) and releases it immediately after propagation.

## Algorithms

The algorithm will be explained for 3 different cases. The first case is:

### Fallback Case (Adaptive Multi-Path Fallback)

In this case we support adaptive lower-bitrate multi-path fallback while eliminating the Cartesian `itertools.product` OOM blowup and pre-built tier lists. *(Note on differential delay / skew: because `runtime_paths` exhausts all parallel fibers and disjoint slot blocks on the same shortest node path (`Candidate[1]`, where parallel bundle fibers share identical lengths $\implies 0\text{ ms}$ skew) before spilling onto alternate node combinations (`Candidate[2..N]`), differential propagation delay occurs only in the last-resort cross-route spill-over case, where flow-level IP ECMP/LAG—or OTN virtual concatenation (VCAT) deskew buffers—accommodate the bounded skew across `shortest_hops + 1` paths.)* The simulation starts with:

```bash
nohup python sim_orchestrator/simulator.py --output=my_run.txt > /dev/null 2>&1 &
```

1. The simulator randomly generates `(src, dst, bitrate)` based on the configuration in @parameters.py.
2. It runs for the specified transient phase and then starts counting steady-state metrics.

#### Algorithm [single request]

The request picks `(src, dst, bitrate)`, e.g. `(london, milan, 400)`:

1. The request enters `routes.py -> api_provision()` and calls `helpers.path_computation_and_qot()`.
2. **Why we replaced Cartesian parallel expansion + tier lists:**
   - Intersected slot counts like `slots: 384` do **not** guarantee that those slots are contiguous.
   - Enumerating all parallel fiber combinations via `itertools.product(*hops_link_options)` (and storing them in `all_parallel_paths` / `build_tiered_candidate_paths()`) generates $\prod_{c=1}^{C} R_c = R^C$ combinations per candidate node path (e.g., $3^{10} = 59{,}049$ dicts at $R = 3, C = 10$), causing exponential $\mathcal{O}(C \cdot R^C)$ time and memory blowup (OOM crashes).
   - Instead, we sort the hop-bounded node paths (`shortest_hops + 1`) by distance `(total_length, hops_count, node_path)` into `node_candidates`, drop pre-built tiers completely, and evaluate each candidate linearly using **bitwise matrix reduction + least-loaded row ordering `(length, -free_slots)` + lazy linear column verification**.
3. **Linear multi-path fallback workflow (`runtime_paths` list):**
   - Retrieve the fixed transceiver model from `sim_orchestrator/parameters.py` (all topology nodes are ROADMs).
   - Evaluate candidate operational modes with `mode.bit_rate <= requested_bit_rate` in priority order (highest bit-rate first, then lowest baud rate / OSNR). For a `400G` demand on `FS_Ciena_QDD-ZRP-400G`: `400G-E-65` ($n_c = 1$ path, $k = 6$ FSUs) $\to$ `200G-E-60` ($n_c = 2$ paths, $k = 6$ FSUs each) $\to$ `100G-O-31.5` ($n_c = 4$ paths, $k = 3$ FSUs each). All sub-paths of an accepted demand use the **same** uniform operational mode.
   - For a candidate mode requiring $n_c = \max(1, \lceil B_{\text{req}} / B_{\text{mode}} \rceil)$ sub-paths (each needing $k$ contiguous FSUs), initialize a **runtime list** `runtime_paths = []` and a temporary per-mode `staged_bitmaps = {}`:
     - Walk distance-sorted `node_candidates` lazily via `probe_qot_on_node_candidates_for_mode()` (one candidate at a time at `starting_index = 0`):
       - If a candidate fails probe-QoT, **stop probing remaining longer candidates immediately** for this mode (since `node_candidates` are sorted by non-decreasing distance).
       - If a candidate passes probe-QoT, repeatedly run `expand_node_to_parallel_for_spectrum_check(..., staged_bitmaps=staged_bitmaps, min_starting_index=min_start)` on that same candidate while `len(runtime_paths) < n_c`:
         - Inside each hop column $c$, parallel fibers (rows) are sorted by `(length, -free_slots)` (where `free_slots = bitmap.bit_count()` reflects `staged_bitmaps`), **specifically picking the fiber with the most available slots first** — eliminating the need to pre-build tiered parallel candidate lists.
         - When a contiguous $k$-slot match `(selected_hops, starting_index = s)` is found, verify per-frequency QoT at `s` under the full-band homogeneous comb (`_QOT_COMB_CACHE` $\mathcal{O}(1)$ lookup).
         - If feasible, mask `[s, s + k - 1]` on `selected_hops` in `staged_bitmaps`, reset `min_start = 0` (so parallel fibers on the same candidate at slot `0` are used first), and append the resolved sub-path (already carrying its verified `starting_index` spectrum capability and `path_qot`) to `runtime_paths`.
         - If actual QoT at `s` fails, set `min_start = s + 1` and retry on the same candidate.
       - If `Candidate[1]` supplies all $n_c$ sub-paths (via parallel fibers and/or disjoint slot blocks), `len(runtime_paths) == n_c` finishes immediately and `Candidate[2..N]` are never probed.
       - If `Candidate[1]` supplies only part of the demand (e.g., `1` of `2` or `2` of `4` sub-paths), its resolved sub-paths remain in `runtime_paths` (and masked in `staged_bitmaps`, preventing collisions on shared links) while the loop advances linearly to `Candidate[2]`, `Candidate[3]`, ... to collect the remaining `n_c - len(runtime_paths)` sub-paths — naturally handling `{4}`, `(3,1)`, `(2,2)`, and `(2,1,1)` splits.
     - Once `len(runtime_paths) == n_c`, every sub-path's fiber hops, contiguous slot block, and QoT feasibility are already known — stop trying lower modes and pass `runtime_paths` directly to `spectrum_assignment()`.
     - If a mode finishes with `len(runtime_paths) < n_c`, discard `runtime_paths` and `staged_bitmaps`, increment `skipped_for_spectrum` (if $\ge 1$ candidate passed probe-QoT for this mode) or `skipped_for_qot` (if `0` candidates passed probe-QoT), and try the next lower-bitrate fallback mode.
     - If all modes fail, refuse the connection immediately with `blocking_reason = "spectrum"` (if `skipped_for_spectrum > 0`) or `blocking_reason = "qot"` (QoT / reach blocking, if `skipped_for_spectrum == 0`).

   #### Mathematical Formulation & Time Complexity (Staged Multi-Carrier)

   **Notation:**
   - $C$: number of **columns** = number of hops along the candidate node path.
   - $R_c$: number of **rows** (parallel fibers) in column/hop $c \in \{1, \dots, C\}$; let $R = \max_{1 \le c \le C} R_c$.
   - $S = 384$: total FSUs per fiber bitmap in C-band (indexed $0, 1, \dots, S-1$ from left to right).
   - $k$: required contiguous FSUs (`m_slots`) for the candidate operational mode (`3` for `100G-O-31.5`, `6` for `200G-E-60` / `400G-E-65`).
   - $q \in \{1, \dots, n_c\}$: index of the current sub-channel being placed for a candidate mode requiring $n_c = \max(1, \lceil B_{\text{req}} / B_{\text{mode}} \rceil)$ sub-channels.
   - $B_{r,c}^{(q)} \in \{0,1\}^S$: effective spectrum availability bitmap of fiber (row) $r$ on hop (column) $c$ for sub-channel $q$ (`1` = free, `0` = occupied), reflecting any slots already masked in `staged_bitmaps` by earlier sub-channels $1, \dots, q-1$ of the same candidate mode. Rows in each column $c$ are ordered by `(length, -free_slots)` where `free_slots` is the popcount of $B_{r,c}^{(q)}$.
   - $s_{\min} \ge 0$: minimum starting slot index to search on the current candidate path (`0` initially; set to `s + 1` if actual QoT at `s` fails, and reset to `0` after staging a feasible sub-channel).

   **Equations (per sub-channel $q$ on a QoT-feasible candidate node path):**
   1. **Column-wise bitwise `OR`** (per-hop aggregated availability):
      $$H_c^{(q)} = \bigvee_{r=1}^{R_c} B_{r,c}^{(q)}, \qquad c = 1, \dots, C \tag{1}$$
      Exact cost: $\sum_{c=1}^{C} (R_c - 1) = C(R - 1)$ bitwise `OR` ops (uniform $R$).
   2. **Across-column bitwise `AND`** (end-to-end necessary-condition bitmap):
      $$P^{(q)} = \bigwedge_{c=1}^{C} H_c^{(q)} \tag{2}$$
      Exact cost: $C - 1$ bitwise `AND` ops. Total reduction cost across (1) and (2):
      $$N_{\text{reduce}} = C(R - 1) + (C - 1) = R \cdot C - 1 = \mathcal{O}(R \cdot C) \tag{3}$$
   3. **Sliding-window candidate tuple list $T^{(q)}$** (overlapping step-$1$ windows of width $k$, starting at or after $s_{\min}$):
      $$T^{(q)} = \left[\, (s, s+1, \dots, s+k-1) \;\middle|\; s_{\min} \le s \le S - k,\; \forall\, j \in \{s, \dots, s+k-1\},\; P^{(q)}[j] = 1 \,\right] \tag{4}$$
   4. **Lazy linear column verification** for each tuple $t = (s, \dots, s+k-1) \in T^{(q)}$:
      For each column $c = 1, \dots, C$, linearly search the `(length, -free_slots)`-ordered rows $r = 1, \dots, R_c$ for the first fiber satisfying:
      $$B_{r,c}^{(q)}[s : s + k] = \underbrace{\texttt{11}\dots\texttt{1}}_{k} \tag{5}$$
      - If every column $c \in \{1, \dots, C\}$ finds a matching fiber $r_c^*$, return path $(r_1^*, \dots, r_C^*)$ with `starting_index` $= s$ and **exit immediately**.
      - If any column $c$ has no matching fiber (a cross-fiber phantom block), abort tuple $t$ immediately and advance to the next tuple in $T^{(q)}$.

   **Complexity Comparison:**
   - **Previous Cartesian expansion (`itertools.product` + tiers):** $\mathcal{O}(C \cdot R^C)$ time and memory (exponential in hop count $C$).
   - **Bitwise matrix reduction + least-loaded row ordering + `runtime_paths`:** $\mathcal{O}(1)$ parallel path storage, **$\mathcal{O}(n_c \cdot R \cdot C)$** typical time, and **$\mathcal{O}(n_c \cdot S \cdot R \cdot C)$** worst-case time (strictly polynomial).

   #### Step-by-Step Worked Example (Proving Equations 1–5)

   Consider path `A -> B -> C` for a `100G` sub-channel with toy bitmap width $S = 8$ (indices $0 \dots 7$), $C = 2$ hops, $R_1 = R_2 = 2$ parallel fibers per hop, and $k = 3$ required contiguous FSUs:

   - **Matrix $B^{(1)}$:**
     - Row 1: $B_{1,1}^{(1)}$ (`A-1 -> B-1`) = `01110011`, $B_{1,2}^{(1)}$ (`B-3 -> C-3`) = `01100011`
     - Row 2: $B_{2,1}^{(1)}$ (`A-2 -> B-2`) = `00011110`, $B_{2,2}^{(1)}$ (`B-4 -> C-4`) = `00011110`
   - **Eq. (1) Column-wise `OR`:** $H_1^{(1)} = \texttt{01111111}$, $H_2^{(1)} = \texttt{01111111}$ ($2$ `OR` ops).
   - **Eq. (2) Across-column `AND`:** $P^{(1)} = H_1^{(1)} \wedge H_2^{(1)} = \texttt{01111111}$ ($1$ `AND` op; total $3 = R \cdot C - 1$).
   - **Eq. (4) Sliding-window tuples ($k = 3$):** $T^{(1)} = [(1,2,3), (2,3,4), (3,4,5), (4,5,6), (5,6,7)]$.
   - **Eq. (5) Lazy linear verification:**
     - `(1,2,3)` matches Col 1 (`A-1 -> B-1`) but fails Col 2 (cross-fiber phantom block) → abort.
     - `(2,3,4)` fails Col 1 immediately (Col 2 skipped) → abort.
     - `(3,4,5)` matches Col 1 (`A-2 -> B-2`) and Col 2 (`B-4 -> C-4`) → **exit immediately** with `starting_index = 3`.
   - For a second sub-channel $q = 2$, mask slots `(3, 4, 5)` on `A-2 -> B-2` and `B-4 -> C-4` in `staged_bitmaps`, re-order rows in each hop by `(length, -free_slots)`, and repeat Equations (1)–(5).

4. ***QoT[not considered in this simulation]***: this is an important point that touches every scenario. We are exposing the workflow here but this is one of the core features. If we see the QoT logs:

    ```bash
    Mode [200G-E-60] Path[1/2]: starting_index=0, starting_freq=191.3000 THz, central_freq=191.3375 THz, GSNR=21.57 dB, Required=16.00 dB, feasible=True
    Mode [200G-E-60] Path[2/2]: starting_index=0, starting_freq=191.3000 THz, central_freq=191.3375 THz, GSNR=21.57 dB, Required=16.00 dB, feasible=True
    ```

    It is clear that the algorithm successfully computes the starting frequency and the central frequency. But `create_arbitary_spectral_info()` in GNPy assumes uniform channel loading end-to-end across all intermediate ROADM degrees. Per-link non-uniform channel evaluation will be a separate study.

    ***What are we adopting for this simulation? [considered in this simulation]***

    - We provide GNPy our starting index only. Using that starting index GNPy creates the full-band comb as per the current request's bandwidth, computes the central frequency, and performs an end-to-end GSNR calculation.
    - Since we are not considering per-link effects and reverse effects, multi-transceiver connections on the same route produce the same GSNR per modulo-offset slot and resolve in $\mathcal{O}(1)$ from `_QOT_COMB_CACHE`.
    - If no operational mode is feasible for the transmission, we refuse the connection and record `blocking_reason = "qot"` (QoT / optical-reach blocking) or `"spectrum"` if at least one mode had a QoT-feasible candidate path but insufficient contiguous spectrum.
5. At this point we have the exact information to propagate our channel(s): `runtime_paths` already contains each selected sub-path's fiber hops, contiguous slot block, and verified QoT metrics. We allocate the slots from the path links, store the lightpath with its single/multiple child paths in the database, and update `link_hash_map`.

##### Power Consumption

From our `Routing Modulation & Spectrum Assignment (RMSA)` algorithm and integration of GNPy, we study physical resource utilization (pluggable transceivers and spectrum) and electrical power/energy consumption across the **base** (`main`, single-carrier) and **fallback** (`fallback`, multi-carrier split) cases.

> **System Boundary & Client-Layer Model (IP-over-DWDM):** All nodes are modeled uniformly as **IP-over-DWDM (IPoDWDM) core routers** hosting `FS_Ciena_QDD-ZRP-400G` pluggables directly in single `400GE` router ports ($\delta_{\text{client}} = 0\text{ W}$, bidirectional symmetric demands). Dynamic optical transceiver power covers both the optical line side and the module's host-side `400GE` electrical interface; always-on static optical line-system (OLS) infrastructure (ROADMs and inline/booster/preamp EDFAs) is load-independent and excluded from dynamic power comparisons.

> **GNPy note:** For wall-plug electrical power consumption, GNPy doesn't provide anything built-in (it models optical signal power only). GNPy also validates `eqpt_config.json` strictly via `libyang` (`gnpy-eqpt-config` YANG schema), rejecting unknown fields inside `Transceiver.mode` with `LY_EVALID`. Therefore, `eqpt_config.json` remains strictly YANG-valid and per-mode power is stored in `TRANSCEIVER_MODE_POWER_W` inside `app/enums.py`.

The datasheet @qdd_zrp_400g_ciena_data_sheet.md provides per-module maximum power dissipation at $75^\circ\text{C}$ (worst-case thermal operating condition, single non-breakout client mode, $\delta_{\text{client}} = 0\text{ W}$):

- `400G-E-65` -> `75 GHz`, `6 FSUs` consumes `22.7 W` per module at $75^\circ\text{C}$ (`45.4 W` per carrier pair)
- `200G-E-60` -> `75 GHz`, `6 FSUs` consumes `21.5 W` per module at $75^\circ\text{C}$ (`43.0 W` per carrier pair)
- `100G-O-31.5` -> `37.5 GHz`, `3 FSUs` consumes `18.6 W` per module at $75^\circ\text{C}$ (`37.2 W` per carrier pair)
- For an E2E bidirectional lightpath we always need `2x` transceivers (`src` and `dst`) per optical carrier, so per-carrier consumption doubles.

1. ***Per-Lightpath Pluggables ($N_{\text{plugs}, i}$) and Power ($P_{\text{LP}, i}$) — Base & Fallback Cases***:

   For an accepted lightpath $i$ composed of $n_{c,i}$ parallel optical sub-channels:
   $$N_{\text{plugs}, i} = 2 \cdot n_{c,i}, \qquad P_{\text{LP}, i} = \sum_{j=1}^{n_{c,i}} 2 \cdot P_{D, m_{i,j}}$$
   When all $n_{c,i}$ sub-channels of lightpath $i$ use the same operational mode $m_i$ (which holds in both the base case and uniform-rate fallback splitting):
   $$P_{\text{LP}, i} = 2 \cdot n_{c,i} \cdot P_{D, m_i} = N_{\text{plugs}, i} \cdot P_{D, m_i}$$

   **Parameters:**
   - $i$: index of an accepted lightpath request.
   - $n_{c,i}$: number of aggregated parallel optical sub-channels (`channel_aggregated`) serving lightpath $i$ ($n_{c,i} = 1$ in the **base** case; $n_{c,i} \ge 1$ in the **fallback** case, e.g., $n_{c,i} = 2$ for $2 \times 200\text{G}$ or $n_{c,i} = 4$ for $4 \times 100\text{G}$).
   - $j \in \{1, \dots, n_{c,i}\}$: index of an individual optical sub-channel belonging to lightpath $i$.
   - $N_{\text{plugs}, i}$: total number of pluggable transceiver modules required by lightpath $i$ (`2` modules per sub-channel: one at `src`, one at `dst`).
   - $m_{i,j}$ (or $m_i$): operational mode selected for sub-channel $j$ (or shared across lightpath $i$).
   - $P_{D, m_{i,j}}$ (or $P_{D, m_i}$): single-module maximum electrical power dissipation (in $\text{W}$) of mode $m_{i,j}$ from the datasheet.
   - $P_{\text{LP}, i}$: total E2E electrical power (in $\text{W}$) drawn by all pluggable transceivers of lightpath $i$.

2. ***Network-Wide Power, Energy, Pluggable Inventory, and Energy per Bit ($e_{\text{bit}}$)***:

   At any virtual time $t$, let $A(t)$ denote the set of currently active lightpaths:
   $$N_{\text{plugs}}(t) = \sum_{i \in A(t)} N_{\text{plugs}, i}, \qquad P_{\text{trx}}(t) = \sum_{i \in A(t)} P_{\text{LP}, i}, \qquad B_{\text{trx}}(t) = \sum_{i \in A(t)} b_i$$
   Partitioning the evaluation window $[t_0, t_1]$ (length $W = t_1 - t_0 = \sum_{r=1}^{M} \Delta t_r$) at every provision/teardown event strictly clipped to $[t_0, t_1]$:
   $$E_{\text{trx}} = \int_{t_0}^{t_1} P_{\text{trx}}(t)\,dt = \sum_{r=1}^{M} P_{\text{trx}, r} \cdot \Delta t_r, \qquad D_{\text{tx}} = \int_{t_0}^{t_1} B_{\text{trx}}(t)\,dt = \sum_{r=1}^{M} B_{\text{trx}, r} \cdot \Delta t_r$$
   $$\bar{P}_{\text{trx}} = \frac{E_{\text{trx}}}{W}, \qquad \bar{B}_{\text{trx}} = \frac{D_{\text{tx}}}{W}, \qquad \bar{N}_{\text{plugs}} = \frac{1}{W}\sum_{r=1}^{M} N_{\text{plugs}, r} \cdot \Delta t_r$$
   $$e_{\text{bit}} = \frac{E_{\text{trx}}}{D_{\text{tx}}} = \frac{\bar{P}_{\text{trx}}}{\bar{B}_{\text{trx}}} \quad (D_{\text{tx}} > 0), \qquad P_{\text{trx, peak}} = \max_{1 \le r \le M} P_{\text{trx}, r}, \qquad N_{\text{plugs, peak}} = \max_{1 \le r \le M} N_{\text{plugs}, r}$$

   **Parameters:**
   - $A(t)$: set of active lightpaths at virtual time $t$.
   - $b_i$: delivered bit-rate (in $\text{Gbps}$) of active lightpath $i$ ($b_i = \sum_{j=1}^{n_{c,i}} b_{i,j}$).
   - $N_{\text{plugs}}(t)$, $P_{\text{trx}}(t)$, $B_{\text{trx}}(t)$: instantaneous active pluggable count, total active transceiver power ($\text{W}$), and total active network throughput ($\text{Gbps}$).
   - $[t_0, t_1]$, $W = t_1 - t_0$: measurement window start, end, and virtual-time duration ($\text{s}$).
   - $M$, $\Delta t_r$: number and duration ($\text{s}$) of constant-state inter-event sub-intervals in $[t_0, t_1]$.
   - $E_{\text{trx}}$, $D_{\text{tx}}$: total electrical energy ($\text{J}$) and total data volume transmitted ($\text{Gbit}$) over $[t_0, t_1]$.
   - $\bar{P}_{\text{trx}}$, $\bar{B}_{\text{trx}}$, $\bar{N}_{\text{plugs}}$: time-averaged active power ($\text{W}$), throughput ($\text{Gbps}$), and pluggable count.
   - $e_{\text{bit}}$: energy per bit ($\text{W/Gbps}$, equivalent to $\text{nJ/bit}$; lower is better).
   - $P_{\text{trx, peak}}$, $N_{\text{plugs, peak}}$: peak simultaneous transceiver power ($\text{W}$) and active pluggables during $[t_0, t_1]$.

3. ***Spectrum Resource Metrics Alongside Power — Base & Fallback Cases***:

   For an active lightpath $i$ with $n_{c,i}$ optical sub-channels (counting occupied FSUs summed across all traversed fiber links):
   $$u_i = \sum_{j=1}^{n_{c,i}} s_{i,j} \cdot h_{i,j}, \qquad U(t) = \sum_{i \in A(t)} u_i, \qquad \bar{U} = \frac{1}{W}\sum_{r=1}^{M} U_r \cdot \Delta t_r$$
   $$\bar{\rho}_{\text{FSU}} = \frac{\bar{U}}{F_{\text{total}}} \times 100\%, \qquad F_{\text{total}} = L_{\text{fibers}} \cdot S, \qquad u_{\text{Gbps}} = \frac{\bar{U}}{\bar{B}_{\text{trx}}} = \frac{\sum_{r=1}^{M} U_r \cdot \Delta t_r}{D_{\text{tx}}} \quad (D_{\text{tx}} > 0)$$

   **Parameters:**
   - $s_{i,j}$, $h_{i,j}$: contiguous FSUs per hop (`3` or `6`) and fiber hops traversed by sub-channel $j$ of lightpath $i$.
   - $u_i$, $U(t)$, $U_r$, $\bar{U}$: occupied FSUs consumed by lightpath $i$ across all traversed links, instantaneous occupied FSUs across the network, sub-interval value, and time-averaged occupied FSUs over $[t_0, t_1]$.
   - $L_{\text{fibers}}$: total `optical-line` fibers (read dynamically from `/api/graph/update`; `123` for `3x` links, `82` for `2x` links).
   - $S = 384$, $F_{\text{total}} = L_{\text{fibers}} \cdot S$: FSUs per fiber and total network FSU capacity (`47,232` for `3x`, `31,488` for `2x`).
   - $\bar{\rho}_{\text{FSU}}$: time-averaged network-wide FSU occupancy percentage.
   - $u_{\text{Gbps}}$: occupied FSUs per delivered Gbps ($\text{FSUs/Gbps}$; lower is better).

   **Example Simulation Output (`100G`, `load = 2250` Erlangs):**

   ```text
   [64000] successful_requests=63621, blocked_requests_qot=0, blocked_requests_spectrum=379, blocking_probability=0.005922, ci=0.1004, avg_plugs=4473.56, peak_plugs=4728, avg_power_w=83208.22, peak_power_w=87940.80, e_bit_w_per_gbps=0.372000, fsu_occupancy_pct=78.2523, fsus_per_gbps=0.110159
   ```

   ```json
   {
       "bitrate": "100G",
       "traffic_profile": "uniform",
       "random_seed": 42,
       "load": 2250,
       "transient_requests": 4424,
       "steady_requests": 64112,
       "successful_requests": 63730,
       "blocked_requests": 382,
       "blocked_due_to_qot": 0,
       "blocked_due_to_spectrum": 382,
       "blocking_probability": 0.005958,
       "bandwidth_blocking_probability": 0.005958,
       "per_bitrate_blocking": {
           "100G": {"requests": 64112, "blocked": 382, "blocking_probability": 0.005958},
           "200G": {"requests": 0, "blocked": 0, "blocking_probability": 0.0},
           "400G": {"requests": 0, "blocked": 0, "blocking_probability": 0.0}
       },
       "relative_ci": 0.099983,
       "stop_reason": "ci_threshold",
       "execution_time_sec": null,
       "avg_execution_time_ms": null,
       "avg_algo_time_ms": null,
       "steady_window_s": 1710.40,
       "resources_and_power": {
           "avg_pluggables": 4473.70,
           "peak_pluggables": 4728,
           "total_energy_j": 142323786.53,
           "total_data_gbit": 382590824.00,
           "avg_power_w": 83210.82,
           "peak_power_w": 87940.80,
           "avg_throughput_gbps": 223685.00,
           "energy_per_bit_w_per_gbps": 0.372000
       },
       "spectrum": {
           "avg_occupied_fsus": 24640.86,
           "avg_fsu_occupancy_pct": 78.2548,
           "occupied_fsus_per_gbps": 0.110159
       }
   }
   ```

4. ***Blocking Metrics for Heterogeneous Bitrates (Request BP, Bandwidth Blocking Probability `BBP`, & Per-Bitrate Fairness)***:

   Alongside request blocking probability ($\text{BP} = N_{\text{blocked}} / N_{\text{steady}}$), we track **Bandwidth Blocking Probability (`BBP`)** and per-bitrate blocking for each rate class $r \in \{100, 200, 400\}\text{ Gbps}$:
   $$\text{BBP} = \frac{\sum_{i \in \text{blocked}} B_{\text{req}, i}}{\sum_{i \in \text{steady}} B_{\text{req}, i}}, \qquad \text{BP}_{r} = \frac{N_{\text{blocked}, r}}{N_{\text{steady}, r}}$$

#### Algorithm [simulation]

The following command triggers the simulation:

```bash
nohup python sim_orchestrator/simulator.py --output=my_run.txt > /dev/null 2>&1 &
```

1. requests are generated configured in [simulation-parameters](parameters.py)
   - **Traffic Profile (`traffic_profile = "uniform"` | `"gravity"`):** Under `"uniform"`, every city pair has equal probability ($P(\{u, v\}) = 1/378$). Under `"gravity"`, each of the 28 COST 266 cities receives its own metropolitan area population weight $w_i$ (in millions, from Eurostat Functional Urban Areas supplemented by UK ONS, Swiss FSO, and Serbian SORS national statistics), avoiding arbitrary flat hub weights, and unordered node pairs are sampled using **pure population gravity ($r = 0$, no distance decay)** so realistic hot-vs.-cold skew is introduced without artificially shortening average path lengths:
     $$P(\{u, v\}) = \frac{w_u \cdot w_v}{\sum_{a < b} w_a \cdot w_b} \qquad (u \ne v)$$
     **References:** S. De Maesschalck et al., *"Pan-European Optical Transport Networks: An Availability-based Comparison,"* *Photonic Network Communications*, vol. 5, no. 3, pp. 203–225, 2003 (doi: `10.1023/A:1023088418684`); A. Dwivedi and R. E. Wagner, *"Traffic model for USA long-distance optical network,"* in *Proc. OFC*, 2000, pp. 156–158; Eurostat FUA (plus UK ONS, Swiss FSO, and Serbian SORS).
2. first we run a transient period mentioned in line #58
   - once the transient phase is complete put a result like: total_requests=5000, successful_requests= 4900, blocked_requests_qot=50, blocked_requests_spectrum=50
3. after the transient period ends we start counting the blockings: qot (reach), spectrum
4. the erlang is defined, arrival rate is computed, ci and z is given and holding time is specified (but its markovian).
5. **Common Random Numbers (`random_seed = 42` in `parameters.py`):** each Erlang run instantiates a dedicated local `rng = random.Random(random_seed)` and draws `duration = rng.expovariate(holding_rate)` unconditionally **before** calling `provision_lightpath()`, keeping the arrival stream strictly synchronized across `Base`, `Fallback`, and `GMRSA` under both `"uniform"` and `"gravity"` traffic profiles.
6. **Pure controller decision latency (`avg_algo_time_ms`):** `/api/provision` times pure decision logic (`algo_time_ms`, excluding HTTP serialization and PostgreSQL commit I/O) and the simulator reports `avg_algo_time_ms` alongside wall-clock `avg_execution_time_ms`.
7. each erlang will run until we meet the CI threshold (or `max_requests`), an intermediate result will be displayed after each 1000 requests.

```text
[1000] successful_requests=715, blocked_requests_qot=200, blocked_requests_spectrum=85, blocking_probability=0.285000, ci=0.0982, avg_plugs=..., peak_plugs=..., avg_power_w=..., peak_power_w=..., e_bit_w_per_gbps=..., fsu_occupancy_pct=..., fsus_per_gbps=...
```

#### Results Review

The simulation was run with the following parameters:

```python
bit_rates = [100, 200, 400]
bit_rate_percentage = {
    "100": 20,
    "200": 20,
    "400": 60
}
# the simulator script will set this load across and then start simulation
transient_phase_duration = 120  # seconds
initial_holding_time = 60  # seconds
ci_threshold = 0.2  # 20% relative CI threshold
z = 1.96       # 95% confidence level
# because we have 2x parallel links
erlangs = [1500, 1300, 1100, 900, 700, 500]
```

But I didn't like the results. The results are the following:

```json
{
    "1500":"0.3",
    "1300":"0.2",
    "1100":"0.2",
    "500":"0.05",
}
```

Debugging the cause I have two things in mind,

1. Since I am choosing shortest path hops plus 1 additional, am I choosing paths that has more links but short distance?

    > A path can have 100km distance but 3 hops where we have acquire slots in 3 fibers. But another path with 2 hops may have 120km distance but has 1 less link. This can save spectrum in that fiber which can help other requests.

    This is was noticed in my previous ICTON paper. Shortest path was performing better than shortest path plus 1, where they should perform same or shortest path+1 should perform better. When I debugged the issue, I found that networkX was performing depth first search and the paths with more hops were appearing on top of the list. Where I had to sort the paths based on hops and it improved the blocking probability. I know here in this approach we are sorting based on two things, bottleneck slots and distance. But! distance can also introduce more hops. So, we have to verify if this reason exists in here.

    > Yes! the cause is true. We are choosing paths with more hops but over short distance. If we change logic we might improve spectrum but more paths will be blocked because of infeasibility.

2. From the debug I found that most of the 400G requests are failing and falling back to 200G. This is causing 2x more spectrum consumption. With this following test and results:

    ```bash
    python tests/test.py --src=london --dst=milan --bitrate=400
    
    Selected Path[17]: london -> paris -> geneva -> milan, distance: 1324.0km, hops: 3, slots:384

    Mode [400G-E-ZR+] Path[1/1]: starting_index=0, starting_freq=191.3000 THz, central_freq=191.3375 THz, GSNR=20.51 dB, Required=24.40 dB, feasible=False
    ```

    > The request is failing for a shortage of 3.89dB!

    Let's check if we have defined something wrong in the [equipment-details](../eqpt_config.json).

    - the required `OSNR` in equipment details for our transceiver is mentioned `22.4dB` and we get `+2dB` from the `SI` index. This is the safety margin.
    - also the parameters we are using to design the network in GNPy has the current status in [gnpy-parameters](../app/enums.py):

        ```python
        span_target_length = 60
        fiber_loss_coef = 0.2
        default_edfa_variety = "std_low_gain"
        ```

    What if we have defined some parameters in such a way that is causing bad GSNR and asking for more than required? The study revealed some bugs in the code and wrong operational mode specification in equipment details. The bug was:

    - we are fixing span length to 60km instead of calculating total spans based on 60km length. This introduces extra distances between two nodes. $465 + 541 + 318 = 1,324$ km becomes $8×60 + 10×60 + 6×60 = 1,440$ km ($+116$ km of extra fiber).
    - second bug was using same launch power for different operational mode. Right now all of them are using 0.0dB which starves the 400G mode while we can keep PCH mode but enable `equalization_offset_db` so that we can use per mode launch power.
    - the third issue with the amplifiers are automatically solved along point 1
