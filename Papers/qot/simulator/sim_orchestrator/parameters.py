import os
import sys

# all the terminal devices (packet optical switch/edge or core switch)
nodes = [
    "pos-amsterdam",
    "pos-belgrade",
    "pos-berlin",
    "pos-bilbao",
    "pos-bordeaux",
    "pos-bratislava",
    "pos-brussels",
    "pos-bucharest",
    "pos-budapest",
    "pos-frankfurt",
    "pos-geneva",
    "pos-hamburg",
    "pos-lisbon",
    "pos-ljubljana",
    "pos-london",
    "pos-madrid",
    "pos-marseille",
    "pos-milan",
    "pos-paris",
    "pos-porto",
    "pos-poznan",
    "pos-prague",
    "pos-sines",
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
