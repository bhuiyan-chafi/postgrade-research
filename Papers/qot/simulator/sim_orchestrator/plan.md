# About

This document details the simulation plan.

## Idea

We are going to collect:

1. Modern ZR and ZR+ transceivers have higher bitrate capacities using reduced number of Frequency Slot Units (FSUs).
2. For example a `FS_Ciena_QDD-ZRP-400G` transceiver requires 3, 3/6, and 6 FSUs for 100G, 200G and 400G transmissions.
3. This indicates that, with higher bandwidth we can use advanced modulation formats, such as: 8, 16, 32 and 64 QAM.
4. But they are not feasible for transmissions like 100G because of less bandwidth. If the channels bandwidth is lower, having too many constellation point within that width creates noises and corrupts data.
5. In this research we are going to investigate two theories:
    - what happens when we provision exact bandwidth channels for requested bitrates  with required FSUs. For example: 100 -> 3, 200 -> 3 (we are not considering the 200G-65GBaud mode), and 400 -> 6.
    - on the other hand what happens if we provision 100, 200->3, and 400->6? What happens if we keep some channels active (big pipes with highest bitrate) even if they are not transmitting for future requests?
6. We are going to take notes of path blocking probabilities, total power consumed, and memory consumption for caching (in other test cases).

***Maybe other ideas will pop-up during the research***

## Topology Design

The topology will contain ROADMs only. Why? In this simulation we are focusing on spectrum efficiency. The path blocking is expected only in terms of spectrum unavailability not physical lackings. So we are going to assume that we have enough number of transponders/transceivers available. But QoT requires a specific model for GSNR calculation. This is why in the simulation parameters we will hard code a fixed model of terminal device.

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

To avoid redundant GNPy computation across repeated requests, we cache [equipment-details](../eqpt_config.json) in `_EQUIPMENT_CACHE` (reducing file reads and deep-copies), device types in `DEVICE_TYPE_CACHE`, and the propagated full-band comb metrics in `_QOT_COMB_CACHE` (keyed by `(trx_type, route_distances, mode_format, starting_index % cand_m_slots)`) so repeated QoT evaluations resolve in $\mathcal{O}(1)$ time while preserving exact per-frequency GSNR. We intentionally removed `_DESIGNED_NETWORK_CACHE` because storing full designed GNPy graphs (~1–1.5 MB/route) scaled to several GB of RAM and slowed down cache-size telemetry; instead, GNPy builds and designs the network on demand only on a `_QOT_COMB_CACHE` miss (at most 5 times per route for 3/6-slot modes) and releases it immediately after propagation.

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
    - then we perform a probe qot on the candidate paths. We will declare a function `probe_qot_on_node_candidates()` in @qot.py or @qot_engine.py (based on the current distribution find a suitable place) and then send all the candidate paths for a initial check. From there we will receive a collection of path that passed the QoT.
        - even here we can reduce the computation. For example all the paths will be sorted based on distance. If we start from the first path and get the first infeasibility at 4th candidate, we can stop immediately because rest of them will be fore sure infeasible. And we check only for the requested bitrate mode.  
        - then we log the passed path candidates sorted by their distances

        ```bash
        [routes.py]: Simulating for london->milan with 200.0Gbps
        [helpers.py]: Total 7 candidate node paths found within 5 hops (sorted by distance):
        [helpers.py]: [1]: london -> paris -> strasbourg -> zurich -> milan | distance=1659.0 km | hops=4
        [helpers.py]: [2]: london -> paris -> lyon -> zurich -> milan | distance=1942.0 km | hops=4
        [helpers.py]: [3]: london -> amsterdam -> brussels -> frankfurt -> munich -> milan | distance=2251.0 km | hops=5
        [helpers.py]: [4]: london -> paris -> brussels -> frankfurt -> munich -> milan | distance=2359.0 km | hops=5
        [helpers.py]: [5]: london -> paris -> strasbourg -> frankfurt -> munich -> milan | distance=2363.0 km | hops=5
        [helpers.py]: [6]: london -> amsterdam -> hamburg -> frankfurt -> munich -> milan | distance=2662.0 km | hops=5
        [helpers.py]: [7]: london -> amsterdam -> hamburg -> berlin -> munich -> milan | distance=2752.0 km | hops=5
        [qot.py]: QoT-feasible node paths for 200G: 7/7
        [qot.py]: [1]: london -> paris -> strasbourg -> zurich -> milan | GSNR=21.57 dB (Req=16.00 dB) | slots=6
        [qot.py]: [2]: london -> paris -> lyon -> zurich -> milan | GSNR=21.04 dB (Req=16.00 dB) | slots=6
        [qot.py]: [3]: london -> amsterdam -> brussels -> frankfurt -> munich -> milan | GSNR=20.33 dB (Req=16.00 dB) | slots=6
        [qot.py]: [4]: london -> paris -> brussels -> frankfurt -> munich -> milan | GSNR=20.18 dB (Req=16.00 dB) | slots=6
        [qot.py]: [5]: london -> paris -> strasbourg -> frankfurt -> munich -> milan | GSNR=20.17 dB (Req=16.00 dB) | slots=6
        [qot.py]: [6]: london -> amsterdam -> hamburg -> frankfurt -> munich -> milan | GSNR=19.74 dB (Req=16.00 dB) | slots=6
        [qot.py]: [7]: london -> amsterdam -> hamburg -> berlin -> munich -> milan | GSNR=19.63 dB (Req=16.00 dB) | slots=6
        ```

    - once we have the feasible path collection sorted by distance, the current flow takes us to the parallel expansion. This is where we are going to bring our new change. We will rename our function from `expand_node_path_to_parallel_paths()` to `expand_node_to_parallel_for_spectrum_check()`, and send each candidate path one by one to that function (saving the feasible mode's required FSUs $k$ along with the probe GSNR results for the candidates).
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
    - If the probe finds no QoT-feasible candidate (for example `london -> milan` at `400G`), or final QoT evaluation fails the GSNR threshold (or no mode matches the requested bitrate), the request is refused immediately with `blocking_reason = "path"`.
8. ***QoT[not considered in this simulation]***: this is an important point that touches every scenario. We are exposing the workflow here but this is one of the core features.

    The algorithm computes the starting frequency and central frequency for the allocated slot block, and `create_arbitary_spectral_info()` in GNPy assumes a uniform channel count from `src->dst`. For example: to reach from A->D we have 2 intermediate nodes B, C. Since these are ROADMs, they have non-uniform number of channels propagating through their degrees. A->B can have 3 channels, B->C can have 4, C->D can have 10. But GNPy assumes uniform loading end-to-end. According to my knowledge GNPy does not provide this per link channel evaluation, so we would have to create a helper function in [qot_engine](../app/qot_engine.py) to implement it. One thing I don't understand is that, why GNPy didn't provide this? Is the GSNR variation very low that it doesn't matter at all?

   ***This will be another study, and in this one we are not going with this.***

    -----

    ***So, what are we adopting for this simulation? [considered in this simulation]***

    - we will provide GNPy our starting index only. Using that starting index GNPy will create the full band comb as per current requests bandwidth, compute the central frequency and perform an end to end GSNR calculation for the single requested lightpath.

    ***What happens if the requested operational mode is not feasible for this transmission***?
    - we refuse this connection immediately (no fallback on `main`) and record the blocking as `path` blocking, not `spectrum`.
9. At this point we have the exact information to propagate our channel on the selected single path. Now it is time to allocate the slots from the path links, store the lightpath in the database, and update our `link_hash_map`.

##### Power Consumption

GNPy not only calculates the E2E GSNR but also consumes the total power consumed for each propagation. Right now these are the calculations we are performing:

```bash
Results: GSNR=18.68 dB (Req=13.10 dB, Margin=+5.58 dB), OSNR=20.04 dB, Trx=4 | CD=27705.3 ps/nm, PMD=1.63 ps, Latency=8.124 ms
```

But in `eqpt_config` we also have the launch power stated per operational-mode based on the transceiver. Right now we are working with `FS_Ciena_QDD-ZRP-400G` that is why ``equalization_offset_db` is only available for this model. Based on this and other equipment power consumption, can we calculate the following for a single request:

- E2E power consumption for establishing the lightpath

#### Algorithm [simulation]

The following command triggers the simulation:

```bash
nohup python sim_orchestrator/simulator.py --output=my_run.txt > /dev/null 2>&1 &
```

1. requests are generated configured in [simulation-parameters](parameters.py)
2. first we run a transient period mentioned in line #58
   - once the transient phase is complete put a result like: total_requests=5000, successful_requests= 4900, blocked_requests_path=50, blocked_requests_spectrum=50
3. after the transient period ends we start counting the blockings: path, spectrum
4. the erlang is defined, arrival rate is computed, ci and z is given and holding time is specified (but its markovian).
5. each erlang will run until we meet the CI threshold, an intermediate result will be displayed after each 1000 requests.****

```text
[1000] successful_requests=715, blocked_requests_path=200, blocked_requests_spectrum=85, blocking_probability=0.285000, ci=0.0982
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
