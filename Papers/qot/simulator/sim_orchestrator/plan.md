# About

This document details the simulation plan.

## Idea

We are going to collect:

1. Modern ZR and ZR+ coherent pluggable transceivers provide discrete, vendor-fixed operational modes trading spectral efficiency against optical reach (required GSNR) and per-mode electrical power.
2. Specifically, our `FS_Ciena_QDD-ZRP-400G` transceiver is modeled in `eqpt_config.json` with three backbone-capable modes: `100G-O-31.5` (`31.6 GBd`, QPSK, `3 FSUs`), `200G-E-60` (`60.5 GBd`, QPSK, `6 FSUs`), and `400G-E-65` (`64.6 GBd`, 16QAM, `6 FSUs`).
   - *Exclusion of `200G-O-31.5` (`3 FSUs`, `19.7 W`):* Long-haul QPSK `200G` cannot fit in `37.5 GHz` or `50 GHz` and requires `60.5 GBd` (`75 GHz` / `6 FSUs`, `200G-E-60`). Although the datasheet lists a `3`-FSU `200G-O-31.5` (16QAM, OpenROADM FEC) mode, its `19.1 dB/12.5 GHz` ROSNR equals **`15.07 dB` in-band SNR**—`+1.60 dB` stricter (shorter reach) than even `400G-E-65` (`20.6 dB/12.5 GHz` = `13.47 dB` in-band SNR, which already fails QoT on ~70% of COST 266 pairs). Thus `200G-O-31.5` is unsuitable for European backbone reach and is excluded from the primary mode set.
3. Symbol rate (channel bandwidth) and modulation order are independent physical knobs ($R_b \approx 2 \cdot \log_2(M) \cdot R_s$ net of FEC/pilot overhead). Increasing constellation order (from QPSK in `200G-E-60` to 16QAM in `400G-E-65` within the same `6`-FSU / `75 GHz` channel) doubles bit-rate per FSU, but shrinks minimum Euclidean constellation spacing and therefore requires higher received GSNR—shortening optical reach.
4. On `main`, this forms the **Base** single-carrier IP-over-DWDM baseline (`100G -> 3 FSUs`, `200G -> 6 FSUs`, `400G -> 6 FSUs`), blocking immediately when QoT (reach) or contiguous spectrum fails (compared against `fallback` and `gmrsa` branches).
5. We evaluate request and bandwidth blocking probabilities (`BP`, `BBP`, per-bitrate blocking, QoT vs. spectrum blocking), transceiver count and electrical power/energy per useful bit ($e_{\text{bit}}$), occupied FSUs and spectrum utilization ($u_{\text{Gbps}}$), and controller decision latency (`avg_algo_time_ms`).

***Maybe other ideas will pop-up during the research***

## Topology Design

The [topology-configuration](../topology_data.md) will contain ROADMs only. Why? In this simulation we are focusing on spectrum efficiency. The path blocking is expected only in terms of spectrum unavailability not physical lackings. So we are going to assume that we have enough number of transponders/transceivers available. But QoT requires a specific model for GSNR calculation. This is why in the simulation parameters we will hard code a fixed model of terminal device.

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
4. Once the hash-map is generated a log must be put to show how much space it took (in terms of bytes).

### QoT cache

To avoid redundant GNPy computation across repeated requests, we cache [equipment-details](../eqpt_config.json) in `_EQUIPMENT_CACHE` (reducing file reads and deep-copies), device types in `DEVICE_TYPE_CACHE`, and the propagated full-band comb metrics in `_QOT_COMB_CACHE` (keyed by `(trx_type, route_distances, mode_format, starting_index % cand_m_slots)`) so repeated QoT evaluations resolve in $\mathcal{O}(1)$ time while preserving per-frequency GSNR under a full-load homogeneous comb approximation. We intentionally removed `_DESIGNED_NETWORK_CACHE` because storing full designed GNPy graphs (~1–1.5 MB/route) scaled to several GB of RAM and slowed down cache-size telemetry; instead, GNPy builds and designs the network on demand only on a `_QOT_COMB_CACHE` miss (at most 5 times per route for 3/6-slot modes) and releases it immediately after propagation.

## Algorithms

The algorithm will be explained for 3 different cases. The first case is:

### Base Case

In this case we will take the most straight forward approach. The simulation will start with a command:

```bash
nohup python sim_orchestrator/simulator.py --output=my_run.txt > /dev/null 2>&1 &
```

1. The simulator will randomly generate (src, dst, and bitrate) based on the configuration specified in @parameters.py.
2. It will run for the specific transient phase and then we will start the counting the parameters.

#### Algorithm [single request]

The request picks up (src, dst and bitrate), e.g: (london, paris, 400) and then:

1. The request then goes to @routes.py->`api_provision()` and in @routes.py_>`helpers.path_computation_and_qot` we start the path computation.
2. But in this research we are going to take a new approach regarding path computation. Here is the logical plan:
    - in our current path computation we are using the links bitmaps to search the least bottleneck point.
    - for example a path from `london->milan` gives us 7 candidate paths within 5 hops and 1297 combinations. Each path's  bitmap is intersected among and found total slots that are marked as `1`.

    ```bash
    [london:egress-9->paris:egress-3, paris:egress-9->strasbourg:egress-6, strasbourg:egress-9->zurich:egress-3, zurich:egress-9->milan:egress-3], distance: 1659.0km, slots: 384
    ```

    - does this `slots: 384` guarantee that these 384 slots are contiguous? No!
    - Now imagine a path with 10 or 20 hops and with more candidates! The combinatorial explosion still appears when we are determine the find the best path based on spectrum availability (it's not visible in first-fit and random-fit cases).
    - but we can solve this by changing the math, which can reduce the combinatorial execution from `exponential` to `linear`.
    - we have all our candidate paths here `node_paths`. This collections contain path with different hops. So, first we will sort them out based on distance.
        - then put a log to see the paths with their distances (sorted)
    - then we perform a **lazy interleaved** probe QoT + spectrum check on the distance-sorted candidates via `probe_qot_on_node_candidates()` in @qot.py (implemented as a generator yielding one candidate at a time):
        - starting from Candidate `[1]`, we probe only the requested bitrate mode; if it passes QoT, we immediately yield it to `expand_node_to_parallel_for_spectrum_check()` (saving the feasible mode's required FSUs $k$ and probe GSNR results).
        - as soon as a QoT-feasible candidate matches contiguous spectrum, we **stop immediately** so longer candidates `[i+1..N]` are never probed or added to `_QOT_COMB_CACHE`.
        - if a candidate fails QoT, we stop strictly at that first infeasibility (returning `blocking_reason = "qot"` if `0` candidates passed QoT so far, or `blocking_reason = "spectrum"` if `>= 1` earlier candidate passed QoT but failed spectrum).

        ```bash
        [routes.py]: Simulating for london->milan with 200.0Gbps
        [helpers.py]: 7 node paths within 5 hops:
        [qot.py]: Probe-QoT Candidate[1/7] (200G): GSNR=21.57 dB (Req=16.00 dB) | slots=6
        [helpers.py]: Selected Path[1]: [...] | d=1659.0 km | hops=4 | starting_index=0 | slots=6
        [qot.py]: Running actual QoT on [london -> paris -> strasbourg -> zurich -> milan] for 200.0Gbps
        ```

    - in `expand_node_to_parallel_for_spectrum_check()`, we use a **bitwise matrix reduction** followed by **lazy linear column verification** instead of Cartesian parallel expansion.

      #### Mathematical Formulation & Time Complexity

        **Notation:**
        - $C$: number of **columns** = number of hops along the candidate node path.
        - $R_c$: number of **rows** (parallel fibers) in column/hop $c \in \{1, \dots, C\}$, differentiated by ingress/egress ports; let $R = \max_{1 \le c \le C} R_c$ (for uniform parallel links, $R_c = R$ for all $c$).
        - $S$: total number of FSUs per fiber bitmap (indexed $0, 1, \dots, S-1$ from left to right; $S = 384$ in C-band).
        - $k$: required contiguous FSUs for the requested bitrate's operational mode (e.g., $k = 3$ for `100G-O-31.5`, $k = 6$ for `200G-E-60` / `400G-E-65`).
        - $B_{r,c} \in \{0,1\}^S$: raw spectrum availability bitmap of fiber (row) $r$ on hop (column) $c$ (`1` = free, `0` = occupied). For non-uniform numbers of **rows per column** ($R_c < R$), missing cells are padded with $0$ (identity of bitwise `OR`: $x \vee 0 = x$).

        **Equations:**
        1. **Column-wise bitwise `OR`** (per-hop aggregated availability):
           $$H_c = \bigvee_{r=1}^{R_c} B_{r,c}, \qquad c = 1, \dots, C \tag{1}$$
           Exact cost: $\sum_{c=1}^{C} (R_c - 1) = C(R - 1)$ bitwise `OR` operations (uniform $R$).
        2. **Across-column bitwise `AND`** (end-to-end necessary-condition bitmap):
           $$P = \bigwedge_{c=1}^{C} H_c \tag{2}$$
           Exact cost: $C - 1$ bitwise `AND` operations. Total reduction cost across (1) and (2):
           $$N_{\text{reduce}} = C(R - 1) + (C - 1) = R \cdot C - 1 = \mathcal{O}(R \cdot C) \tag{3}$$
           *(Necessary condition: if any valid fiber path has $k$ contiguous free slots $[s, s+k-1]$, then $P[j] = 1$ for all $j \in \{s, \dots, s+k-1\}$. If no such window exists in $P$, the path is guaranteed spectrum-blocked with zero false negatives.)*
        3. **Sliding-window candidate tuple list $T$** (overlapping step-$1$ windows of width $k$):
           $$T = \left[\, (s, s+1, \dots, s+k-1) \;\middle|\; 0 \le s \le S - k,\; \forall\, j \in \{s, \dots, s+k-1\},\; P[j] = 1 \,\right] \tag{4}$$
           Note $|T| \le S - k + 1$. Overlapping step-$1$ windows are required so a valid block straddling a non-overlapping boundary is never missed; tuples are evaluated lazily in increasing order of $s$.
        4. **Linear column verification** for each tuple $t = (s, \dots, s+k-1) \in T$: directly check whether the $k$-slot slice starting at index $s$ is all `1`s (e.g., `bm_str.startswith("1" * k, s)` — no 384-bit mask $M_s$ construction or shifting needed). For each column $c = 1, \dots, C$, linearly search rows $r = 1, \dots, R_c$ for the first fiber satisfying:
           $$B_{r,c}[s : s + k] = \underbrace{\texttt{11}\dots\texttt{1}}_{k} \tag{5}$$
           - If every column $c \in \{1, \dots, C\}$ finds a matching row $r_c^*$, form the path $(r_1^*, \dots, r_C^*)$ with `starting_index` $= s$ and **exit immediately**.
           - If any column $c$ has no matching row (a cross-fiber phantom block), abort tuple $t$ immediately and test the next tuple in $T$.

        **Complexity Comparison:**
        - **Baseline Cartesian parallel expansion:** enumerates $\prod_{c=1}^{C} R_c = R^C$ combinations (exponential in hop count $C$), intersecting $C$ bitmaps per combination $\implies \mathcal{O}(C \cdot R^C)$.
        - **Bitwise matrix reduction + lazy linear verification:**
          - **Best / typical case** (first tuple in $T$ matches all columns, $1$ linear scan): **$\mathcal{O}(R \cdot C)$** (linear in matrix size).
          - **Worst case** (up to $|T|$ tuples tested before succeeding or blocking): **$\mathcal{O}(|T| \cdot R \cdot C) \subseteq \mathcal{O}(S \cdot R \cdot C)$** (strictly polynomial, eliminating the exponential $R^C$ blowup).
        - Works for both uniform ($R_c = R$) and non-uniform numbers of **rows per column** ($R_c$ varying across hops $c$).

      #### Step-by-Step Worked Example (Proving Equations 1–5)

        Consider path `A -> B -> C` for a `100G` demand with toy bitmap width $S = 8$ (indices $0 \dots 7$):
        - $C = 2$ columns (hops): Col 1 = `A -> B`, Col 2 = `B -> C`
        - $R_1 = R_2 = R = 2$ rows (parallel fibers per hop)
        - $k = 3$ required contiguous FSUs

        **Matrix $B = [B_{r,c}]$:**

        > Row 1: $B_{1,1}$ (`A-1 -> B-1`) = `01110011`,  $B_{1,2}$ (`B-3 -> C-3`) = `01100011`
        > Row 2: $B_{2,1}$ (`A-2 -> B-2`) = `00011110`,  $B_{2,2}$ (`B-4 -> C-4`) = `00011110`

        - **Applying Equation (1) — Column-wise bitwise `OR`** ($C(R - 1) = 2(2 - 1) = 2$ `OR` ops):
          - Column 1 (`A -> B`):
            > `A-1 -> B-1` : `01110011`
            > `A-2 -> B-2` : `00011110`
            > $H_1$ (`A -> B`) : `01111111`
          - Column 2 (`B -> C`):
            > `B-3 -> C-3` : `01100011`
            > `B-4 -> C-4` : `00011110`
            > $H_2$ (`B -> C`) : `01111111`

        - **Applying Equation (2) — Across-column bitwise `AND`** ($C - 1 = 1$ `AND` op):
          > $P = H_1 \wedge H_2$ : `01111111` `AND` `01111111` = `01111111`

          - **Verifying Equation (3):** $2\text{ OR} + 1\text{ AND} = 3 = R \cdot C - 1 = 2 \cdot 2 - 1$ bitwise ops (instead of expanding $R^C = 2^2 = 4$ combinations, or $3^{10} = 59{,}049$ at $R = 3, C = 10$).

        - **Applying Equation (4) — Sliding-window candidate tuples $T$** ($k = 3$, step $1$):
          - From $P = \texttt{01111111}$ (free indices $1 \dots 7$), all overlapping $3$-slot windows are:
            $$T = \left[(1,2,3),\; (2,3,4),\; (3,4,5),\; (4,5,6),\; (5,6,7)\right]$$
            with $|T| = 5 \le S - k + 1 = 8 - 3 + 1 = 6$.

        - **Applying Equation (5) — Lazy linear column verification** (`B_{r,c}[s : s + 3] == "111"`):
          - **Try tuple `(1, 2, 3)`** ($s = 1$, target `111`):
            - Col 1 (`A -> B`): `B_{1,1}[1..3] = 111 == 111` (match: `A-1 -> B-1`).
            - Col 2 (`B -> C`):
              - Row 1 (`B-3 -> C-3`): `B_{1,2}[1..3] = 110 != 111` (slot `3` is occupied).
              - Row 2 (`B-4 -> C-4`): `B_{2,2}[1..3] = 001 != 111` (slots `1, 2` are occupied).
            - Col 2 has no single fiber with all 3 slots (`(1,2,3)` is a cross-fiber phantom block) → abort `(1,2,3)` and advance.
          - **Try tuple `(2, 3, 4)`** ($s = 2$, target `111`):
            - Col 1 (`A -> B`):
              - Row 1 (`A-1 -> B-1`): `B_{1,1}[2..4] = 110 != 111`.
              - Row 2 (`A-2 -> B-2`): `B_{2,1}[2..4] = 011 != 111`.
            - Col 1 fails immediately (Col 2 is skipped) → advance.
          - **Try tuple `(3, 4, 5)`** ($s = 3$, target `111`):
            - Col 1 (`A -> B`):
              - Row 1 (`A-1 -> B-1`): `B_{1,1}[3..5] = 100 != 111`.
              - Row 2 (`A-2 -> B-2`): `B_{2,1}[3..5] = 111 == 111` → select **`A-2 -> B-2`**.
            - Col 2 (`B -> C`):
              - Row 1 (`B-3 -> C-3`): `B_{1,2}[3..5] = 000 != 111`.
              - Row 2 (`B-4 -> C-4`): `B_{2,2}[3..5] = 111 == 111` → select **`B-4 -> C-4`**.
            - **All $C = 2$ columns matched → exit search immediately** (tuples `(4,5,6)` and `(5,6,7)` are never checked).

        - **Result & Complexity Verification:**
          - Selected path: **`A-2 -> B-2` -> `B-4 -> C-4`**, `starting_index = 3`, slots `(3, 4, 5)`.
          - Notice why Equation (4)'s overlapping windows were essential: non-overlapping tuples `{(1,2,3), (4,5,6)}` would have skipped `(3,4,5)` — the earliest valid slot block.
          - Total work: $3$ reduction ops ($= R \cdot C - 1$) + $9$ slice checks across $3$ tuples ($3 + 2 + 4 \le 3 \cdot R \cdot C = 12 \le |T| \cdot R \cdot C = 20$).

    - if we find a match then we return that path (along with `starting_index`) for actual quality of transmission that we are doing now
    - if we don't find a path then it is a spectrum block and we don't have to go for QoT
3. Following the path computation we reach @helpers.py#635 where we have to perform QoT now. To perform the QoT we need the `transceiver` model, but we have removed them from the database and decided to use it manually from the @parameters.py#4. At this point check `@parameters.py#4` where it is specified how can we retrieve the `transceiver` model. We are assuming all the transceivers are same in this topology.
4. The QoT evaluation workflow right now is correct and no changes required, except some changes because we modified the workflow. We have to check what is broken and then fix them.
5. Once the QoT is done we know the following information: starting index, FSUs, bandwidth, central frequency, and whether the exact requested bitrate is feasible on a single transceiver (`required_transceivers = 1`).
6. On `main`, QoT evaluates **only** operational modes whose `bit_rate` matches the requested bitrate (`400G -> 400G-E-65`, `200G -> 200G-E-60`, `100G -> 100G-O-31.5`). There is **no** automatic fallback to lower bitrates or multi-transceiver path splitting on `main` *(lower-bitrate multi-path fallback is isolated in the `fallback` git branch for comparison)*.
7. Distance-sorted QoT-feasible node candidates within `shortest_hops + 1` are checked one by one via `expand_node_to_parallel_for_spectrum_check()` for a single contiguous `k` (`m_slots`) block:
    - If no QoT-feasible candidate path has `k` contiguous FSUs, the request is refused immediately with `blocking_reason = "spectrum"`.
    - If the probe finds no QoT-feasible candidate (for example `london -> milan` at `400G`), or final QoT evaluation fails the GSNR threshold (or no mode matches the requested bitrate), the request is refused immediately with `blocking_reason = "qot"` (QoT / reach blocking).
8. ***QoT[not considered in this simulation]***: this is an important point that touches every scenario. We are exposing the workflow here but this is one of the core features.

    The algorithm computes the starting frequency and central frequency for the allocated slot block, and `create_arbitary_spectral_info()` in GNPy assumes a uniform channel count from `src->dst`. For example: to reach from A->D we have 2 intermediate nodes B, C. Since these are ROADMs, they have non-uniform number of channels propagating through their degrees. A->B can have 3 channels, B->C can have 4, C->D can have 10. But GNPy assumes uniform loading end-to-end. According to my knowledge GNPy does not provide this per link channel evaluation, so we would have to create a helper function in [qot_engine](../app/qot_engine.py) to implement it. One thing I don't understand is that, why GNPy didn't provide this? Is the GSNR variation very low that it doesn't matter at all?

   ***This will be another study, and in this one we are not going with this.***

    -----

    ***So, what are we adopting for this simulation? [considered in this simulation]***

    - we will provide GNPy our starting index only. Using that starting index GNPy will create the full band comb as per current requests bandwidth, compute the central frequency and perform an end to end GSNR calculation for the single requested lightpath.

    ***What happens if the requested operational mode is not feasible for this transmission***?
    - we refuse this connection immediately (no fallback on `main`) and record the blocking as `qot` (QoT / optical-reach) blocking, not `spectrum`.
9. At this point we have the exact information to propagate our channel on the selected single path. Now it is time to allocate the slots from the path links, store the lightpath in the database, and update our `link_hash_map`.

##### Power Consumption

From our `Routing Modulation & Spectrum Assignment (RMSA)` algorithm and integration of GNPy, we have setup a simulation where we can put network loads and find our Blocking Probability. Alongside blocking probability, we also study physical resource utilization (pluggable transceivers and spectrum) and electrical power/energy consumption across the **base** (`main`, single-carrier) and **fallback** (`fallback`, multi-carrier split) cases.

> **System Boundary & Client-Layer Model (IP-over-DWDM):** All nodes are modeled uniformly as **IP-over-DWDM (IPoDWDM) core routers** hosting `FS_Ciena_QDD-ZRP-400G` pluggables directly in single `400GE` router ports ($\delta_{\text{client}} = 0\text{ W}$, bidirectional symmetric demands). Dynamic optical transceiver power covers both the optical line side and the module's host-side `400GE` electrical interface; always-on static optical line-system (OLS) infrastructure (ROADMs and inline/booster/preamp EDFAs) is load-independent and excluded from dynamic power comparisons.

The current configuration in @eqpt_config.json doesn't provide any field to put the power related information. Since number of transceivers and power consumption is a related study, we proceed with both of them using @qdd_zrp_400g_ciena_data_sheet.md:

- does GNPy provide any type of runtime API or functionalities to calculate any type of power related information?

> For wall-plug electrical power consumption, GNPy doesn't provide anything built-in (it models optical signal power only).

- what kind of power related information we get or calculate from @qdd_zrp_400g_ciena_data_sheet.md? If GNPy doesn't have anything we can design our own.

The datasheet @qdd_zrp_400g_ciena_data_sheet.md provides per-module maximum power dissipation at $75^\circ\text{C}$ (worst-case thermal operating condition, single non-breakout client mode):

- `400G-E-65` -> `75 GHz`, `6 FSUs` consumes `22.7 W` per module at $75^\circ\text{C}$
- `200G-E-60` -> `75 GHz`, `6 FSUs` consumes `21.5 W` per module at $75^\circ\text{C}$
- `100G-O-31.5` -> `37.5 GHz`, `3 FSUs` consumes `18.6 W` per module at $75^\circ\text{C}$
- For an E2E bidirectional lightpath we always need `2x` transceivers (`src` and `dst`) per optical carrier, so per-carrier consumption doubles (`45.4 W`, `43.0 W`, and `37.2 W`, respectively).

> How do we calculate physical resource and power consumption?

1. ***Per-Lightpath Pluggables ($N_{\text{plugs}, i}$) and Power ($P_{\text{LP}, i}$) — Base & Fallback Cases***:

   In general, including the optional breakout client-interface offset $\delta_{\text{client}} \in \{0, 0.5\}\text{ W}$, per-sub-channel pair power is $2 \cdot (P_{D, m} + \delta_{\text{client}})$, where $P_{D, m} \in \{P_{D, m}^{\text{typ}}, P_{D, m}^{\text{max}}\}$ is the single-module electrical power dissipation (in $\text{W}$) for operational mode $m$. In our study we adopt $P_{D, m} = P_{D, m}^{\text{max}}$ ($75^\circ\text{C}$ worst case) and exclude $\delta_{\text{client}}$ ($\delta_{\text{client}} = 0\text{ W}$, assuming non-breakout client interfaces).

   For an accepted lightpath $i$ composed of $n_{c,i}$ parallel optical sub-channels:
   $$N_{\text{plugs}, i} = 2 \cdot n_{c,i}, \qquad P_{\text{LP}, i} = \sum_{j=1}^{n_{c,i}} 2 \cdot P_{D, m_{i,j}}$$
   When all $n_{c,i}$ sub-channels of lightpath $i$ use the same operational mode $m_i$ (which holds trivially in the base case and in uniform-rate fallback splitting):
   $$P_{\text{LP}, i} = 2 \cdot n_{c,i} \cdot P_{D, m_i} = N_{\text{plugs}, i} \cdot P_{D, m_i}$$

   **Parameters:**
   - $i$: index of an accepted lightpath request.
   - $n_{c,i}$: number of aggregated parallel optical sub-channels (`channel_aggregated`) serving lightpath $i$ ($n_{c,i} = 1$ in the **base** case; $n_{c,i} \ge 1$ in the **fallback** case, e.g., $n_{c,i} = 2$ when a `400G` request splits into $2 \times 200\text{G}$, or $n_{c,i} = 4$ for $4 \times 100\text{G}$).
   - $j \in \{1, \dots, n_{c,i}\}$: index of an individual optical sub-channel belonging to lightpath $i$.
   - $N_{\text{plugs}, i}$: total number of pluggable transceiver modules required by lightpath $i$ (`2` modules per sub-channel: one at `src`, one at `dst`).
   - $m_{i,j}$ (or $m_i$): operational mode selected for sub-channel $j$ (or shared across lightpath $i$).
   - $P_{D, m_{i,j}}$ (or $P_{D, m_i}$): single-module maximum electrical power dissipation (in $\text{W}$) of mode $m_{i,j}$ from the datasheet.
   - $P_{\text{LP}, i}$: total E2E electrical power (in $\text{W}$) drawn by all pluggable transceivers of lightpath $i$.

2. ***Network-Wide Power, Energy, Pluggable Inventory, and Energy per Bit ($e_{\text{bit}}$)***:

   - **Single-lightpath intuition:** Suppose a single `400G` lightpath $i$ (`400G-E-65`, $n_{c,i} = 1$, $P_{\text{LP}, i} = 45.4\text{ W}$, bit-rate $b_i = 400\text{ Gbps}$) stays active over $\Delta t = 20\text{ s}$. It consumes energy $\Delta E = P_{\text{LP}, i} \cdot \Delta t = 45.4 \cdot 20 = 908\text{ J}$ and transmits $\Delta D = b_i \cdot \Delta t = 400 \cdot 20 = 8{,}000\text{ Gbit}$. Its time-averaged power and throughput over $\Delta t$ are $\bar{P}_{\text{trx}} = 908 / 20 = 45.4\text{ W}$ and $\bar{B}_{\text{trx}} = 8{,}000 / 20 = 400\text{ Gbps}$, giving an **energy per bit** (specific power consumption, lower is better) of $e_{\text{bit}} = \Delta E / \Delta D = \bar{P}_{\text{trx}} / \bar{B}_{\text{trx}} = 45.4 / 400 = 0.1135\text{ W/Gbps}$ (note $1\text{ W/Gbps} = 1\text{ nJ/bit}$; we stick with `W/Gbps`).
   - **Co-existing lightpaths over an evaluation window $[t_0, t_1]$:** Because multiple lightpaths co-exist, arrive, and depart asynchronously in continuous virtual time, we integrate the live network state over piecewise-constant inter-event intervals strictly clipped to $[t_0, t_1]$ (so lightpaths provisioned before $t_0$ that remain active after $t_0$ are included during $[t_0, \min(t_{\text{end}}, t_1)]$, and lightpaths still active at $t_1$ are clipped at $t_1$).

   At any virtual time $t$, let $A(t)$ denote the set of currently active lightpaths:
   $$N_{\text{plugs}}(t) = \sum_{i \in A(t)} N_{\text{plugs}, i}, \qquad P_{\text{trx}}(t) = \sum_{i \in A(t)} P_{\text{LP}, i}, \qquad B_{\text{trx}}(t) = \sum_{i \in A(t)} b_i$$
   Partitioning $[t_0, t_1]$ at every provision/teardown event inside the window into $M$ sub-intervals $[\tau_{r-1}, \tau_r]$ of duration $\Delta t_r = \tau_r - \tau_{r-1}$ ($r = 1, \dots, M$, with $t_0 = \tau_0 < \tau_1 < \dots < \tau_M = t_1$ and window length $W = t_1 - t_0 = \sum_{r=1}^{M} \Delta t_r$):
   $$E_{\text{trx}} = \int_{t_0}^{t_1} P_{\text{trx}}(t)\,dt = \sum_{r=1}^{M} P_{\text{trx}, r} \cdot \Delta t_r, \qquad D_{\text{tx}} = \int_{t_0}^{t_1} B_{\text{trx}}(t)\,dt = \sum_{r=1}^{M} B_{\text{trx}, r} \cdot \Delta t_r$$
   $$\bar{P}_{\text{trx}} = \frac{E_{\text{trx}}}{W}, \qquad \bar{B}_{\text{trx}} = \frac{D_{\text{tx}}}{W}, \qquad \bar{N}_{\text{plugs}} = \frac{1}{W}\sum_{r=1}^{M} N_{\text{plugs}, r} \cdot \Delta t_r$$
   $$e_{\text{bit}} = \frac{E_{\text{trx}}}{D_{\text{tx}}} = \frac{\bar{P}_{\text{trx}}}{\bar{B}_{\text{trx}}} \quad (D_{\text{tx}} > 0)$$
   $$P_{\text{trx, peak}} = \max_{1 \le r \le M} P_{\text{trx}, r}, \qquad N_{\text{plugs, peak}} = \max_{1 \le r \le M} N_{\text{plugs}, r}$$

   **Parameters:**
   - $A(t)$: set of active lightpaths at virtual time $t$.
   - $b_i$: delivered bit-rate (in $\text{Gbps}$) of active lightpath $i$ ($b_i = \sum_{j=1}^{n_{c,i}} b_{i,j}$, equal to the provisioned request bit-rate in both base and fallback cases).
   - $N_{\text{plugs}}(t)$, $P_{\text{trx}}(t)$, $B_{\text{trx}}(t)$: instantaneous active pluggable count, total active transceiver power (in $\text{W}$), and total active network throughput (in $\text{Gbps}$) at virtual time $t$.
   - $[t_0, t_1]$ and $W = t_1 - t_0$: start time, end time, and total virtual-time duration (in $\text{s}$) of the measurement window (`[0, t_0]` for the transient summary; `[t_0, t_1]` for intermediate and final steady-state Erlang results).
   - $M$, $[\tau_{r-1}, \tau_r]$, $\Delta t_r$: number of inter-event sub-intervals in $[t_0, t_1]$, the $r$-th sub-interval boundaries, and its duration $\Delta t_r = \tau_r - \tau_{r-1}$ (in $\text{s}$), during which active state $(N_{\text{plugs}, r}, P_{\text{trx}, r}, B_{\text{trx}, r})$ is constant.
   - $E_{\text{trx}}$: total electrical energy consumed by active transceivers over $[t_0, t_1]$ (in $\text{J} = \text{W}\cdot\text{s}$).
   - $D_{\text{tx}}$: total data volume transmitted over $[t_0, t_1]$ (in $\text{Gbit}$).
   - $\bar{P}_{\text{trx}}$, $\bar{B}_{\text{trx}}$, $\bar{N}_{\text{plugs}}$: time-averaged active transceiver power (in $\text{W}$), time-averaged active throughput (in $\text{Gbps}$), and time-averaged active pluggable count over $[t_0, t_1]$.
   - $e_{\text{bit}}$: energy per bit / specific power consumption (in $\text{W/Gbps}$, equivalent to $\text{nJ/bit}$; lower is better).
   - $P_{\text{trx, peak}}$, $N_{\text{plugs, peak}}$: peak simultaneous transceiver power (in $\text{W}$) and peak simultaneous active pluggables observed during $[t_0, t_1]$.

3. ***Spectrum Resource Metrics Alongside Power — Base & Fallback Cases***:

   For an active lightpath $i$ with $n_{c,i}$ optical sub-channels, the total occupied FSUs summed across all traversed fiber links is:
   $$u_i = \sum_{j=1}^{n_{c,i}} s_{i,j} \cdot h_{i,j}$$
   *(In the **base** case $n_{c,i} = 1$, this reduces to $u_i = s_i \cdot h_i$; in the **fallback** case $n_{c,i} \ge 1$, it sums across all split sub-paths even when sub-paths have different hop counts.)*

   At virtual time $t$, total occupied FSUs across the network and its exact time average over $[t_0, t_1]$ are:
   $$U(t) = \sum_{i \in A(t)} u_i, \qquad \bar{U} = \frac{1}{W}\int_{t_0}^{t_1} U(t)\,dt = \frac{1}{W}\sum_{r=1}^{M} U_r \cdot \Delta t_r$$
   Dividing by total network FSU capacity gives time-averaged FSU occupancy ($\bar{\rho}_{\text{FSU}}$), and normalizing by time-averaged active throughput gives occupied FSUs per delivered Gbps ($u_{\text{Gbps}}$, lower is better):
   $$\bar{\rho}_{\text{FSU}} = \frac{\bar{U}}{F_{\text{total}}} \times 100\%, \qquad F_{\text{total}} = L_{\text{fibers}} \cdot S = 82 \cdot 384 = 31{,}488$$
   $$u_{\text{Gbps}} = \frac{\bar{U}}{\bar{B}_{\text{trx}}} = \frac{\sum_{r=1}^{M} U_r \cdot \Delta t_r}{D_{\text{tx}}} \quad (D_{\text{tx}} > 0)$$
   For example, over $h = 3$ hops, a **base** `400G` lightpath (`400G-E-65`, $n_c = 1$, $s = 6$ FSUs/hop, $u = 18$) gives $u_{\text{Gbps}} = 18 / 400 = 0.045\text{ FSUs/Gbps}$, whereas a **base** `100G` lightpath (`100G-O-31.5`, $n_c = 1$, $s = 3$ FSUs/hop, $u = 9$) or a **fallback** $400\text{G} \to 2 \times 200\text{G}$ lightpath (`200G-E-60`, $n_c = 2$, $s = 6$ FSUs/hop each, $u = 36$) gives $u_{\text{Gbps}} = 9 / 100 = 36 / 400 = 0.090\text{ FSUs/Gbps}$ ($2\times$ higher spectrum consumption per delivered Gbps).

   **Parameters:**
   - $s_{i,j}$ (or $s_i$ when $n_{c,i} = 1$): number of contiguous FSUs per hop allocated to sub-channel $j$ of lightpath $i$ ($s \in \{3, 6\}$ for `FS_Ciena_QDD-ZRP-400G`).
   - $h_{i,j}$ (or $h_i$ when $n_{c,i} = 1$): number of fiber hops traversed by sub-channel $j$ of lightpath $i$.
   - $u_i$: total occupied FSUs consumed by lightpath $i$ summed across all of its sub-channels and traversed fiber links.
   - $U(t)$, $U_r$, $\bar{U}$: instantaneous occupied FSUs across the network at time $t$, constant value on sub-interval $r$, and time-averaged occupied FSUs over $[t_0, t_1]$.
   - $L_{\text{fibers}} = 82$: total `optical-line` fibers in the COST 266 topology ($41$ bundles $\times\, 2$ parallel fibers).
   - $S = 384$: C-band FSUs per fiber (at $12.5\text{ GHz}$ per FSU).
   - $F_{\text{total}} = 31{,}488$: total network FSU capacity across all fibers.
   - $\bar{\rho}_{\text{FSU}}$: time-averaged network-wide FSU occupancy percentage ($0\% \le \bar{\rho}_{\text{FSU}} \le 100\%$).
   - $u_{\text{Gbps}}$: occupied FSUs per delivered Gbps (in $\text{FSUs/Gbps}$; lower is better).

   **Example Simulation Output (`100G`, `load = 2250` Erlangs):**

   Intermediate checkpoint log (every `1000` steady-state requests) and final per-Erlang JSON record extended with the physical resource, power, and spectrum metrics above:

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
