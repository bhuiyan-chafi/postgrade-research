# About

This document details the simulation plan.

## Idea

We are going to collect:

1. Modern ZR and ZR+ transceivers have higher bitrate capacities using reduced number of Frequency Slot Units (FSUs).
2. For example a Nokia QSFP-DD-400ZR+ transceiver requires 3, 6, and 6 FSUs for 100G, 200G and 400G transmissions.
3. This indicates that, with higher bandwidth we can use advanced modulation formats, such as: 8, 16, 32 and 64 QAM.
4. But they are not feasible for transmissions like 100G because of less wider channels. If the channels bandwidth is lower, having too many constellation point in within that width creates noises and corrupts data.
5. In this research we are going to investigate two theories:
    - what happens when we provision exact bandwidth channels for requested bitrates  with required FSUs. For example: 100 -> 3, 200 -> 6, and 400 -> 6.
    - on the other hand what happens if we provision 100->3, and for both 200, 400->6?
    - what happens if we keep some channels active (big pipes with highest bitrate) even if they are not transmitting for future requests?
6. We are going to take notes of path blocking probabilities, average execution time of a fixed erlang load, total power consumed, and memory consumption for caching (in other test cases).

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

But most of the time were consumed by `Rebuilding & redesigning the GNPy network every call`, `Full deepcopy of equipment config per request and per mode`. To solve this, we are caching (`_DESIGNED_NETWORK_CACHE`, `_EQUIPMENT_CACHE`) them so that the next identical request can access the results in $\mathcal{O(1)}$ time. We also built the `_QOT_COMB_CACHE`, which creates two different combs for `32Gbaud` and `60.5Gbaud`. Since every request creates a comb based on its baud-rate, the same comb is generated multiple times. In our simulation we only have two different baud-rates and creating a cache on top of that reduced the `QoT`execution time to ~2ms or even less.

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

1. The request then goes to @routes.py#171 and in @routes.py#193 we start the path computation.

2. We are going to revise the path-computation and QoT phase. To start with the path computation, we will not perform fixed `hop` path computation. Instead we will start with the shortest hop+1 and then increase number of hops based on QoT only for the requested bitrate not fallback. For example in `shortest_node_path` we are computing the shortest path. The following steps will remain the same, but the execution will add an intermediate step. For example we requested a channel from london->milan with 400G. We found a path within shortest hop, parallel, etc. but the path doesn't have enough spectrum to propagate the channel. If the blocking reason is spectrum what do we do now, we fallback to a lower bitrate and try to find if we split it into two different paths using less slots. We can keep that but before that, we can:
    - start a loop with (src, dst, bitrate)
    - increase hop->h+1 and calculate the paths, apply random-fit from the candidates and avoid parallel
    - run QoT only for that requested bitrate not lower, not higher
    - if it passes then we don't fallback, instead we choose that path and propagate the channel

    The loop will exit only in two cases:
    - a path is found with requested bitrate -> enough slots to propagate the channel
    - a path that failed in QoT phase
    But we have to perform one warm QoT run for the first candidate just to check if the QoT passes for the new hop path. Otherwise we will keep incrementing the hops for not finding enough spectrum when the QoT is already dead.

    If the loop exits without any success then we use the fallback or the existing procedure.

    Yes, also in this case we can have the combinatorial explosion if we have 100G request and we run a loop. To avoid this case, we will put a filter before the loop to run it only for requests more than 100G. Because recent surveys by GÉANT reveals that 400G has become the new standard and most of the transceivers are replaced by the providers.

    A test can be executed using .... and details can be matched from ......

3. Following the path computation we reach @helpers.py#635 where we have to perform QoT now. To perform the QoT we need the `transceiver` model, but we have removed them from the database and decided to use it manually from the @parameters.py#4. At this point check `@parameters.py#4` where it is specified how can we retrieve the `transceiver` model. We are assuming all the transceivers are same in this topology.
4. The QoT evaluation workflow right now is correct and no changes required, except some changes because we modified the workflow. We have to check what is broken and then fix them.
5. Once the QoT is done we know the following information: starting index, FSUs, bandwidth, central frequently and number of transceivers required for this provision. These results are present in `@helpers.py#546`.
6. At this point lets imagine a scenario where the QoT result is like this: (london, milan, 400G). It can have several QoT results based on the GSNR calculation and transceiver capabilities. For example:

    - 1x transceiver with 75GHz minimum spacing and 6 FSUs
    - 2x transceiver with 75GHz minimum spacing and 6 FSUs each. In this case we have to provision two lightpaths. And this includes another path computation or at least spectrum check (because we already have the path computed with bottleneck slots).
    - 4x transceivers with 37.5GHz and 3 FSUs each, which requires 4 lightpaths
7. This multipath propagation can be handled in so many ways, isnt it? If we have 1x transceivers then we are good to go, but if we have multiple transceivers then we have the following choices:
    - same ROADM links
    - same ROADMs but different links (parallel paths)
    - different ROADM links
    - also there could be a combination. For example if we need to provision 4x paths, we can put {4, (3,1), (2,2)} right? So, we have to find an algorithmic approach that can handle such cases dynamically.

    ***Final Approach: `Greedy fill by tier`, we will try same roadm links first, then parallel links then different roadms. The QoT will be then run with different parameters on individual paths. We are also using same operational mode for all the paths, because a lower bitrate operational mode becomes feasible only when higher ones are failed. So, there will be no scenarios where we can mix higher-lower together.***.
8. ***QoT[not considered in this simulation]***: this is an important point that touches every scenario. We are exposing the workflow here but this is one of the core features. If we see the QoT logs:

    ```bash
    Mode [200G-ZR+-DP-QPSK-OFEC] Path[1/4]: starting_index=12, starting_freq=191.4500 THz, central_freq=191.4875 THz, GSNR=20.20 dB, Required=16.00 dB, feasible=True
    Mode [200G-ZR+-DP-QPSK-OFEC] Path[2/4]: starting_index=18, starting_freq=191.5250 THz, central_freq=191.5625 THz, GSNR=20.20 dB, Required=16.00 dB, feasible=True
    Mode [200G-ZR+-DP-QPSK-OFEC] Path[3/4]: starting_index=24, starting_freq=191.6000 THz, central_freq=191.6375 THz, GSNR=20.20 dB, Required=16.00 dB, feasible=True
    Mode [200G-ZR+-DP-QPSK-OFEC] Path[4/4]: starting_index=30, starting_freq=191.6750 THz, central_freq=191.7125 THz, GSNR=20.20 dB, Required=16.00 dB, feasible=True
    ```

    It is clear that the algorithm right now successfully computes the starting frequency and the central frequency. But one thing is missing at this point, the `create_arbitary_spectral_info()` function in GNPy accepts array but it assumes that from `src->dst` we have the same number of channels. For example: to reach from A->D we have 2 intermediate nodes B, C. Since these are ROADMs, they have non-uniform number of channels propagating through their degrees. A->B can have 3 channels, B->C can have 4, C->D can have 10. But GNPy assumes that A->D we have 3, which is uniform. Right now in our test `london->milan` we are propagating same number of channels which puts uniform channels in each fiber. But with actual simulation this will result into non-uniform cases. This should affect each channels `GSNR`, which right now in our logs we can see uniform. According to my knowledge GNPy does not provide this per link channel evaluation, but we have to create a helper function in [qot_engine](../app/qot_engine.py) and implement this. One thing I don't understand is that, why GNPy did't provide this? Is the GSNR variation very low that it doesn't matter at all?

   ***This will be another study, and in this one we are not going with this.***

    -----

    ***So, what are we adopting for this simulation? [considered in this simulation]***

    - we will provide GNPy our starting index only. Using that starting index GNPy will create the full band comb as per current requests bandwidth, compute the central frequency and perform an end to end GSNR calculation.
    - Since we are not considering per link affects and reverse affects, multi transceiver connections will also result to the same GSNR calculation and that is fine.

    ***What happens if no operational mode is feasible for this transmission***?
    - we should refuse this connection and consider the blocking as `path` blocking not `spectrum`.
9. At this point we have the exact information to propagate our channel. We know how many channels we need for our bitrate request, which path we are taking and how many of them. Now its the time to allocate the slots from the path links. Once we acquire the slots, the lightpath request must be stored with its single/multiple child paths in the database. Following that we must update our `link_hash_map`.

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
[10000/100000] successful_requests=4945, blocked_requests_path=5000, blocked_requests_spectrum=55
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
