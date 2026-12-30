import os
import sys
# fixed terminal device
terminal_device = "FS_Ciena_QDD-ZRP-400G"
# all the terminal devices (packet optical switch/edge or core switch)
nodes = [
    "amsterdam",
    "athens",
    "barcelona",
    "belgrade",
    "berlin",
    "bordeaux",
    "brussels",
    "budapest",
    "copenhagen",
    "dublin",
    "frankfurt",
    "glasgow",
    "hamburg",
    "london",
    "lyon",
    "madrid",
    "milan",
    "munich",
    "oslo",
    "paris",
    "prague",
    "rome",
    "stockholm",
    "strasbourg",
    "vienna",
    "warsaw",
    "zagreb",
    "zurich",
]
# the granularity of bit-rates
bit_rates = [100, 200, 400]
bit_rate_percentage = {
    "100": 50,
    "200": 50,
    "400": 0
}
# the simulator script will set this load across and then start simulation
max_requests = 1000000
transient_phase_duration = 120  # seconds
initial_holding_time = 60  # seconds
ci_threshold = 0.05  # 5% relative CI threshold
z = 1.96       # 95% confidence level
# 4x load with 2x parallel link following ICTON paper
erlangs = [1500, 1300, 1100, 900, 700, 500]

# GMRSA dynamic virtual-pipe & adaptive idle hold-off configuration
grooming_pipe_capacities = [400]
enable_multi_hop = True
enable_hybrid_stitching = True
hold_off_mode = "adaptive"  # "none" | "fixed" | "adaptive"
idle_hold_off = 10  # fixed timeout / initial seed before 2nd arrival (0.167 H, virtual seconds)
cold_pair_threshold = initial_holding_time / 2  # Little's Law threshold T_cold = H/2 = 30.0 s

# Common Random Numbers (CRN) seed shared across Base, Fallback & GMRSA
random_seed = 42

# Traffic distribution profile: "uniform" (all weights = 1.0) | "gravity" (COST 266 metro population weights)
traffic_profile = "uniform"

# Metropolitan area population weights (millions) for the 28 COST 266 BT cities (Eurostat FUA / national stats)
node_weights = {
    "london": 14.3,
    "paris": 12.4,
    "madrid": 6.8,
    "barcelona": 5.5,
    "berlin": 5.3,
    "milan": 5.0,
    "rome": 4.3,
    "athens": 3.6,
    "hamburg": 3.3,
    "warsaw": 3.1,
    "budapest": 3.0,
    "amsterdam": 2.9,
    "munich": 2.9,
    "vienna": 2.9,
    "frankfurt": 2.7,
    "brussels": 2.5,
    "stockholm": 2.4,
    "lyon": 2.3,
    "prague": 2.2,
    "copenhagen": 2.1,
    "dublin": 2.1,
    "glasgow": 1.8,
    "belgrade": 1.7,
    "zurich": 1.6,
    "oslo": 1.5,
    "bordeaux": 1.4,
    "zagreb": 1.1,
    "strasbourg": 0.9,
}
