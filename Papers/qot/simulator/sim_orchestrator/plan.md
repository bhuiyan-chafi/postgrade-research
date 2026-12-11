# About

This document details the simulation plan.

## Script

The `simulation.py` will be executed to start the simulation for a specific test case. I want to run the simulation with this command:

```bash
python simulator.py --network-load=50 --test-case=economic
```

## Simulation Workflow

Once the script is executed it should check the current parameters in [parameters.py](parameters.py).

### Initial load

The first task is to set the `initial_load` to what I specified. For example if the specified load is "50" this means we have block 50% of spectral capacity. And we have to receive this value from the terminal and set the variable in @simulator/sim_orchestrator/parameters.py.

- Once the variable is set then we have to call the method `set_network_load()` (create in @simulator/sim_orchestrator/helpers.py) in @simulator/sim_orchestrator/helpers.py and check all the links with type that matches @enums.py:line_link_types.
- Then we have to check the number of slots available per link. That information is available in @enums.py:slots. And the `bitmap` value in the db per link is the numerical value to that bitmap. How the bitmap is generated, you can see in @simulator/app/helpers.py:369. Then we have to make `initial_load`% (round of the percentage gives fractional value) slots per link marked as 0 and update the bitmap value in DB. But this will leave the graph with old values. So, a nice solution would be defining a method in @simulator/app/helpers.py as `update_graph_from_db()` where we can get the latest results from DB and update the current cache graph. This modularity will help us to make and API call anytime to update the local cache. Create the API in simulator/app/routes.py.
- for the spectrum blocking we will apply first-fit policy. For example initial_load=50, so we will block first 50% (384*0.5)slots in each link.
- we are not counting the add-drop links. Why? Think in this way, if we don't have spectrum to use it doesn't matter even if we have available transceivers to use. So, we can leave the add-drop links.
- each simulation will start fresh or the at the end of the simulation everything will be reset. We don't have to manually reset anything at the beginning.

### Generating request

Now we have to generate request/traffic right? Traffic follows poisson arrival, so we will implement that using a virtual discrete-event clock (with a min-heap, no real `sleep` so the simulation finishes as fast as possible). The total number of requests per erlang run will be sent according to @simulator/sim_orchestrator/parameters.py:number_of_requests. The rest of the parameters will follow:

1. ***Source and Destination***

    Choose distinct `src` and `dst` randomly from @simulator/sim_orchestrator/parameters.py:nodes.

2. ***Bit-rates***

    Bit-rates will be dynamic and follow the values and percentage from @simulator/sim_orchestrator/parameters.py:bit_rates, bit_rate_percentage.

3. ***Holding Time***

    Each connection will be alive for a markovian exponential duration `expovariate(1 / holding_time)` using @simulator/sim_orchestrator/parameters.py:holding_time and then automatically teared down once the virtual clock passes its departure time.

4. ***Network Load***

    I think we should go for multiple erlangs. For example we should simulate for each erlangs specified in [parameters.py](parameters.py). For each erlang value, the arrival rate is `arrival_rate = erlang / holding_time` and inter-arrival time follows `expovariate(arrival_rate)`. Once we finish for one item in the erlang set, we log a minimal summary for that erlang (current erlang, provisioned requests, and failed/blocked requests), `TRUNCATE` `media_channels` (`CASCADE`), reset the network back to the initial state (`initial_load`% blocked on line links and graph cache refreshed), and then start for the next erlang item.

5. ***QoT Cache***

    Right now in [qot.py](../app/qot.py), `quality_of_transmission()` uses full-load planning (static 50 GHz reference comb from `eqpt_config.json`). That means for the same `(node_path, bit_rate, trx_model)`, GNPy always returns the exact same `GSNR`, `selected_mode`, `m_slots`, and `required_transceivers`. Why run GNPy from scratch 10M times when we only have 18 terminal nodes (`18 * 17 = 306` pairs) and 3 bit-rates (`306 * 3 = 918` combinations, or around 1500-2000 unique node paths with `shortest_hops + 1`)?

    So, we will keep an in-memory dictionary `QOT_CACHE` in [qot.py](../app/qot.py):

    - when a request selects a `node_path`, check if `(tuple(node_path), bit_rate, trx_model)` exists in `QOT_CACHE`
    - if not found, run GNPy normally, store the result in `QOT_CACHE`, and return it
    - if found, return a copy from `QOT_CACHE` directly while `compute_path()` and `spectrum_assignment()` still run dynamically on every request against live bitmaps and ports

Now for request handling we have two API calls: `/api/provision` and `/api/teardown` in [routes.py](../app/routes.py).

For provisioning (`/api/provision` in [routes.py](../app/routes.py)):

- most of the flow is already coded, except in [helpers.py](../app/helpers.py) (`select_additional_paths()`) we have to block/fail the request when fewer than `required_transceivers` parallel paths are available instead of provisioning partial paths.
- if a request fails (no path, QoT infeasible, not enough parallel transceivers, or no contiguous spectrum), store a record in `media_channels` with `status = 'failed'` and `slots = 0, bandwidth = 0` (update the check constraints in [01_schema.sql](../sql/01_schema.sql) to `>= 0` so failed requests are allowed).

For teardown (`/api/teardown` in [routes.py](../app/routes.py)), send the lightpath `uuid` and perform:

- mark the lightpath in `media_channels` as `status = 'inactive'` (so GUI stats reflect active, inactive, and failed counts during the erlang run).
- release the acquired `slot_mask` across all paths associated with that `channel_id` in `channel_paths` (defined in [01_schema.sql](../sql/01_schema.sql)) and update `links.bitmap` in DB.
- update `TOPOLOGY_GRAPH` in memory as well because we are releasing slots in line links and add-drop transceivers. Since we don't have the `status` field in DB, recalculate available slots per link and set `status` (`free`, `used`, `full`) appropriately.

### Simulation Output

For each simulation run we generate a single text file in `sim_orchestrator/results/<test_case>_load_<initial_load>.txt` containing sequential blocks for each erlang in `erlangs`:

```text
============================================================
STARTING SIM: BITRATE=Dynamic | ERLANG=450
============================================================

{
    "bitrate": "Dynamic",
    "load": 450,
    "successful_requests": 701,
    "blocked_requests": 299
}
```

The revisions are carried out here in [this plan](./revisions.md).
