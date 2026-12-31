# About

This document details the simulation plan.

## Idea

We are going to collect:

1. Modern ZR and ZR+ coherent pluggable transceivers provide discrete, vendor-fixed operational modes trading spectral efficiency against optical reach (required GSNR) and per-mode electrical power.
2. Specifically, our `FS_Ciena_QDD-ZRP-400G` transceiver is modeled in `eqpt_config.json` with three backbone-capable modes: `100G-O-31.5` (`31.6 GBd`, QPSK, `3 FSUs`), `200G-E-60` (`60.5 GBd`, QPSK, `6 FSUs`), and `400G-E-65` (`64.6 GBd`, 16QAM, `6 FSUs`).
   - *Exclusion of `200G-O-31.5` (`3 FSUs`, `19.7 W`):* Long-haul QPSK `200G` cannot fit in `37.5 GHz` or `50 GHz` and requires `60.5 GBd` (`75 GHz` / `6 FSUs`, `200G-E-60`). Although the datasheet lists a `3`-FSU `200G-O-31.5` (16QAM, OpenROADM FEC) mode, its `19.1 dB/12.5 GHz` ROSNR equals **`15.07 dB` in-band SNR**—`+1.60 dB` stricter (shorter reach) than even `400G-E-65` (`20.6 dB/12.5 GHz` = `13.47 dB` in-band SNR, which already fails QoT on ~70% of COST 266 pairs). Thus `200G-O-31.5` is unsuitable for European backbone reach and is excluded from the primary mode set.
3. Symbol rate (channel bandwidth) and modulation order are independent physical knobs ($R_b \approx 2 \cdot \log_2(M) \cdot R_s$ net of FEC/pilot overhead). Increasing constellation order (from QPSK in `200G-E-60` to 16QAM in `400G-E-65` within the same `6`-FSU / `75 GHz` channel) doubles bit-rate per FSU, but shrinks minimum Euclidean constellation spacing and therefore requires higher received GSNR—shortening optical reach.
4. This creates a core fixed-mode IP-over-DWDM trade-off across three provisioning schemes evaluated in this research:
    - **Base:** exact-rate single-carrier provisioning (`100G -> 3 FSUs`, `200G -> 6 FSUs`, `400G -> 6 FSUs`), blocking immediately when QoT (reach) or contiguous spectrum fails.
    - **Fallback:** adaptive lower-rate multi-path splitting (`400G -> 2×200G -> 4×100G`) when a higher-rate mode fails QoT or spectrum, trading extra FSUs and transceivers to reduce QoT blocking.
    - **GMRSA (Grooming + Fallback):** opportunistically opening high-capacity `400G` virtual pipes (`6 FSUs`) for single/multi-hop grooming, hybrid partial stitching, and risk-bounded idle hold-off on top of `fallback` to study the blocking-vs.-spectrum-vs.-power trade-off.
5. Across all three schemes, we evaluate request and bandwidth blocking probabilities (QoT vs. spectrum blocking), transceiver count and electrical power/energy per useful bit ($e_{\text{bit}}$), occupied FSUs and spectrum utilization ($u_{\text{Gbps}}$), idle hold-off overhead ($\rho_{\text{idle}}$), and controller decision overhead.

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

The algorithm will be explained for 3 different cases: base, fallback and gmrsa (fallback with grooming). The base case is discussed in the `base` branch(git switch base), fallback and gmrsa is explained here. But fallback is also discussed purely in fallback branch (git swith fallback).

`GMRSA` or `gmrsa` (git branch name) is Grooming, Routing, Modulation and Spectrum Assignment. But in this case I am planning to put `grooming` on top of `fallback`.

### Grooming

Let us start with an analogy. Suppose we received a request from node A->C for 100G. We computed a path and we found this node path with highest FSUs available (based on our bitmap matrix reduction based path computation) that traverses A->B->C. So, we need 3 FSUs based on our current transceiver and we have that available. We are establishing the connection. But the A, B, and C is very busy node and we often get requests among these nodes (there others like them). And the requests among these nodes also varies among 100, 200 and 400. And to propagate them we need to setup individual channels. These multiple channels propagating through same (src, dst) consumes a lot of FSUs and Trx (hence power). For example:

- 100->3 FSUs and 2xTRX
- 200->6 FSUs and 2xTRX
- 400->6 FSUs and 2xTRX

Total we have a consumption of 15 FSUs per hop (30 occupied FSUs across the 2 hops A->B->C) and 6 TRXs. The fallback becomes handy when the QoT fails for a higher bitrate and we can establish multiple lower bitrate channels to meet the demand but paying a cost at physical resource and power.

But using `grooming` we can introduce `big-virtual-pipes` that can bring some trade-offs that we can discuss. Imagine we have:

- a 100G request from A->C exactly at time 00 second and this is the very first request that the controller is processing
- according to `base` and `fallback` we compute the path, check the QoT and then establish the channel(FSUs are available). In `base` we reject if the QoT fails, in `fallback` we check dividing the request into multiple lower bitrates. If the division fails then we reject it saying its a block due to QoT. But lets assume we have a successful 100G request (because mostly they pass QoT).
- but what if we check the QoT for 400 instead of 100? Lets say our path is feasible for a 400G request but the current request is 100G. Under our **IP-over-DWDM (IPoDWDM)** node architecture—where each `FS_Ciena_QDD-ZRP-400G` pluggable sits directly in a core IP router's `400GE` host port ($\delta_{\text{client}} = 0\text{ W}$)—we set up a `400G` (`75 GHz`, `6 FSUs`) optical link where only `100G` carries active client traffic and the remaining `300G` is unused Ethernet link capacity (carrying idle Ethernet frames). Of course, at this moment (`00:00`) we are paying a short-term overhead: `6 FSUs/hop` and `45.4 W` for the `400G` pipe instead of `3 FSUs/hop` and `37.2 W` for a standalone `100G` channel. If no other request arrives before it ends, we spent extra spectrum and power for nothing.
- Around 12 seconds we received another request A->C, 200G, 6FSUs, while 100G is still running. Instead of using two new transceivers we can push this 200G with 100G, running as 400G. Now the trade-off flips into a clear gain: we are still consuming `6 FSUs/hop` and `45.4 W`, instead of `3+6 = 9 FSUs/hop` and `37.2 + 43.0 = 80.2 W` standalone (saving `3 FSUs/hop` and `34.8 W`).
- Because all client demands are **bidirectional symmetric** (standard in core optical transport) and optical links/channels are bidirectional (`2x` transceivers, one at each end), both `A->C` and `C->A` share the same undirected pipe key `(A, C)` (sorted node pair). And since our topology has parallel links, busy node pairs can easily have multiple 400G pipes active at the same time—so `_GMRSA_CACHE[(A, C)]` stores a **list of active pipes**, where each pipe has its own `channel_uuid`, remaining capacity, and a list of groomed demand tuples `(demand_uuid, bitrate, status, start_time, end_time)`:
  - e.g., pipe `ch_1` holds `{(uuid_1, 100, active, 00:00, 00:30), (uuid_2, 200, active, 00:12, 00:57)}` (tracking `demand_uuid` plus exact `start_time` and `end_time` avoids ambiguity if two identical 100G demands share the same pipe).
- At this very moment pipe `ch_1` has `300G` active client traffic and `100G` of free Ethernet link capacity remaining.
- the first request (`uuid_1`) terminates at `00:30` (since it started at `00:00` with 30s holding time) and the second request (`uuid_2`) started at `00:12` with 45s holding time. So, exactly at `00:30` pipe `ch_1`'s tuple list stands as `{(uuid_2, 200, active, 00:12, 00:57)}` and it will terminate at `00:57`. After that, if we haven't received any more demands within these nodes, then this `(A, C)` 400G pipe finally becomes empty. But lets see other steps before discussing the termination.
- the hardware that performs this grooming is the **IPoDWDM core router** hosting the `400GE` coherent pluggable port. When we pack this `200G` flow into the running `400G` `big-virtual-pipe`, the router multiplexes the client packet flows onto the existing `400GE` link, replacing idle frames with real client traffic.
- So, there is no path computation and spectrum assignment. The only update needs to be done in this process is the local record/cache we are intending to keep (`_GMRSA_CACHE`).

Now, we can take several decisions on how grooming will be executed in our current scenario (considering that we have the `fallback` option following this one). Note that here, *single-hop* and *multi-hop* refer to **logical (lightpath) hops** in the virtual topology, not physical fiber hops (a single optical lightpath `A->C` may still traverse multiple physical fibers transparently through intermediate ROADMs):

1. ***Single-Hop Grooming (Logical Single-Hop)***: A->C, 100G arrives, QoT checked for 400G, passed and setup a channel of 400G with 6 FSUs. Then another request A->C, 200G arrives, packed inside `(A, C, 400)`. The capacity of the pipe reduces to 100G (remaining). A->C, 100G arrives and uses the last 100G capacity. The `(A, C)` pipe remains active until the last demand finishes.

   - The benefit is that instead of 3 standalone channels, 6 TRXs, and `3 + 6 + 3 = 12 FSUs` per hop (`100G + 200G + 100G`), we are getting the same result using 1 channel, 2 TRXs, and `6 FSUs` per hop (`50%` FSU reduction and `67%` TRX reduction). So, where is this getting optimized?

   - The optimization is at the electrical IP-router layer. From `eqpt_config.json` (`FS_Ciena_QDD-ZRP-400G`), a standalone `100G-O-31.5` channel uses `31.6 GBaud` and a `200G-E-60` channel uses `60.5 GBaud`. Here we might get confused that `31.6 + 60.5 = 92.1 GBaud`, which is more than `75 GHz` (or even `100 GHz`). So why are we not affecting the existing lightpath? Because those GBaud figures only apply when each demand is established as its own standalone optical channel. Here the only optical carrier is the running `400G-E-65` (`64.6 GBaud`, `75 GHz` / `6 FSUs`). The optimization happens electrically at the IPoDWDM router, which multiplexes the client packet flows onto the running `400GE` interface—nothing changes in the optical spectrum.

2. ***Multi-Hop Grooming (Logical Multi-Hop)***: Suppose we have two active pipes running as `(A, B, 400)` and `(B, C, 400)`, and both pipes have at least `200G` of free space. Now we receive a request `A->C, 200G`. Instead of opening a new lightpath, the `200G` demand is routed across both existing pipes—reserving `200G` of remaining capacity on `(A, B)` and `200G` on `(B, C)` via electrical IP-router OEO forwarding at intermediate node `B` (not creating a new `400G` pipe), with the same `demand_uuid` registered on both pipes so teardown releases both segments atomically.
   - Instead of two separate caches (`_GMRSA_CACHE` and `_GMRSA_PATH_CACHE`), a single unified `_GMRSA_CACHE` directly backs a tiny virtual topology graph (at most 28 nodes, where each active `400G` pipe is an undirected edge with `remaining_capacity`). Single-hop grooming is a direct edge lookup on `(A, C)`; multi-hop grooming runs a BFS over edges with `remaining_capacity >= bitrate` (picking one representative pipe per node pair, so there is no combinatorial expansion), **bounded by the physical shortest-path hop count** between `A` and `C` so a demand cannot detour across excessive virtual pipes. Because torn-down pipes are removed and total simultaneous `400G` pipes are physically capped by C-band FSUs (`<= 47,232 / 6 = 7,872` pipes max, ~1–8 MB RAM), this cache cannot cause an OOM crash.

Everything seems like happy and very creative but there are very sad news also:

- to establish a channel with 400G we need to pass the QoT which is the biggest challenge. And in the previous simulation I have seen that 400G is mostly QoT-blocked instead of spectrum-blocked.
- 100G channel only requires 3 FSUs while 200 and 400 both takes 6 FSUs. Creating pipes with 100G is not worthy at all because it is the lowest bitrate, and creating 200 crates trade-off. For example 2 channels of 100G takes 6 FSUs and 4x TRXs. With grooming we will use the same number of FSUs but we will reduce 2x TRXs. So, what am I going to sacrifice? Optical resource or money? Well, we can decide on which condition to what! ***Another study that will lead us to another paper, so lets not go that direction***.
- The most beneficial seems right now is setting up a highest bitrate channel but that sends us back with the QoT issue.

But the research indeed is fun, isn't it? Here is what I was thinking: `Rename/frame GMRSA as IPoDWDM Multilayer Grooming & Opportunistic Router-Layer Regeneration (OEO Chaining) rather than "pure grooming`.

- Suppose `(A, B, 400)` and `(B, C, 400)` pipes are running (both short segments are QoT-feasible at `400G`, which is why they are running).
- The controller receives a new request `A->C: 400G`, which is **not** end-to-end QoT-feasible at `400G`.
- Splitting `A->C: 400G` from scratch into brand-new `A->B` and `B->C` optical channels when zero virtual pipes exist along the route would behave as dedicated on-demand 3R regeneration—so we disallow splitting from scratch when no existing virtual capacity is reused.
- However, following standard multilayer IP-over-DWDM dynamic traffic grooming (Zhu, Zang & Mukherjee, *IEEE/ACM ToN* 2003; Zhang, Martel & Mukherjee, *IEEE JSAC* 2013), routing a demand across already-lit virtual pipes `(A, B)` + `(B, C)` via IP-router OEO forwarding at `B` is **full multi-hop grooming** (inherently resetting optical GSNR at `B`), and concatenating ≥1 already-lit virtual pipe `(A, B)` with a newly established shared `400G` bridge pipe `(B, C)` that immediately joins `_GMRSA_CACHE` is **hybrid partial stitching** (standard existing-edge + new-edge auxiliary-graph grooming). Both incur intermediate IP-router OEO forwarding at `B`, whose extra pluggables are counted in $O(t)$ and whose electrical switching volume is explicitly tracked via $B_{\text{transit}}(t)$ and $\varepsilon_{\text{sw}}$ in `##### Power Consumption`. Compare the physical optical cost over 2 hops against `fallback`:
  - **`Fallback` (`2 × 200G-E-60` on `A->C`):** `4 TRXs` (`86.0 W`) and **`24` occupied FSUs** (`12 FSUs/hop`). If `4 × 100G-O-31.5`: `8 TRXs` (`148.8 W`) and `24` occupied FSUs.
  - **`GMRSA` (reusing existing/held `400G` pipes `(A, B)` + `(B, C)`):** `4 TRXs` (`90.8 W`, already lit) and only **`12` occupied FSUs** (`6 FSUs/hop`)—**50% less occupied spectrum** than `fallback`, with zero GNPy/RMSA overhead on cache hit.
- Going one step further, we also support **Hybrid Partial Stitching**: if a candidate route has **at least one** existing/held pipe in `_GMRSA_CACHE` with `remaining_capacity >= B_req` (e.g. `(A, B)` is already lit and has enough free space) while a contiguous remaining segment `(B, C)` is missing, the controller reuses `(A, B)` and bridges `(B, C)` with a new big-pipe:
  - **Strict capacity check (`remaining_capacity >= B_req`):** An existing pipe can only be reused if its usable remaining capacity is at least the full requested bitrate (no partial-demand splitting across grooming and fallback). For example, an `(A, B)` `400G` pipe with only `200G` free **cannot** serve a `400G` demand (it can only serve `100G` or `200G`); if multiple pipes exist on `(A, B)`, we skip insufficient pipes and pick the **Best-Fit** pipe (smallest `remaining_capacity >= B_req`), packing partially filled pipes first so full empty pipes stay intact for large demands or drain cleanly when unused.
  - **Matrix-reduction check-before-commit for bridged segments:** Every missing bridge segment `(B, C)` runs through our existing **bitwise matrix reduction + least-loaded fiber ordering + lazy QoT** pipeline (`probe_qot_on_node_candidates_for_mode()` + `expand_node_to_parallel_for_spectrum_check()` with temporary `staged_bitmaps`), restricted to eligible big-pipe capacities (`pipe_cap >= B_req`). Nothing is assigned to the DB or `link_hash_map` during the check (and `staged_bitmaps` prevents slot collisions across multiple gaps). Only if **all** missing segments pass both QoT and spectrum check (and total logical segments stay within the physical shortest-path hop count) do we commit the new pipe(s) and attach the `demand_uuid`; otherwise `staged_bitmaps` is discarded with zero side effects.

- **Dynamic Configuration (No Hard-Coded Pipe Capacity):** Instead of hard-coding `400G` inside GMRSA, we configure eligible big-pipe capacities and hold-off knobs in `sim_orchestrator/parameters.py`:

  ```python
  grooming_pipe_capacities = [400]               # e.g. [400] now; [400, 800] for future 800G studies
  enable_multi_hop = True                        # Step 2 toggle (True for main combined GMRSA; optional ablation/debug)
  enable_hybrid_stitching = True                 # Step 3 toggle (True for main combined GMRSA; optional ablation/debug)
  hold_off_mode = "adaptive"                     # "none" (0 s) | "fixed" (idle_hold_off) | "adaptive" (exact running mean)
  idle_hold_off = 10                             # fixed timeout / initial seed before 2nd arrival (0.167 H)
  cold_pair_threshold = initial_holding_time / 2 # T_cold = H/2 = 30 s (Little's Law threshold & natural cap)
  random_seed = 42                               # Common Random Numbers (CRN) seed shared across Base, Fallback & GMRSA
  traffic_profile = "uniform"                    # "uniform" (w_i = 1) | "gravity" (COST 266 per-city population weights)
  node_weights = { ... }                         # per-city metropolitan population weights (millions) for "gravity" mode
  ```

  - **Traffic Profile (`uniform` vs. `gravity`) & Weight-Selection Rationale:**
    - Under `"uniform"`, every city pair has equal probability (`w_i = 1`, $P(u, v) = 1/378$).
    - Under `"gravity"`, we avoid picking an arbitrary binary "busy vs. non-busy" list or assigning a flat weight (like `4.0`) to all hub cities. Instead, **each of the 28 COST 266 cities receives its own individual weight $w_i$** taken directly from published metropolitan area populations (in millions, from Eurostat Functional Urban Areas plus UK ONS, Swiss FSO, and Serbian SORS national statistics; only relative ratios matter after normalization), and unordered node pairs are sampled exactly proportionally to:
      $$P(u, v) = \frac{w_u \cdot w_v}{\sum_{a < b} w_a \cdot w_b} \qquad (u \ne v)$$
    - We intentionally adopt **pure population gravity ($r = 0$, no distance decay $1/D_{u,v}^r$)** so realistic hot-vs.-cold traffic skew is preserved without artificially shortening average path distances (which would otherwise bias the study toward short `400G`-QoT-feasible hops).
    - **References:**
      - S. De Maesschalck, D. Colle, I. Lievens, M. Pickavet, P. Demeester, C. Mauz, M. Jaeger, R. Inkret, B. Mikac, and J. Derkacz, *"Pan-European Optical Transport Networks: An Availability-based Comparison,"* *Photonic Network Communications*, vol. 5, no. 3, pp. 203–225, 2003 (doi: `10.1023/A:1023088418684`).
      - A. Dwivedi and R. E. Wagner, *"Traffic model for USA long-distance optical network,"* in *Proc. Optical Fiber Communication Conference (OFC)*, 2000, pp. 156–158.
      - Eurostat Functional Urban Areas (FUA) metropolitan population statistics (supplemented by UK ONS, Swiss FSO, and Serbian SORS for non-EU COST 266 cities).
    - When comparing `Base`, `Fallback`, and `GMRSA`, all three branches must use the exact same `traffic_profile` and `node_weights` (documented for cross-branch syncing in [common_adjustments.md](../common_adjustments.md)).
  At runtime, candidate pipe capacities are intersected with the operational modes supported by `terminal_device` in `eqpt_config.json`, filtered to `pipe_cap >= B_req`, and tried highest-capacity first (e.g. `[400]` on `FS_Ciena_QDD-ZRP-400G`, or `[800, 400]` on an `800G` transceiver). Every pipe in `_GMRSA_CACHE` tracks its own `total_capacity_gbps` and `remaining_capacity_gbps`, and any pipe whose capacity is in `grooming_pipe_capacities` is eligible for adaptive hold-off.

Putting `big-virtual-pipes`, single/multi-hop grooming, **hybrid partial stitching**, and **adaptive idle hold-off** together gives a unified 5-step request priority order for any arriving demand of bitrate $B_{\text{req}}$:

1. **Single-Hop Grooming:** Reuse an existing/held direct pipe on `(src, dst)` in `_GMRSA_CACHE` with `remaining_capacity >= B_req` (Best-Fit selection).
2. **Full Multi-Hop Grooming:** Route over a chain of existing/held pipes in `_GMRSA_CACHE` (each with `remaining_capacity >= B_req`, Best-Fit per edge, logical hops $\le$ physical shortest-path hops).
3. **Hybrid Partial Stitching:** Reuse at least one existing/held pipe (`remaining_capacity >= B_req`) along the route and validate missing contiguous segment(s) for an eligible big-pipe capacity (`pipe_cap >= B_req`, highest-first) via our staged bitwise matrix-reduction + lazy QoT pipeline before committing atomically.
4. **New Direct Big-Virtual-Pipe:** Attempt to provision a new direct end-to-end pipe on `(src, dst)` for an eligible capacity in `grooming_pipe_capacities` (`pipe_cap >= B_req`, highest-first). Sub-rate promotion (`pipe_cap > B_req`, e.g., promoting `100G`/`200G` into `400G-E-65`) is only applied when `(src, dst)` is **not** a cold pair ($\bar{\Delta}_{u,v} \le T_{\text{cold}}$); cold pairs skip promotion and provision exact-rate via Step 5 (while a full-rate demand with `B_req == pipe_cap` always attempts direct `400G` first).
5. **Normal `Fallback`:** If no big-pipe option succeeds, fall back to the `fallback` algorithm below (`200G-E-60` / `100G-O-31.5`). Non-pipe fallback channels are never held idle after termination.

Every big-pipe in `_GMRSA_CACHE` (capacity $\in$ `grooming_pipe_capacities`, regardless of which demand bitrate opened it) follows the adaptive idle hold-off rule below when its last active client demand finishes, and any arriving demand with `B_req <= remaining_capacity` can reuse an active or held pipe.

#### Adaptive Idle Hold-Off Heuristic & Analytical Overhead Characterization

Among all these things, the biggest question is: ***how long should we hold an empty `400G` pipe open before tearing it down, hoping another demand arrives soon?***

First, **active holding time vs. idle hold-off time must remain strictly separate**, and **all timestamps use virtual simulation time** (`virtual_time`, never real wall-clock time, so behavior is deterministic and independent of CPU speed):

- While a client demand is active (its simulation holding time, e.g., `t = 45 -> 65`), it consumes pipe capacity and contributes real delivered throughput $B_{\text{trx}}(t)$ and data $D_{\text{tx}}$.
- Once the last active demand inside a `400G` pipe ends (at virtual timestamp `t = 65`), the pipe enters an **idle hold-off state** for $\tau_{\text{hold}}$ seconds (`t = 65 -> 65 + tau_hold`): the optical carrier stays physically lit at `400G` **lit optical line capacity** (carrying 100% idle Ethernet frames), while **useful client throughput** from that pipe is `0 Gbps` (adding `0` to $D_{\text{tx}}$ so idle padding never artificially hides energy waste). Remaining capacity is `400G` free, and the optical transceivers (`2 TRXs`, `45.4 W`) and `6 FSUs/hop` stay occupied and counted in $N_{\text{plugs}}(t)$, $P_{\text{trx}}(t)$, $E_{\text{trx}}$, and $U(t)$. If any demand reuses the pipe before the hold-off expires, the idle timer is cancelled immediately.

**Risk-Bounded Online Hold-Off Heuristic (Why a Finite Timeout $\tau_{\text{hold}}$):**

- Under stationary, memoryless Poisson arrivals with a known rate $\lambda$, a binary hold-or-drop threshold (`0` or $\infty$) would be mathematically optimal for a fixed setup cost—so a finite timeout $\tau_{\text{hold}}$ is **not** claimed as a memoryless optimality proof.
- Instead, in a live controller where future arrival times are unknown (and where locking `6 FSUs/hop` indefinitely starves competing node pairs), a finite hold-off timer acts as a **risk-bounded online heuristic**: it caps worst-case wasted idle energy and spectrum lock per idle episode while reducing optical reconfiguration churn (`optical_pipe_setups`) and preserving pre-lit `400G` virtual chunks for grooming and hybrid stitching. All hold-off durations are expressed relative to the normalized simulation mean holding time $H = 60\text{ s}$ (`idle_hold_off = 0.167 H`, `max_idle_hold_off = 0.5 H`).
- To evaluate hold-off cleanly via ablation, we support three configurable policies (`hold_off_mode` in `parameters.py`):
  1. **`none`**: $\tau_{\text{hold}} = 0\text{ s}$ (immediate teardown when empty; pure grooming baseline).
  2. **`fixed`**: $\tau_{\text{hold}} = \texttt{idle\_hold\_off}$ (`10 s = 0.167 H` uniform budget per empty pipe).
  3. **`adaptive` (exact running mean)**: for each undirected pair `(u, v)`, tracks `first_arrival` $t_{\text{arr}}^{(1)}$ and arrival/reuse count $k$ across every demand arriving for or reusing `(u, v)` (estimating the pair's effective per-pipe reuse rate $\lambda_{\text{eff}}(u,v)$). Under stationary Poisson arrivals within each Erlang run, the exact running sample mean is the **unbiased Maximum-Likelihood Estimator (MLE)** of the pair's mean inter-arrival gap $1/\lambda_{\text{eff}}(u,v)$ with zero arbitrary tuning parameter:
     $$\bar{\Delta}_{u,v}^{(1)} = \texttt{idle\_hold\_off} = 10\text{ s}$$
     $$\bar{\Delta}_{u,v}^{(k)} = \frac{t_{\text{arr}}^{(k)} - t_{\text{arr}}^{(1)}}{k - 1} \qquad (k \ge 2)$$
     When a pipe on `(u, v)` becomes empty, its idle hold-off is:
     $$\tau_{\text{hold}}(u,v) = \begin{cases} 0 & \text{if } \bar{\Delta}_{u,v} > T_{\text{cold}} \;(\text{cold pair, immediate teardown}) \\ \bar{\Delta}_{u,v} & \text{if } \bar{\Delta}_{u,v} \le T_{\text{cold}} \;(\text{naturally capped at } T_{\text{cold}} = H/2) \end{cases}$$

**Why $T_{\text{cold}} = H / 2 = 30\text{ s}$ (Little's Law Derivation):**
By **Little's Law**, the time-averaged number of simultaneously overlapping demands using undirected pair `(u, v)` (with mean holding time $H$ and effective arrival rate $\lambda_{u,v} = 1 / \bar{\Delta}_{u,v}$) is:
$$\bar{N}_{u,v} = \lambda_{u,v} \cdot H = \frac{H}{\bar{\Delta}_{u,v}}$$
Grooming shares a `400G` pipe across multiple client demands only when **at least two demands overlap on average** ($\bar{N}_{u,v} \ge 2$):
$$\frac{H}{\bar{\Delta}_{u,v}} \ge 2 \iff \bar{\Delta}_{u,v} \le \frac{H}{2} = \frac{60}{2} = 30\text{ s}$$
Thus $T_{\text{cold}} = H / 2$ provides a principled, parameter-free boundary that simultaneously acts as the warm/cold gate (for both Step 4 sub-rate promotion and teardown hold-off) and the hard upper cap on $\tau_{\text{hold}}(u, v)$: pairs averaging $\ge 2$ overlapping demands ($\bar{\Delta}_{u,v} \le H/2$) qualify for big-pipe promotion and idle hold-off, whereas pairs averaging $< 2$ overlapping demands ($\bar{\Delta}_{u,v} > H/2$) skip promotion and tear down immediately (`0 s`).

**Parameters:**

- $t_{\text{arr}}^{(1)}, t_{\text{arr}}^{(k)}$: virtual arrival timestamps (in $\text{s}$) of the 1st and $k$-th demands arriving for or reusing undirected pair `(u, v)`.
- $\texttt{idle\_hold\_off} = 10\text{ s}$ (`0.167 H`): fixed hold-off timeout (in `"fixed"` mode) and initial seed before the 2nd arrival (in `"adaptive"` mode).
- $T_{\text{cold}} = H / 2 = 30\text{ s}$ (`0.5 H`, `cold_pair_threshold`): Little's Law warm/cold threshold ($\bar{N}_{u,v} \ge 2$) and natural upper cap on $\tau_{\text{hold}}(u, v)$.

**Analytical Overhead Characterization (Per-Episode Hit Probability & Expected Idle Time):**
Under an effective Poisson reuse rate $\lambda$ on `(u, v)` (characterizing a single-pipe idle episode or a full-rate `400G` arrival; when another partially filled pipe on `(u, v)` can absorb a smaller demand, Best-Fit intentionally consolidates onto that pipe so surplus idle pipes can drain and release spectrum), holding an empty pipe for up to $\tau_{\text{hold}}$ seconds yields:
$$P_{\text{hit}}(\tau_{\text{hold}}) = 1 - e^{-\lambda \tau_{\text{hold}}}, \qquad \mathbb{E}[T_{\text{idle}}] = \int_{0}^{\tau_{\text{hold}}} e^{-\lambda t}\,dt = \frac{1 - e^{-\lambda \tau_{\text{hold}}}}{\lambda}$$
where $P_{\text{hit}}$ is the single-episode reuse probability before timeout and $\mathbb{E}[T_{\text{idle}}]$ is the **expected actual idle time per episode** (truncated exponential, strictly less than $\tau_{\text{hold}}$ whenever early arrivals cancel the timer). Network-wide idle energy overhead across full multi-demand busy periods is measured directly in simulation via $\rho_{\text{idle}} = E_{\text{idle}} / E_{\text{trx}} \times 100\%$, and operational optical reconfiguration churn is tracked via `optical_pipe_setups` ($N_{\text{setups}}$) and `setups_per_accepted_demand` (allowing post-processing setup-cost evaluation $E_{\text{total}}(K) = E_{\text{trx}} + K \cdot N_{\text{setups}}$ for any per-setup energy/cost $K$).

**Illustrative Regime Calculation (COST 266, $28$ nodes $\implies \binom{28}{2} = 378$ undirected pairs, $H = 60\text{ s}$):**
Under uniform random `(src, dst)` traffic at load $E$ Erlangs, direct arrivals to a single pair `(u, v)` have mean inter-arrival time $\mathbb{E}[\Delta t_{\text{arr}}] = \frac{378 \times 60}{E} = \frac{22{,}680}{E}\text{ s}$ (`15.1 s` at `E=1500`, `20.6 s` at `E=1100`, `32.4 s` at `E=700`, `45.4 s` at `E=500`), while busy core pipes reused by multi-hop traffic see shorter effective gaps (`1–8 s`):

1. **Frequent / busy core pipe ($1/\lambda = 5\text{ s}$, $\tau_{\text{hold}} = 5\text{ s}$):**
   $$P_{\text{hit}} = 1 - e^{-1} = 63.2\%, \qquad \mathbb{E}[T_{\text{idle}}] = \frac{0.632}{0.2} = 3.16\text{ s}$$
   Expected idle duration per episode is small (`3.16 s`, ~`5.3%` of one mean demand duration $H = 60\text{ s}$). *(With `fixed = 10 s`, the same hot pair reaches $P_{\text{hit}} = 86.5\%$ at only $\mathbb{E}[T_{\text{idle}}] = 4.32\text{ s}$, which is why comparing `none`, `fixed`, and `adaptive` empirically is valuable.)*
2. **Infrequent / cold pair ($\bar{\Delta}_{u,v} > T_{\text{cold}}$):**
   $$\tau_{\text{hold}} = 0\text{ s} \implies \mathbb{E}[T_{\text{idle}}] = 0\text{ s}$$
   Cold pipes are torn down immediately, wasting zero FSUs or power.
3. **Boundary / moderate pair ($1/\lambda = 30\text{ s}$, $\tau_{\text{hold}} = 30\text{ s}$):**
   $$P_{\text{hit}} = 1 - e^{-1} = 63.2\%, \qquad \mathbb{E}[T_{\text{idle}}] = \frac{0.632}{1/30} = 19.0\text{ s}$$
   Per-episode idle time rises to `19.0 s`, illustrating why $T_{\text{cold}} = H / 2$ bounds the **FSU vs. Power vs. Blocking Probability trade-off** evaluated in simulation.

Finally, if all grooming, stitching, and direct big-pipe steps fail, the request falls back to the `fallback` algorithm below.

#### Two-Event Teardown Lifecycle (`DEMAND_END` vs. `PIPE_TEARDOWN`)

Because client demands and physical optical pipes decouple under GMRSA, `sim_orchestrator/helpers.py` passes `virtual_time` to `/api/provision` and `/api/teardown` (defaulting to `0.0` for standalone `tests/test.py` calls) and schedules two event types on `active_heap`:

1. **`DEMAND_END` (fires at `arrival_time + holding_time`):**
   - Immediately subtracts the client demand's delivered `bitrate_gbps` from `active_bitrate_gbps`.
   - Calls `/api/teardown(uuid=demand_uuid, event_type="demand", virtual_time=end_time)`:
     - **Non-pipe fallback channel:** Releases optical spectrum & DB immediately; simulator subtracts `plugs`, `power_w`, and `occupied_fsus`.
     - **Pipe-backed demand (Steps 1–4):** Removes `demand_uuid` from every traversed pipe in `_GMRSA_CACHE` and restores `remaining_capacity += demand.bitrate` on each pipe:
       - If a pipe still has active demands (`len(pipe.demands) > 0`), it stays active (`0` physical delta).
       - If a pipe reaches `0` active demands, compute $\tau_{\text{hold}}(u, v)$ from its running-mean pair stats:
         - If $\tau_{\text{hold}} == 0$ (cold pair): tear down the optical pipe immediately and subtract its `plugs`, `power_w`, and `occupied_fsus`.
         - If $\tau_{\text{hold}} > 0$: mark the pipe `idle`, increment its `hold_gen` counter, add its power to `active_idle_power_w`, and push a **`PIPE_TEARDOWN`** event onto `active_heap` at `end_time + tau_hold` (physical `plugs`, `power_w`, and `occupied_fsus` remain counted during hold-off).
2. **`PIPE_TEARDOWN` (fires at `end_time + tau_hold`):**
   - Calls `/api/teardown(uuid=channel_uuid, event_type="pipe", hold_gen=hold_gen, virtual_time=teardown_time)`:
     - If a new demand already reused the pipe (`pipe.status == "active"` or `pipe.hold_gen != hold_gen`), the stale event is ignored (no-op).
     - If still `idle` with matching `hold_gen`, release optical spectrum & DB, remove the pipe from `_GMRSA_CACHE`, increment `idle_pipe_timeouts`, and subtract its `plugs`, `power_w`, `idle_power_w`, and `occupied_fsus`.
3. **Erlang Reset & DB Boundary:**
   - `POST /api/graph/update` (`reset_topology()`) clears `_GMRSA_CACHE` and the per-pair running-mean table between Erlang runs.
   - New optical pipes (Step 3 bridges, Step 4 direct pipes) and Step 5 fallback channels commit/release bitmaps and `media_channels` rows in PostgreSQL as before; pure grooming hits (Steps 1–2) update only `_GMRSA_CACHE` in memory (`links.bitmap` is unchanged).

### Fallback Case (Adaptive Multi-Path Fallback)

In this case we support adaptive lower-bitrate multi-path fallback while eliminating the Cartesian `itertools.product` OOM blowup and pre-built tier lists. *(Note on differential delay / skew: because `runtime_paths` exhausts all parallel fibers and disjoint slot blocks on the same shortest node path (`Candidate[1]`, where parallel bundle fibers share identical lengths $\implies 0\text{ ms}$ skew) before spilling onto alternate node combinations (`Candidate[2..N]`), differential propagation delay only occurs in the last-resort cross-route spill-over case, where flow-level IP ECMP/LAG—or OTN virtual concatenation (VCAT) deskew buffers—accommodate the bounded skew across `shortest_hops + 1` paths.)* The simulation starts with:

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

From our `Routing Modulation & Spectrum Assignment (RMSA)` / `GMRSA` algorithms and integration of GNPy, we study physical resource utilization (pluggable transceivers and spectrum) and electrical power/energy consumption across the **base** (`main`, single-carrier), **fallback** (`fallback`, multi-carrier split), and **GMRSA** (`gmrsa`, grooming + hybrid stitching + adaptive idle hold-off) cases.

> **System Boundary & Client-Layer Model (IP-over-DWDM):** All nodes are modeled uniformly as **IP-over-DWDM (IPoDWDM) core routers** hosting `FS_Ciena_QDD-ZRP-400G` pluggables directly in single `400GE` router ports ($\delta_{\text{client}} = 0\text{ W}$; packet/flow-level grooming onto the `400GE` link). Dynamic optical transceiver power covers both the optical line side and the module's host-side `400GE` electrical interface; always-on static optical line-system (OLS) infrastructure (ROADMs and inline/booster/preamp EDFAs) is load-independent and excluded. At multi-hop/stitched OEO nodes, all extra pluggable transceivers are counted directly in $O(t)$, **and** intermediate IP-router electrical transit volume $D_{\text{transit}}$ is explicitly tracked so router switching power $P_{\text{sw}} = \varepsilon_{\text{sw}} \cdot \bar{B}_{\text{transit}}$ (Van Heddeghem et al., *Photonic Netw. Commun.*, 2012) can be swept across realistic $\varepsilon_{\text{sw}}$ values (including $\varepsilon_{\text{sw}} = 0$) to identify the exact break-even point.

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

2. ***Network-Wide Power, Energy, Pluggable Inventory, and Energy per Bit ($e_{\text{bit}}$) — Generalized for Base, Fallback & GMRSA***:

   At any virtual time $t$, distinguish two active sets (in **base** and **fallback**, $O(t) = D(t) = A(t)$ identically; in **GMRSA**, physical optical channels decouple from logical client demands):
   - $O(t)$: set of **physically lit optical channels** at virtual time $t$ (active big-pipes + **idle held** big-pipes $O_{\text{idle}}(t) \subseteq O(t)$ + active fallback channels).
   - $D(t)$: set of **currently active client demands** at virtual time $t$ (each counted **once** end-to-end with its useful delivered bit-rate $b_d$ and logical virtual-hop count $L_d \ge 1$; idle held pipes carry lit optical line capacity filled with idle Ethernet frames and contribute `0 Gbps` to $B_{\text{trx}}(t)$).

   $$N_{\text{plugs}}(t) = \sum_{p \in O(t)} N_{\text{plugs}, p}, \qquad P_{\text{trx}}(t) = \sum_{p \in O(t)} P_{\text{LP}, p}, \qquad P_{\text{idle}}(t) = \sum_{p \in O_{\text{idle}}(t)} P_{\text{LP}, p}$$
   $$B_{\text{trx}}(t) = \sum_{d \in D(t)} b_d, \qquad B_{\text{transit}}(t) = \sum_{d \in D(t)} (L_d - 1) \cdot b_d$$
   Partitioning the evaluation window $[t_0, t_1]$ (length $W = t_1 - t_0 = \sum_{r=1}^{M} \Delta t_r$) at every provision/demand-end/pipe-teardown event strictly clipped to $[t_0, t_1]$:
   $$E_{\text{trx}} = \int_{t_0}^{t_1} P_{\text{trx}}(t)\,dt = \sum_{r=1}^{M} P_{\text{trx}, r} \cdot \Delta t_r, \qquad E_{\text{idle}} = \int_{t_0}^{t_1} P_{\text{idle}}(t)\,dt = \sum_{r=1}^{M} P_{\text{idle}, r} \cdot \Delta t_r$$
   $$D_{\text{tx}} = \int_{t_0}^{t_1} B_{\text{trx}}(t)\,dt = \sum_{r=1}^{M} B_{\text{trx}, r} \cdot \Delta t_r, \qquad D_{\text{transit}} = \int_{t_0}^{t_1} B_{\text{transit}}(t)\,dt = \sum_{r=1}^{M} B_{\text{transit}, r} \cdot \Delta t_r$$
   $$\bar{P}_{\text{trx}} = \frac{E_{\text{trx}}}{W}, \qquad \bar{B}_{\text{trx}} = \frac{D_{\text{tx}}}{W}, \qquad \bar{B}_{\text{transit}} = \frac{D_{\text{transit}}}{W}, \qquad \bar{N}_{\text{plugs}} = \frac{1}{W}\sum_{r=1}^{M} N_{\text{plugs}, r} \cdot \Delta t_r, \qquad \rho_{\text{idle}} = \frac{E_{\text{idle}}}{E_{\text{trx}}} \times 100\%$$
   $$e_{\text{bit}} = \frac{E_{\text{trx}}}{D_{\text{tx}}} = \frac{\bar{P}_{\text{trx}}}{\bar{B}_{\text{trx}}} \quad (D_{\text{tx}} > 0), \qquad P_{\text{total}}(\varepsilon_{\text{sw}}) = \bar{P}_{\text{trx}} + \varepsilon_{\text{sw}} \cdot \bar{B}_{\text{transit}}, \qquad e_{\text{bit, total}}(\varepsilon_{\text{sw}}) = \frac{E_{\text{trx}} + \varepsilon_{\text{sw}} \cdot D_{\text{transit}}}{D_{\text{tx}}}$$
   $$P_{\text{trx, peak}} = \max_{1 \le r \le M} P_{\text{trx}, r}, \qquad N_{\text{plugs, peak}} = \max_{1 \le r \le M} N_{\text{plugs}, r}$$

   **GMRSA Accounting Rules (Anti-Double-Counting & Idle Waste):**

   | Event / Provisioning Mode | Physical Delta in $O(t)$ (`plugs`, `power_w`, `occupied_fsus`) | Client Throughput Delta in $D(t)$ (`bitrate_gbps`) |
   | --- | --- | --- |
   | **Step 1 / 2:** Pure single-hop or multi-hop grooming | `+0` (reusing existing pipe(s); cancels idle state if pipe was held) | `+B_req` (counted once end-to-end) |
   | **Step 3:** Hybrid partial stitching | Only newly opened bridge pipe(s) (`+0` for reused pipe(s)) | `+B_req` (counted once end-to-end) |
   | **Step 4:** New direct big-pipe (e.g. `100G` in `400G`) | `+2 plugs, +45.4 W, +6·h FSUs` | `+B_req` (e.g. `+100 Gbps`) |
   | **Step 5:** Fallback channel (`200G` / `100G`) | Standard `fallback` physical delta | `+B_req` |
   | **Idle hold-off** (last client demand ends on a big-pipe) | Remains in $O(t)$ and enters $O_{\text{idle}}(t)$ (`+2 plugs, +45.4 W, +6·h FSUs`) | `-B_req` removed (`0 Gbps` useful throughput while idle) |

   **Parameters:**
   - $O(t)$, $O_{\text{idle}}(t)$: set of all physically lit optical channels at virtual time $t$, and the subset currently held in idle hold-off (`0` active client demands).
   - $D(t)$: set of active client demands at virtual time $t$, each with useful delivered bit-rate $b_d$ (in $\text{Gbps}$) and logical pipe-hop count $L_d \ge 1$ (`L_d = 1` for single-hop/direct/fallback, `L_d >= 2` for multi-hop grooming and hybrid partial stitching).
   - $N_{\text{plugs}}(t)$, $P_{\text{trx}}(t)$, $P_{\text{idle}}(t)$, $B_{\text{trx}}(t)$, $B_{\text{transit}}(t)$: instantaneous active pluggable count, total lit transceiver power ($\text{W}$), idle hold-off transceiver power ($\text{W}$), useful client throughput ($\text{Gbps}$), and intermediate IP-router OEO electrical transit throughput ($\text{Gbps}$; identically `0` on `Base` and `Fallback`).
   - $[t_0, t_1]$, $W = t_1 - t_0$: measurement window start, end, and virtual-time duration ($\text{s}$).
   - $M$, $\Delta t_r$: number and duration ($\text{s}$) of constant-state inter-event sub-intervals in $[t_0, t_1]$.
   - $E_{\text{trx}}$, $E_{\text{idle}}$, $\rho_{\text{idle}}$: total electrical transceiver energy ($\text{J}$), energy spent holding idle pipes ($\text{J}$), and idle energy share (`idle_energy_pct`, in `%`).
   - $D_{\text{tx}}$, $D_{\text{transit}}$: total useful client data volume transmitted ($\text{Gbit}$) and total intermediate OEO electrical transit volume switched at intermediate router nodes ($\text{Gbit}$) over $[t_0, t_1]$.
   - $\bar{P}_{\text{trx}}$, $\bar{B}_{\text{trx}}$, $\bar{B}_{\text{transit}}$, $\bar{N}_{\text{plugs}}$: time-averaged active transceiver power ($\text{W}$), useful throughput ($\text{Gbps}$), intermediate electrical transit throughput ($\text{Gbps}$), and pluggable count.
   - $\varepsilon_{\text{sw}}$, $P_{\text{total}}(\varepsilon_{\text{sw}})$, $e_{\text{bit, total}}(\varepsilon_{\text{sw}})$: router per-Gbps electrical transit switching power factor ($\text{W/Gbps}$, swept in post-processing including $\varepsilon_{\text{sw}} = 0$), combined transceiver + OEO switching power ($\text{W}$), and combined energy per useful bit ($\text{W/Gbps}$).
   - $e_{\text{bit}}$: transceiver energy per useful bit ($\text{W/Gbps}$, equivalent to $\text{nJ/bit}$; lower is better).
   - $P_{\text{trx, peak}}$, $N_{\text{plugs, peak}}$: peak simultaneous transceiver power ($\text{W}$) and active pluggables during $[t_0, t_1]$.

3. ***Spectrum Resource Metrics Alongside Power — Base, Fallback & GMRSA Cases***:

   For each physically lit optical channel $p \in O(t)$ with $n_{c,p}$ optical sub-channels (counting occupied FSUs summed across all traversed fiber links, including idle held pipes in $O_{\text{idle}}(t)$):
   $$u_p = \sum_{j=1}^{n_{c,p}} s_{p,j} \cdot h_{p,j}, \qquad U(t) = \sum_{p \in O(t)} u_p, \qquad \bar{U} = \frac{1}{W}\sum_{r=1}^{M} U_r \cdot \Delta t_r$$
   $$\bar{\rho}_{\text{FSU}} = \frac{\bar{U}}{F_{\text{total}}} \times 100\%, \qquad F_{\text{total}} = L_{\text{fibers}} \cdot S, \qquad u_{\text{Gbps}} = \frac{\bar{U}}{\bar{B}_{\text{trx}}} = \frac{\sum_{r=1}^{M} U_r \cdot \Delta t_r}{D_{\text{tx}}} \quad (D_{\text{tx}} > 0)$$

   **Parameters:**
   - $s_{p,j}$, $h_{p,j}$: contiguous FSUs per hop (`3` or `6`) and fiber hops traversed by sub-channel $j$ of optical channel $p$.
   - $u_p$, $U(t)$, $U_r$, $\bar{U}$: occupied FSUs locked by optical channel $p$ across all traversed links, instantaneous occupied FSUs across all lit channels $O(t)$, sub-interval value, and time-averaged occupied FSUs over $[t_0, t_1]$.
   - $L_{\text{fibers}}$: total `optical-line` fibers (read dynamically from `/api/graph/update`; `123` for `3x` links, `82` for `2x` links).
   - $S = 384$, $F_{\text{total}} = L_{\text{fibers}} \cdot S$: FSUs per fiber and total network FSU capacity (`47,232` for `3x`, `31,488` for `2x`).
   - $\bar{\rho}_{\text{FSU}}$: time-averaged network-wide FSU occupancy percentage.
   - $u_{\text{Gbps}}$: occupied FSUs per delivered useful Gbps ($\text{FSUs/Gbps}$; lower is better).

4. ***Blocking Metrics for Heterogeneous Bitrates (Request BP, Bandwidth Blocking Probability `BBP`, & Per-Bitrate Fairness)***:

   Alongside request blocking probability ($\text{BP} = N_{\text{blocked}} / N_{\text{steady}}$), we track **Bandwidth Blocking Probability (`BBP`)** and per-bitrate blocking for each rate class $r \in \{100, 200, 400\}\text{ Gbps}$:
   $$\text{BBP} = \frac{\sum_{i \in \text{blocked}} B_{\text{req}, i}}{\sum_{i \in \text{steady}} B_{\text{req}, i}}, \qquad \text{BP}_{r} = \frac{N_{\text{blocked}, r}}{N_{\text{steady}, r}}$$

   **Output Schema Reference (GMRSA per-Erlang JSON — all numeric fields shown as `null` placeholders):**

   ```text
   [64000] successful_requests=..., blocked_requests_qot=..., blocked_requests_spectrum=..., blocking_probability=..., ci=..., avg_plugs=..., peak_plugs=..., avg_power_w=..., peak_power_w=..., e_bit_w_per_gbps=..., fsu_occupancy_pct=..., fsus_per_gbps=...
   ```

   ```json
   {
       "bitrate": "Dynamic",
       "traffic_profile": "uniform",
       "random_seed": 42,
       "load": null,
       "transient_requests": null,
       "steady_requests": null,
       "successful_requests": null,
       "blocked_requests": null,
       "blocked_due_to_qot": null,
       "blocked_due_to_spectrum": null,
       "blocking_probability": null,
       "bandwidth_blocking_probability": null,
       "per_bitrate_blocking": {
           "100G": {"requests": null, "blocked": null, "blocking_probability": null},
           "200G": {"requests": null, "blocked": null, "blocking_probability": null},
           "400G": {"requests": null, "blocked": null, "blocking_probability": null}
       },
       "relative_ci": null,
       "stop_reason": "ci_threshold",
       "execution_time_sec": null,
       "avg_execution_time_ms": null,
       "avg_algo_time_ms": null,
       "steady_window_s": null,
       "resources_and_power": {
           "avg_pluggables": null,
           "peak_pluggables": null,
           "total_energy_j": null,
           "total_data_gbit": null,
           "avg_power_w": null,
           "peak_power_w": null,
           "avg_throughput_gbps": null,
           "energy_per_bit_w_per_gbps": null
       },
       "spectrum": {
           "avg_occupied_fsus": null,
           "avg_fsu_occupancy_pct": null,
           "occupied_fsus_per_gbps": null
       },
       "gmrsa": {
           "single_hop_groomed": null,
           "multi_hop_groomed": null,
           "hybrid_stitched": null,
           "new_big_pipe": null,
           "fallback": null,
           "optical_pipe_setups": null,
           "setups_per_accepted_demand": null,
           "idle_pipe_hits": null,
           "idle_pipe_timeouts": null,
           "idle_energy_pct": null,
           "total_transit_gbit": null,
           "avg_transit_gbps": null
       }
   }
   ```

#### Algorithm [simulation]

The following command triggers the simulation:

```bash
nohup python sim_orchestrator/simulator.py --output=my_run.txt > /dev/null 2>&1 &
```

1. requests are generated configured in [simulation-parameters](parameters.py)
2. first we run a transient period mentioned in line #58
   - once the transient phase is complete put a result like: total_requests=5000, successful_requests= 4900, blocked_requests_qot=50, blocked_requests_spectrum=50
3. after the transient period ends we start counting the blockings: qot (reach), spectrum
4. the erlang is defined, arrival rate is computed, ci and z is given and holding time is specified (but its markovian).
5. **Common Random Numbers (`random_seed = 42` in `parameters.py`):** each Erlang run instantiates a dedicated local `rng = random.Random(random_seed)` and draws `duration = rng.expovariate(holding_rate)` unconditionally **before** calling `provision_lightpath()`, keeping the arrival stream strictly synchronized across `Base`, `Fallback`, and `GMRSA` under both `"uniform"` and `"gravity"` traffic profiles.
6. **Pure controller decision latency (`avg_algo_time_ms`):** `/api/provision` times pure decision logic (`algo_time_ms`, excluding HTTP serialization and PostgreSQL commit I/O) and the simulator reports `avg_algo_time_ms` alongside wall-clock `avg_execution_time_ms`.
7. each erlang will run until we meet the CI threshold, an intermediate result will be displayed after each 1000 requests.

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
