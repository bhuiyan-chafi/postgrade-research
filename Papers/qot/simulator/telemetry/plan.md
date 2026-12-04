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

1. How much spectral capacity is consumed at this moment, which in other word is the live network load
2. Number of lightpaths are provisioned, teared down and failed/blocked
3. Number of links that full

## Data

We are going to collect several data. Before knowing the calculations, let us check [simulation-plan](../sim_orchestrator/plan.md) to understand how the simulation is happening. Then we have to understand the main logic of the algorithm, which is specified in [algorithm-plan](../plan.md).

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
