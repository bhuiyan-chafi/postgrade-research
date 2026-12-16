import os
import sys
# fixed terminal device
terminal_device = "FS_Ciena_QDD-ZRP-400G"
# all the terminal devices (packet optical switch/edge or core switch)
nodes = [
    "amsterdam",
    "belgrade",
    "berlin",
    "bilbao",
    "bordeaux",
    "bratislava",
    "brussels",
    "bucharest",
    "budapest",
    "frankfurt",
    "geneva",
    "hamburg",
    "lisbon",
    "ljubljana",
    "london",
    "madrid",
    "marseille",
    "milan",
    "paris",
    "porto",
    "poznan",
    "prague",
    "sines",
    "sofia",
    "thessaloniki",
    "vienna",
    "zagreb",
]
# most busy nodes
busy_nodes = [
    "amsterdam",
    "frankfurt",
    "geneva",
    "hamburg",
    "london",
    "madrid",
    "marseille",
    "milan",
    "paris",
    "poznan",
    "prague",
    "vienna",
]
# the granularity of bit-rates
bit_rates = [100, 200, 400]
bit_rate_percentage = {
    "100": 20,
    "200": 20,
    "400": 60
}
# the simulator script will set this load across and then start simulation
transient_phase_duration = 120  # seconds
initial_holding_time = 60  # seconds
ci_threshold = 0.05  # 5% relative CI threshold
z = 1.96       # 95% confidence level
# because we have 2x parallel links
erlangs = [1500, 1300, 1100, 900, 700, 500]
