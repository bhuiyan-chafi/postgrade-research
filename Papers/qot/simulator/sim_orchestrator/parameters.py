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
    "100": 25,
    "200": 25,
    "400": 65
}
# the simulator script will set this load across and then start simulation
transient_phase_duration = 120  # seconds
initial_holding_time = 60  # seconds
ci_threshold = 0.1  # 10% relative CI threshold
z = 1.96       # 95% confidence level
# because we have 3x parallel links, following the icton paper
erlangs = [2250, 1950, 1650, 1350, 1050, 750]
