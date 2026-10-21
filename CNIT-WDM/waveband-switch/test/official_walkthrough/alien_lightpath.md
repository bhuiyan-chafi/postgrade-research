# Alien lightpath request

The type of operation that the controller performs is the `Alien lightpath` request. The configuration could be found in this [JSON descriptor](../../4.1-sc-l1-alien.json). The service type is still `6` but the constraint type `alien` is true in this case. The constraint is checked in `src/service/service/ServiceServiceServicerImpl.py` and then sent to the `@OpticalController.py:class AddAlienFLexLightpath`.
