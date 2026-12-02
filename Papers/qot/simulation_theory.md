# About

The document discusses the ideas behind the simulation based on our research plan 1 (discussed in `teraflow-sdn` folder).

## Parameters

The information above is just the essentials, but there are other significant attributes to be considered. For example margins, roll-off factors, etc. We will consider them at the time of simulation. The rest of the physical attributes are:

- the operation band will be C-BAND only for the simulation
- transitional phase will be variable and chosen by the simulation script from [0, 50, 75, 90]
- request rates will be randomly distributed from [100, 150, 200, 400, 800]
- 25% requests @100, 150 Gbps
- 50% @200, 400 Gbps
- 25%

## General Structure

The topology will be created using a simple python script (flask app & postgres db). We will put 16 line ports in each transponders with the same capabilities. There will be 3x connection between two ROADMs (OMS) and 16x ports in each SRG blocks(OCH). As we decided to use C-BAND only, we will consider `4.8THz` of spectrum within the whole band. The frequency range will be `191.35 THz to 196.10 THz`, and the total spectrum will be divided into `384 FSU @12.5GHz`. The transition phase is practically the percentage of FSUs occupied before the simulation starts.

## Test Cases

1. ***Test Case 1:*** when a request is submitted, we will check the bitrate and then evaluate the QoT. From the results we will choose the operational mode that fits the bitrate. For example if the resulting operational mode is 4 for a 200Gbps connection we will choose that.
2. ***Test Case 2:*** instead of choosing a single transceiver with more FSUs, we will check if we can reduce FSU consumption. This may involve consuming more transceivers.

Our intention is to see the trade-offs.

## Figures

The figures will represent simulation results based on different scenarios, such as:

### Figure 1 (a)

In figure 1(a) we will put `transitional-phases` on X->Axis and `Blocked Requests` on Y->Axis. The simulation will show the blocking probability choosing `test case 1` at different transitional phases. We will have different colored curves based on different transition phase (0%, 50%, 75%, 90%).

![figure-1-a](./figures/figure1a.jpeg)
***N.B: the image is AI generated***

### Figure 1 (b)

In figure 1(b) we will put `transitional-phases` on X->Axis and `Blocked Requests` on Y->Axis. The simulation will show how many requests get blocked choosing `test case b` at different transitional phases. We will have different colored curves based on different transition phase (0%, 50%, 75%, 90%).

### Figure 2(a)

In figure 2(a) we will put `Spectrum Consumption` on Y->Axis and `test cases` on X->Axis. The simulation will start from 0% spectral occupancy and we will see the average FSU consumed by each test cases. The average will be taken by sending 1000, 2500, 5000, 7500 and 10000 requests. From the sent requests some will be blocked and no FSU will be consumed, so we will consider the connections that will succeed.

![figure-1-a](./figures/figure2b.jpeg)
***N.B: the image is AI generated***

### Figure 2(b)

In figure 2(b) we will put `CAPEX` on Y->Axis and `test cases` on X->Axis. The simulation will start from 0% spectral occupancy and we will see the average transceiver consumed by each test cases. The average will be taken by sending 1000, 2500, 5000, 7500 and 10000 requests. From the sent requests some will be blocked and no transceiver will be acquired, so we will consider the connections that will succeed.
