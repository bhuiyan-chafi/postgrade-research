# About

The next task is to integrate GNPy to TeraflowSDN. But based on our last discussion with Dr. Andrea, I understood that GNPy is not going to be directly integrated within TFS ecosystem. So, what could be the possible ways to use `GNPy`? But before finding the different possibilities, I want to explore the current configurations of TFS topologies and GNPy.

## Current topological setup of TFS

Right now optical devices are added as `Transponders` and `ROADMs`. The configuration can be explored from this json file: [Devices](./tfs_conf/oc-official-integration/2.4-devices.json), [Links](./tfs_conf/oc-official-integration/2.2-links_Parallel.json). Till now I haven't seen any configuration for the `Optical Amplifiers`.

## Is there any data-model for the Amplifiers?

In frameworks like OpenROADM and OpenConfig, an Inline Amplifier (ILA) node—which houses the EDFAs—is treated as a fully managed network element. For instance, OpenConfig has a dedicated YANG model (openconfig-optical-amplifier) specifically for modeling the configuration and operational state of these amplifiers. OpenROADM's Device YANG model also explicitly includes ILAs alongside ROADMs and transponders.

So, the final conclusion is that-we have the data-model but in TFS we don't have the support. This breaks the options to accumulate `EDFA`s within TFS and then send to the external environment for computation. Let's see what other options we have.

## Current topological configuration of `GNPy`

GNPy treats topologies as `JSON` files (e.g., [edfa_example_network.json](./oopt-gnpy/gnpy/example-data/edfa_example_network.json)).

### 1. Transceiver Resolution in GNPy

- **Topology Level (`elements`)**: Transceivers (e.g., `Site_A`, `Site_B`) act purely as optical path endpoints (ingress/egress). They do not require an explicit `type_variety` in the topology file.
- **Direct Simulation (`gnpy-transmission-example`)**: Does **not** use specific vendor transceivers from `eqpt_config.json`. Instead, it defaults to the generic **`SI` (Spectral Information)** block (32 GBaud, 50 GHz grid, 0 dBm power, 45 dB Tx OSNR).
- **Service/Path Requests (`gnpy-path-request` / TFS Service)**: Specific transceivers (`Voyager`, `vendorA_trx-type1`) are chosen via the service request file under `path-constraints` (`trx_type` & `trx_mode`):
  - **Explicit mode**: GNPy checks if link GSNR meets the mode's required OSNR threshold.
  - **Auto-mode (`trx_mode: null`)**: GNPy auto-selects the highest data-rate format the path GSNR can support.

### 2. Fiber Resolution in GNPy

- **Explicit Matching (`type_variety`)**: The topology `Fiber` element requires a `type_variety` (e.g., `"SSMF"`, `"NZDF"`, `"LOF"`), which must exist in `eqpt_config.json["Fiber"]`.
- **Separation of Concerns**:
  - **Intrinsic Glass Properties (from `eqpt_config.json`)**: Chromatic dispersion ($D$), effective area ($A_{\text{eff}}$), and non-linear coefficient ($\gamma$).
  - **Deployment Geometry (from topology `params`)**: Span length, attenuation coefficient (`loss_coef`), and connector losses (`con_in`, `con_out`).
- **Global Link Defaults (`eqpt_config.json["Span"]`)**: Supplies fallback defaults (e.g., connector losses if omitted in topology) and link design validation limits (`max_loss`, `max_length`).
- **Precedence Rule**: Parameters explicitly declared in the topology `params` (e.g., `pmd_coef`) override equipment library defaults.

### 3. EDFA Resolution in GNPy

- **Explicit Matching (`type_variety`)**: The topology `Edfa` element requires a `type_variety` (e.g., `"std_low_gain"`, `"std_medium_gain"`), matched against `eqpt_config.json["Edfa"]`.
- **Operational vs. Hardware Specifications**:
  - **Operational Settings (from topology `operational`)**: Target gain (`gain_target: 17 dB` to balance span loss), gain tilt (`tilt_target`), and output VOA (`out_voa`).
  - **Hardware Physical Limits (from `eqpt_config.json`)**: Gain boundaries (`gain_min`, `gain_flatmax`), maximum output power saturation (`p_max`), and Noise Figure model bounds (`nf_min`, `nf_max`).
- **Dynamic Noise Figure Calculation**: GNPy dynamically calculates the amplifier's effective Noise Figure ($NF$) based on the operating gain target and hardware NF model bounds to compute generated ASE noise power.
- **Auto-Design Flag (`allowed_for_design`)**: Indicates whether GNPy's automated placement engine can select this EDFA model to automatically amplify unequipped spans.
