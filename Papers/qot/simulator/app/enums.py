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
node_types = {
    "terminal": "Transceiver",
    "roadm": "Roadm"
}
terminal_types = {"optical-transponder", "transponder",
                  "trasnceiver", "terminal-device"}
add_drop_types = {"optical-roadm", "roadm", "add-drop", "add-drop-multiplexer"}
default_fiber_variety = "SSMF"
fiber_loss_coef = 0.2
default_edfa_variety = "std_low_gain"
