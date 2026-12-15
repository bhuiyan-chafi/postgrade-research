# About

The document details how live telemetry data will be fetched from the topology.

## Technical Decisions

- PostgreSQL database with LISTEN/NOTIFY and WebSockets
- the web gui remains the same

## Files

1. The [telemetry.py](telemetry.py) will be the main script from where we will orchestrate the flow.
2. [helpers.py](helpers.py) will be the script that holds all the calculation methods
3. create a different `telemetry_routes.py` and bind it together with [main-route](../app/routes.py). I don't want to stuff the main-route file too much. All the routes needed to be created for the live telemetry should be created here.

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

### Global simulation parameters

We are avoiding some parameters storing in the database because for all cases the values will be same. But these parameters are frequently used in several phases during the simulation. In my opinion the base way to keep them available globally is to create a small `key:value` python dict (hash-map) called `simulation_parameter_hash_map`. In that hash map the items will be:

## Algorithms

The algorithm will be explained for 3 different cases. The first case is:

### Base Case

In this case we will take the most straight forward approach. The simulation will start with a command:

```bash
nohup python sim_orchestrator/simulator.py > /dev/null 2>&1 &
```

1. The simulator will randomly generate (src, dst, and bitrate) based on the configuration specified in @parameters.py.
2. It will run for the specific transient phase and then we will start the counting the parameters.

#### Algorithm

The simulator picks up (src, dst and bitrate), e.g: (london, paris, 400) and then:

Consider this is the first request after the simulation starts:

1. It checks the (src, dst) nodes in @parameters.py#36 `busy_nodes`. If both them are present in the list, we consider this request for preservation. But at this stage we have no cache built yet. So we will proceed.
2. The request then goes to @routes.py#171 and in @routes.py#193 we start the path computation.
3. Following the path computation we reach @helpers.py#635 where we have to perform QoT now. To perform the QoT we need the `transceiver` model, but we have removed them from the database and decided to use it manually from the @parameters.py#4. At this point check `@parameters.py#4` where it is specified how can we retrieve the `transceiver` model. We are assuming all the transceivers are same in this topology.
4. The QoT evaluation workflow right now is correct and no changes required, except some changes because we modified the workflow. We have to check what is broken and then fix them.
5. Once the QoT is done we know the following information: starting index, FSUs, bandwidth, central frequently and number of transceivers required for this provision. These results are present in @helpers.py#635.

### Calculations

1. ***Network Load***

    The network loads contents several study. Such as:

    - ***Total Topological Capacity (THz)***: if we count all the links with type that matches @enums.py:line_link_types we have the line links. Each of these links have `min_slot_granularity * slots` bandwidth in Hz. So if we calculate `total_line_links * min_slot_granularity * slots`, we have the complete bandwidth of the topology.
    - ***Consumed Capacity***: is the capacity in THz that has been consumed at present. My first idea was:

    ```python
    initial_capacity = total*(initial_load/100)
    active_media_channel_capacity = number of active media-channels db and their summation of bandwidth (in GHz)
    current_capacity = initial_capacity + active_media_channel_capacity (final should be in THz)
    ```

    But this formula has two flaws:

    1. the total capacity is counted per line link, but `media_channels.bandwidth` is counted once per channel. A channel crossing 3 line links blocks its bandwidth on all 3 links, so the formula undercounts every lightpath by its number of line hops (4-10x too low in our topology).
    2. `initial_load` only lives in the memory of `simulator.py`, so the app cannot see it.

    So, we will calculate it directly from the line link bitmaps. Every `0` bit in a line link bitmap is a blocked slot, whether it came from `initial_load` or from an active lightpath. So:

    ```python
    blocked_slots = sum of 0 bits in the bitmap of every line link (@enums.py:line_link_types)
    consumed_capacity = blocked_slots * min_slot_granularity (final should be in THz)
    consumed_percentage = consumed_capacity / total_topological_capacity * 100
    ```

    This is also the fastest option, because it always reads 40 rows no matter how many lightpaths are active.

    - ***Number of flex-grid slots***: we already know total number of flex slots available through the whole network. How? The number of total `total_line_links * slots` specified in @enums.py is our total number of slots. Also to check the current consumption we are checking each line with their consumed bits. So, in the live telemetry we have to display that.
    - ***Physical Resources***: typically is the number of transceivers we have in total and in use. There are several ways to determine that. But we don't have direct way to determine it from the `device_endpoints` table. But if we check `devices` and filter them with the type `[enums](../app/enums.py):terminal_types` we get the transceivers or transponders (prefer the name transceiver). Then we load the endpoints that belongs to each of these devices. Sending the endpoint uuids in `link` tables will give us the links. From that list we have to take the total number and then filter the ones that are in use. But we don't have a status value there. We have it in the graph but not in the database. So there is another way, if the current bitmap is less than $2^384 - 1$ then we determine its in use.
2. ***Media Channels/Lightpaths***

    Next, we want to display live status of lightpaths that are provisioned, teared down and blocked. The stats are already available in [lightpaths-gui](../gui/src/pages/Lightpaths.tsx). One information we will add with them is the total bitrate in transmission at this moment. For example we will multiply the bitrate of each lightpath with total number. That will give us a bitrate in Gbps but we will present in Tbps.

    Since `media_channels` grows to millions of rows during a simulation, scanning the whole table every second would lag the GUI. Instead, we keep a 1-row counter table (`media_channel_counters`) updated automatically by PostgreSQL statement-level triggers (`INSERT`, `UPDATE`, `DELETE`, `TRUNCATE`), so reading `active`, `inactive`, `failed`, and active bitrate always reads 1 row in `< 1 ms`.

### Live Updates

The DB triggers fire on every provision and teardown, which can be hundreds of times per second during a simulation. To avoid lagging the dashboard, we will throttle the broadcast: collect the notifications and send at most one telemetry update per second over the WebSocket.

### GUI

The telemetry will be displayed in the [gui-dashboard](../gui/src/pages/Dashboard.tsx), right after the first row.

1. For the `Total Topological Capacity (THz)` we have to create another row and then a column.
2. Put `Consumed Capacity` next to `Total Topological Capacity` in the same row. Show the consumed THz as the main value and the `% of total` underneath.
3. create another column next to `Consumed Capacity` as `Flex Slots Status` and display one static value that never changes is the total slots. And then perform the same query that we already have for the consumption but we take the total slots that are in use (marked as 0).
4. A column as `Physical Resources` display total and consumed.
5. A new row with title `Live Statistics of Media Channels` and then 4 columns: active, inactive, blocked and total provisioned bitrate.
