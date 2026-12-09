import os
import sys

# all the terminal devices
nodes = [
    "pos-amsterdam",
    "pos-belgrade",
    "pos-bratislava",
    "pos-brussels",
    "pos-bucharest",
    "pos-budapest",
    "pos-frankfurt",
    "pos-geneva",
    "pos-ljubljana",
    "pos-london",
    "pos-milan",
    "pos-paris",
    "pos-poznan",
    "pos-prague",
    "pos-sofia",
    "pos-thessaloniki",
    "pos-vienna",
    "pos-zagreb",
]
# the simulator script will set this load across and then start simulation
initial_load = 0
# the granularity of bit-rates
bit_rates = [100, 200, 400]
bit_rate_percentage = {
    "100": 40,
    "200": 40,
    "400": 20
}
# number of requests to send
number_of_requests = 100000
log_every_n_requests = 10000
holding_time = 60.0
erlangs = [500, 400, 300, 200, 100]
# test cases

test_cases = {
    "resourceful": "resourceful",
    "economic": "economic",
}
