# Configuration

Once the request reaches `AddFlexLightpath` class in `OpticalController.py` it parses the necessary parameters to start the computation.

At first, a `reservation` is initiated and then band specific information is parsed from there (RSA.py:117~123).

***What if the band is not specified?***

- Answer:in `RSA.py:1252` it is specified that, if the band is none then we go for full band. This means we can allocate the portion anywhere its available.

## RSA.py:rsa_fs_computation()

Once the information is parsed, the `rsa_fs_computation()` function is called for further processing. The following tasks are performed:

1. first it checks if there is a band preference
2. then it checks if the request is MGON (Multi-granular Optical Node) based or TP (transponder) based.
3. it checks if the request has an `obx_idx` already or not. The `obx_idx` is typically `None` if the request is a MGON big-pipe. But for consecutive requests: alient, wavelength-switching, an id is specified to use that band. Also it is used for `disjoint-path-computation`.
4. Once the type is determined it goes for the path computation in `Line:1271 > compute_path()`.

## RSA.py:compute_path(self, src, dst)

The `compute_path(src, dst)` function takes two string inputs representing the source and destination node names (e.g., `"MGON1"` and `"MGON4"`) and outputs a tuple containing two lists of strings `(links, path)`. The first returned list, `links`, contains hop-by-hop link identifiers formatted as `"source-destination"` strings (e.g., `["MGON1-MGON2", "MGON2-MGON4"]`), while the second list, `path`, contains the ordered sequence of visited node names along the computed shortest route (e.g., `["MGON1", "MGON2", "MGON4"]`).

Once the path is computed, the request is sent for optical band reservation.

## RSA.py: create_optical_band()

- if the band is not specified then the operation goes for full-band otherwise it allocates within the specified band (line: 1000~1008).
- if we have a look at the file [optical-band-descriptor](../3.1_optical-band.json), we can see the custom parameter "preferred_band" which is limited to "S_BAND, C_BAND, L_BAND" values or "ANY". If the selection is a specific band it allocates the spectrum slots within that specific band (line: 1000~1008).
- even though there is a condition checked in line 1278, whether the band is specified or NONE but if we set the band to an empty object-it generates an error from the `service`. So, we can be sure that the options for the `preferred_band` are the above ones.
- this solves the confusion of slot computation in case of "full band". As we are always having a value for the preferred band, we know how many slots we want.
- the current logic, removes the add-drop links (TP-RDM) to make it pure MGON focused.
- the rest of the logic remains same: slot computation, band detection, and return values

The execution of optical band creation ends in line 1307 with the return of `optical_band_id`.

## If the connection is a Wavelength (TP-TP)

The operation performs a serial of tasks if the connectivity is a TP-TP(wavelength) request. In that case there are several cases:

- if the optical band is provided (in the JSON descriptor using `optical_band_id`), it uses that
- if the optical band is not provided then it checks if there is an existing band available through the path
- if the optical band is not available at all, it creates one

In addition to that, there is another case where the band is extended if there are not enough slots. So, I have some questions in each of these phases, which I am going to clear through the studies.

### If the BAND is provided

```JSON
{
    "custom": {
    "constraint_type": "optical_band_id",
    "constraint_value": "1"
    }
}
```

Starting from line 1346 it checks the preferred band.

1. ***If the band is available (active):***
    - ***if the band has available slots:*** it uses the band to establish the lightpath.
    - ***if the band does't have available slots:*** it checks how many slots are acquired right now for the band. Then it tries to acquire up to `existing` number of slots. The function is defined in @RSA.py:extend_optical_band().
2. ***If the band is not available (active):*** The request is a lightpath request (TP-TP), it first creates a band taking one specific band (S/C/L) and then puts the lightpath within that band. But in that case there is no separate service created for the band, but an inner service is created which could be found nested within the lightpath service.

## Final Acquisition

Finally the selected links and slots are booked. One interesting fact is that, the ports defined in the JSON descriptor for a waveband creation is not strictly used. The existing algorithm looks for free line ports and assigns a suitable one.

The next functionality is the alien lightpath request which has been described in this [document](alien_lightpath.md).
