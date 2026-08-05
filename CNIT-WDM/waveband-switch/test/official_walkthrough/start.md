# Waveband Switching in TFS

We are going to analyze the official approach of TeraflowSDN OpticalController's waveband switching process. To start the testing, we have designed the topology, configured it in TFS and then used the JSON descriptor to initiate the services. The initialization follows these steps:

- deploy TFS `develop` branch
- upload the [context](../1.context.json)
- add the [devices](../2.1_devices.json)
- configure the [links](../2.2_links.json)
- add the [waveband](../3.1_optical-band.json) service
- add the [media-channel](../3.2_media-channel.json) service

Once you have everything set up, you can follow the rest of the walkthrough to understand how the algorithm works.

## Discovery of the `Services`

When we uploaded the JSON descriptor for [waveband](../3.1_optical-band.json) service, it went through these steps before reaching the final function within `RSA.py`:

- `src/common/tools/descriptor/Loader.py` parses the JSON and invokes `gRPC` client. There it finds out that the `service_type=6` which corresponds to the `SERVICETYPE_OPTICAL_CONNECTIVITY` within `proto/context.proto`.
- `src/service/service/ServiceServiceServicerImpl.py` checks the `SERVICETYPE_OPTICAL_CONNECTIVITY` and calls the appropriate service provider (in this case `opticalcontrollerservice`) to handle the request.
- the `service_constraints` > "type" = "multi_granular" is checked within `src/common/Constants.py`
- there we have these following conditions:

```python
def OpticalServiceType(value):
    if value == "multi_granular":
        return 1
    elif value == "flexi_grid":
        return 2
    elif value == "pmp":
        return 3
    else:
        return 1
```

- right now we are working on `multi_granular`, but before that we have worked on `flex_grid`
- once this check is complete, in `ServiceServiceServicerImpl.py:UpdateService()` it parses the values from the descriptor-such as: bandwidth, bidirectionality, type (here instead of `multi_granular` it assigns `1`), preferred_band etc.
- then within the same function `UpdateService()`, it calls the appropriate function of `src/opticalcontroller/OpticalController.py` to handle the request.s

The call reaches the class `AddFlexLightpath` within `OpticalController.py`. Next we are going to see how `OpticalController` process the request for a `multi_granular` request, following this [document](./request_processing.md).
