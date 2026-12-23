# About

This document specifies the **COST 266 Basic Topology (BT)** Pan-European optical reference network used in the simulator.

- Reference connectivity: [sql/cost_266_bt_reference_topo.json](sql/cost_266_bt_reference_topo.json)
- Database schema: [sql/01_schema.sql](sql/01_schema.sql)
- Database seed data: [sql/02_data.sql](sql/02_data.sql)

## Summary

- **Nodes (`devices`):** 28 ROADMs (`optical-roadm`, model `default`)
- **Link Bundles:** 41 bidirectional city pairs
- **Parallel Fibers per Bundle:** 3x (`123` `optical-line` links total)
- **Device Endpoints (`device_endpoints`):** `3 × degree(node)` per ROADM (`246` endpoints total)
- **Spectrum per Link:** 384 FSUs @ 12.5 GHz in C-band (`47,232` total FSUs across all line links)

## Links and Distances

Link lengths follow the standard COST 266 fiber distance definition ($1.5 \times d_{\text{GC}}$ for $d_{\text{GC}} < 1000\text{ km}$, $1500\text{ km}$ for $1000 \le d_{\text{GC}} \le 1200\text{ km}$, and $1.25 \times d_{\text{GC}}$ for $d_{\text{GC}} > 1200\text{ km}$).

| Source     | Destination | Distance (km) | Parallel Links |
| ---------- | ----------- | ------------: | -------------: |
| Oslo       | Stockholm   |           623 |             3x |
| Oslo       | Copenhagen  |           722 |             3x |
| Copenhagen | Hamburg     |           437 |             3x |
| Stockholm  | Warsaw      |          1213 |             3x |
| Glasgow    | Dublin      |           462 |             3x |
| Glasgow    | Amsterdam   |          1067 |             3x |
| Dublin     | London      |           690 |             3x |
| London     | Amsterdam   |           540 |             3x |
| London     | Paris       |           514 |             3x |
| Amsterdam  | Hamburg     |           552 |             3x |
| Amsterdam  | Brussels    |           259 |             3x |
| Hamburg    | Berlin      |           381 |             3x |
| Hamburg    | Frankfurt   |           592 |             3x |
| Berlin     | Warsaw      |           775 |             3x |
| Berlin     | Prague      |           420 |             3x |
| Berlin     | Munich      |           757 |             3x |
| Brussels   | Frankfurt   |           474 |             3x |
| Brussels   | Paris       |           393 |             3x |
| Frankfurt  | Strasbourg  |           271 |             3x |
| Frankfurt  | Munich      |           456 |             3x |
| Paris      | Strasbourg  |           600 |             3x |
| Paris      | Bordeaux    |           747 |             3x |
| Paris      | Lyon        |           594 |             3x |
| Bordeaux   | Madrid      |           834 |             3x |
| Madrid     | Barcelona   |           760 |             3x |
| Barcelona  | Lyon        |           796 |             3x |
| Strasbourg | Zurich      |           218 |             3x |
| Zurich     | Lyon        |           507 |             3x |
| Zurich     | Milan       |           327 |             3x |
| Munich     | Milan       |           522 |             3x |
| Munich     | Vienna      |           534 |             3x |
| Prague     | Vienna      |           376 |             3x |
| Prague     | Budapest    |           668 |             3x |
| Warsaw     | Budapest    |           819 |             3x |
| Vienna     | Zagreb      |           400 |             3x |
| Budapest   | Belgrade    |           474 |             3x |
| Zagreb     | Belgrade    |           551 |             3x |
| Zagreb     | Rome        |           783 |             3x |
| Milan      | Rome        |           720 |             3x |
| Rome       | Athens      |          1500 |             3x |
| Belgrade   | Athens      |          1209 |             3x |

## Node Details in `devices` Table

1. Topology contains ROADM devices only (transceiver model is configured in `sim_orchestrator/parameters.py`).
2. ROADMs are named in lowercase after their city name (e.g., `amsterdam`, `berlin`, `zurich`).
3. Device `type` is `optical-roadm` and `model` is `default`.

## Node Endpoints in `device_endpoints` Table

1. Each ROADM has `3 × degree(node)` line ports named `egress-1` .. `egress-N` (1 port per attached fiber).
2. Endpoint `type` is `egress` and `enabled` defaults to `false`.

## Link Details in `links` Table

1. Link names follow `<src-node>_<src-endpoint>:<dst-node>_<dst-endpoint>`, e.g., `oslo_egress-1:stockholm_egress-1`.
2. Each undirected city pair has 3 parallel `optical-line` links with the distance specified in the table above.
3. Initial `bitmap` value is $2^{384} - 1$ (`39402006196394479212279040100143613805079739270465446667948293404245721771497210611414266254884915640806627990306815`), representing 384 free C-band FSUs.
