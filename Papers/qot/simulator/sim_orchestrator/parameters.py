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
