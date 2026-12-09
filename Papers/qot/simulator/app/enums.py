f_min = 191.3e12
min_slot_granularity = 12.5e9
slots = 384
band = "C"
link_status = {
    "free": "free",
    "used": "used",
    "full": "full"
}
# in terrestial networks the typical span range is: 40, 60, 80 and 100
"since we can have different distances in our test topology, I am choosing a mid-range distance for the tests. This is pure intentional."
span_target_length = 60

input_port_types = {"och", "srg", "ingress", "client", "add-drop"}
output_port_types = {"oms", "deg", "egress", "line", "multiplex"}
terminal_types = {"optical-transponder", "transponder",
                  "transceiver", "terminal-device"}
multiplexer_types = {"optical-roadm", "roadm",
                     "add-drop", "add-drop-multiplexer"}
terminal_link_types = ["add-drop", "terminal", "och"]
line_link_types = ["line", "optical-line", "oms", "multiplex"]
default_fiber_variety = "SSMF"
fiber_loss_coef = 0.2
default_edfa_variety = "std_low_gain"

"""network loads to take decisions for economic or resourceful"""
load_in_percentage = {
    "low": 25,
    "medium": 50,
    "high": 60
}
