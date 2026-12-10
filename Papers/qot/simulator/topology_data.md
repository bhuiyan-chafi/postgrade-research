# About

***The topological information here is outdated. Find the new [version here](./sql/geant_links_and_distances.md).

This document contains NODES (ROADMs and Packet-Optical Switch (POS)) of GEANT topology. However, we didn't consider all the nodes available in the GEANT topology-we kept one node (1 RODAM and 1 POS) per country.

## SQL files

1. the schemas are defined in [schema.sql](/simulator/sql/01_schema.sql)
2. the data are defined in [data.sql](/simulator/sql/02_data.sql)

## Nodes

|Source|Destination|Distance (in km)
|---|---|---
|Amsterdam|Frankfurt|672
|London|Paris|626
|Paris|Brussels|524
|Amsterdam|London|476
|Frankfurt|Geneva|831
|Geneva|Paris|788
|Frankfurt|Prague|668
|Geneva|Milan|714
|Milan|Vienna|1080
|Prague|Vienna|451
|Poznan|Prague|748
|Bratislava|Budapest|249
|Bratislava|Vienna|111
|Budapest|Zagreb|456
|Ljubljana|Milan|678
|Ljubljana|Zagreb|197
|Belgrade|Sofia|458
|Belgrade|Zagreb|546
|Sofia|Thessaloniki|512
|Bucharest|Sofia|611

## Ports / WSS

For the Packet-Optical Switches we will consider 48 pluggable and each ROADM will have two DEGs (which means 2 WSS per DEG). We are not considering the CTPs within the ROADMs.

## Links

From each POS to ROADM (pos-amsterdam -> amsterdam) there will be 48 links (even though they are uni-directional, we consider them bi-directional), and among ROADM-ROADM (amsterdam -> frankfurt) only 2.

## Node details in `devices` table

1. We will name the POSs as "pos-city_name", for example pos-amsterdam.
2. ROADMs will be named after their city name only, such as "amsterdam".
3. POS type will be "transceiver"
4. ROADM type will be "optical-roadm"
5. In total we will have two devices per city

## Node endpoints in `device_endpoints` table

1. POS will have 48 egress (line-ports) ports named as egress-1......48 and type as "egress"
2. ROADMs will have two types of ports. They will have 48 ports in the add-drop side (considering openconfig model) ingress-1.....48 with type "ingress" and egress-1..2 with type "egress" on the multiplex (line or egress) side.

## Link details in `links` table

- uuids as you prefer I don't really
- names should be in "node-name_endpoint-name:node-name_endpoint_name" for example: pos-amsterdam_egress-1:amsterdam_ingress-1.
- POS->ROADM link type will be "add-drop", distance will be 0 and "ROADM->ROADM" link type will be "optical-line"
- bitmap integer value remains "39402006196394479212279040100143613805079739270465446667948293404245721771497210611414266254884915640806627990306815"
- so all the pos devices will have 48 parallel links connected to their ROADMs and the ROADMs will be connected using 2x links between other ROADM nodes. The details are present in the upper section (##NODES).
- the distance mentioned in section ##NODES will be used between ROADM nodes only.
