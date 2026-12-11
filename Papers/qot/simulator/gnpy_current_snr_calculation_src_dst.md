# GNPy SNR Calculation: Current Behaviour (Source → Destination) — Q&A Notes

Notes from the discussion on the quality of the QoT evaluation in
[`app/qot.py`](app/qot.py), using the equipment in [`eqpt_config.json`](eqpt_config.json).
GNPy inspected: installed copy, version `3.0.2.dev1` (not GitHub master).

---

## Q1. Right now we evaluate every request on the whole C-band with 50 GHz spacing. Starting frequency, channel width and the number of channels on the link matter for GSNR. We are not considering these, right?

**Short answer: correct.** One nuance: the 50 GHz grid is not what the per-request GSNR comes from.

### What the code does

1. **Network design ([qot.py L212–243](app/qot.py#L212-L243)).** `design_network` runs on a reference comb from the `SI` block: 50 GHz spacing over 191.3–195.1 THz (`ref_nb_channel = 76` in `qot.py`; the comb GNPy itself builds has 77 channels, see Q6). This only sets amplifier gains and power levels (designing for full load is standard practice).
2. **Per-mode propagation ([L251–285](app/qot.py#L251-L285)).** Each candidate mode uses its own flex-grid width (37.5 / 87.5 / 75 GHz for `user-defined-type-1`), not 50 GHz. But GNPy's `propagate_and_optimize_mode` calls `create_input_spectral_information(f_min, f_max, spacing=req.spacing, ...)`, which fills the **whole C-band with identical copies of the candidate channel**, starting at `f_min`. Every request is evaluated under a **full, uniform load**.
3. **Worst-case channel ([L327](app/qot.py#L327)).** `final_gsnr_01nm = min(snr_array)` takes the worst channel in the band, not the channel at the frequency the request actually gets.
4. **Spectrum state is ignored.** `effective_freq_slot=None`, and link bitmaps never reach the QoT function. The cache key is `(node_path, bit_rate, trx_model)` ([L174](app/qot.py#L174)), so the same path always returns the same GSNR regardless of load or channel position.

### What this means

- The model is a **conservative, frequency-blind, full-load worst case**. It is defensible in a paper if stated as such.
- It does not capture:
  - GSNR dependence on centre frequency (gain ripple/tilt, SRS; NLI is worse mid-band);
  - the effect of the number and placement of co-propagating channels on NLI;
  - mixed neighbours with different baud rates and powers;
  - the extra NLI a new lightpath puts on lightpaths already in service.
- Propagation uses the `SI` roll-off (0.15) rather than the mode's 0.2 (a known TODO inside GNPy).

### Two related issues spotted

- **Span length ([L116–127](app/qot.py#L116-L127)).** Every span is given `length = span_target_length` (60 km), not `length / n_spans`. A 130 km link becomes 3 × 60 = 180 km of fibre, overestimating loss and ASE.
- **Band mismatch.** The DB grid is `slots = 384` × 12.5 GHz = 4.8 THz, but the GNPy band is 3.8 THz (about 304 slots). Slots above ≈195.1 THz have no physical representation in the QoT model.

### Possible levels of frequency/load awareness

1. **Keep full load, but read the GSNR at the allocated centre frequency** instead of `min()`. Cheap, but spectrum assignment must happen before (or alongside) QoT.
2. **Load-aware.** Build the input spectrum from the slots actually occupied (`create_arbitrary_spectral_information`) and remove the cache. Occupancy differs per link, so this needs hop-by-hop propagation (see Q3).
3. **Fully aware.** Level 2 plus re-checking the GSNR of lightpaths already in service when a new one is admitted.

> Decision pending: which level to adopt for the paper.

---

## Q2. If I provide the new channel and all existing channels, what should I give the calculation? Start index, number of slots, centre frequency? For existing channels, is the centre frequency enough, or also their GSNR?

**Short answer:** slot index and slot count are enough (the centre frequency follows from them). Existing channels' GSNR is **not** needed to compute the new channel's GSNR, but a centre frequency alone is not enough for them either.

### New channel (channel under test)

| Input | Why it is needed |
| --- | --- |
| Start slot index `n` and number of slots `m` | Gives slot width (`m × 12.5 GHz`) and centre frequency `f_c = f_start + (n + m/2) × 12.5 GHz`. |
| Baud rate and roll-off | Power spread inside the slot. Noise is measured over the signal bandwidth, not the slot width. |
| Launch power (or let ROADM equalisation set it) | The ROADMs use `target_pch_out_db`, which gives every channel the same power regardless of width. |
| `tx_osnr`, required OSNR, penalties | Transmitter noise and the feasibility threshold. |
| The path: spans, amplifiers, ROADMs | Where ASE and NLI accumulate. |

`n` and `m` must be on the same frequency grid as GNPy's band (currently the DB has 384 slots vs. ≈304 in GNPy).

### Existing channels (interferers)

1. **Centre frequency**: XPM falls off with the frequency gap to the new channel.
2. **Baud rate and roll-off (or at least width)**: NLI contribution grows with interferer bandwidth.
3. **Launch power per span**: NLI scales with the cube of power.
4. **Which spans it shares with the new channel**: an interferer only adds noise on links both channels cross, so the real input is **per-link occupancy**, not one list for the whole path.

**Their GSNR is not needed.** In the GN/EGN models used by GNPy, the noise added to the new channel depends only on the interferers' *signal* power spectra.

Their GSNR/margin only matters for the **reverse check** (after admitting the new channel, do existing ones still meet their thresholds?). That is an output of a second calculation. Storing each channel's latest margin is still useful as a filter, so only low-margin channels are recomputed.

### In practice

For each link on the path: a list of occupied channels, each `(f_c, slot_width, baud_rate, roll_off, power)`. The new channel is the same tuple plus its transceiver mode parameters.

The DB must be able to tell, per occupied slot range on each link, which mode (at least baud rate) it carries. A bitmap alone only says a slot is busy. *(Checked in Q5: `media_channels` / `channel_paths` do not store the mode, baud rate, roll-off or launch power.)*

---

## Q3. "GNPy's `create_arbitrary_spectral_information(...)` accepts per-channel arrays … but it carries one spectrum along the whole path, so channels joining or leaving at intermediate ROADMs need hop-by-hop handling." I didn't understand this.

### Example

New channel **X** goes A → B → C → D. Existing channels:
- **Y**: added at A, dropped at C (A → B → C).
- **Z**: added at B, continues to D (B → C → D).

```
            link A-B        link B-C        link C-D
   A ───────────────── B ───────────────── C ───────────────── D
   X  ════════════════════════════════════════════════════════  X
   Y  ════════════════════════════════════ (drop at C)
                    (add at B) Z ═════════════════════════════  Z

   channels on link:  {X, Y}         {X, Y, Z}        {X, Z}
```

Each link has a different set of co-propagating channels, so X picks up a different amount of NLI on each link.

### What GNPy does

In `propagate_and_optimize_mode`:

```python
spc_info = create_input_spectral_information(...)          # channel list built ONCE here
spc_info = path[0](spc_info, role=TransceiverRole.EMITTER)  # source transceiver
for previous, element, next_element in zip(...):            # every Fiber/Edfa/Roadm
    spc_info = element(spc_info)                            # changes power/noise, never the channel list
spc_info = path[-1](spc_info, role=TransceiverRole.RECEIVER)
```

The channel list is fixed at the source and the same object goes through every element to D. If you pass {X, Y, Z} at A, GNPy assumes all three run on **every** link, which is wrong for Z on A-B and for Y on C-D.

### Hop-by-hop approach (proposed, not a GNPy feature)

1. Split the path at each ROADM into links: A-B, B-C, C-D.
2. For each link, build a spectrum with **only the channels on that link**: A-B `{X, Y}`, B-C `{X, Y, Z}`, C-D `{X, Z}`.
3. Propagate through that link's spans and amplifiers; read X's SNR at the end of the link (`SNR_AB`, `SNR_BC`, `SNR_CD`).
4. Combine (noise adds, so inverse linear SNRs add):

$$
\frac{1}{\mathrm{GSNR}_X} = \frac{1}{\mathrm{SNR}_{tx}} + \frac{1}{\mathrm{SNR}_{AB}} + \frac{1}{\mathrm{SNR}_{BC}} + \frac{1}{\mathrm{SNR}_{CD}} + \sum \frac{1}{\mathrm{SNR}_{ROADM}}
$$

(linear units, then convert to dB).

### Why splitting at ROADMs is reasonable

- ROADMs set each channel's output power to a fixed level (`target_pch_out_db`), so every link starts from a known launch power regardless of upstream events. This is also why existing channels' GSNR is not needed.
- GN-model noise from each span is independent and adds; grouping spans by link does not change the sum.
- Load-dependent effects such as SRS tilt come out correctly because each link is propagated with its real load.
- Approximation: coherent NLI accumulation across link boundaries is ignored (usually a fraction of a dB; standard in the literature).

| Approach | Channel list | Correct when |
| --- | --- | --- |
| Current: one spectrum, whole path | Fixed from source to destination | Every channel runs end to end with X (full-load assumption) |
| Hop-by-hop | Rebuilt at each ROADM from that link's occupancy | Channels join/leave at intermediate nodes (the realistic case) |

Per-link SNR for a given set of occupants can be cached per link and recomputed only when that link's occupancy changes.

---

## Q4. Are you 100% sure GNPy's code base has no function or loop that checks per-hop channels and calculates individual SNR for them? Inspect the code.

**Result: GNPy has no such function or loop.** It does provide the building blocks.

Inspection covered `core/` and `topology/` of the installed GNPy `3.0.2.dev1`. GitHub master was not checked.

### Evidence

1. **One spectrum through every element.** `propagate()` ([topology/request.py L404–438](/home/chafi/.pyenv/versions/gnpy/lib/python3.11/site-packages/gnpy/topology/request.py#L404-L438)) builds `si` once, then runs `si = element(si)` for each element (ROADMs: `element(si, degree=..., from_degree=...)`). `propagate_and_optimize_mode` (L441+) has the same structure and raises `ServiceError` if `req.initial_spectrum` is set.
2. **ROADM does not add/drop channels.** The docstring of `Roadm.propagate` ([core/elements.py L689+](/home/chafi/.pyenv/versions/gnpy/lib/python3.11/site-packages/gnpy/core/elements.py#L689)) says: *"For the moment propagate operates with spectral info carriers all having the same source or destination."* The code only equalises power per degree and updates PMD/PDL.
3. **Only filtering inside a path is by amplifier band.** `filter_si` and the multiband-amplifier code use `demuxed_spectral_information` / `muxed_spectral_information`, which select channels by frequency band, not by link usage.
4. **Requests are independent.** `compute_path_with_disjunction` loops over requests and calls `propagate()` on a deep copy of each path; each request gets its own comb and never sees other requests as interferers. GNPy's `spectrum_assignment.py` tracks per-link occupancy bitmaps, but nothing outside that file uses it, so occupancy never feeds the SNR calculation.
5. **Custom spectrum is whole-path only.** `req.initial_spectrum` → `carriers_to_spectral_information` builds one spectrum from a `{frequency: Carrier}` dict (used by the `--spectrum` option of the example CLI) and applies it from source to destination.

### Building blocks available

| Need | GNPy provides |
| --- | --- |
| Arbitrary channels (frequency, width, baud rate, power) | `create_arbitrary_spectral_information`, `carriers_to_spectral_information` |
| Add / remove channels | `select_channels`, `SpectralInformation.__add__` (raises on overlapping channels) |
| Per-channel results at any point | `SpectralInformation` properties: `snr_nli_db`, `gsnr_db`, `ase`, `nli`, … |
| Propagating through one link | Each element is callable on its own: `fiber(si)`, `edfa(si)` |

### Consequences

- The hop-by-hop procedure from Q3 would be **our own code**: split path into links → build a spectrum per link → call that link's elements → read the new channel's per-channel SNR → combine.
- Because `propagate_and_optimize_mode` rejects `initial_spectrum`, `qot.py` cannot simply pass a custom spectrum there. After the mode is chosen, the options are `propagate()` with `initial_spectrum`, or a custom per-link loop.
- **Not yet validated:** how closely the per-link combination matches a full-path GNPy run. Suggested test: a case where all channels run end to end; the two results should agree closely.

---

## Q5. What do we store in `media_channels` after a lightpath is provisioned, and what is missing for a per-link, load-aware GSNR calculation?

Checked: [`sql/01_schema.sql`](sql/01_schema.sql) (tables `media_channels`, `channel_paths`, `links`) and the code that fills them:
`spectrum_assignment()` in [`app/helpers.py` L547–682](app/helpers.py#L547-L682) and `commit_lightpath()` in [`app/db.py` L292–347](app/db.py#L292-L347).

### What is stored

**`media_channels`** (one row per provisioned lightpath):

| Column | Value written at provisioning |
| --- | --- |
| `name` | `LP-<src>-<dst>-<bitrate>G-<6 hex>` |
| `source`, `destination` | Terminal node names (e.g. `pos-geneva`) |
| `bitrate` | The **requested** bit rate in Gbps (`requested_bit_rate_gbps`), not the achieved mode rate |
| `slots` | **Total** slots = `k × m_slots` (k = number of parallel paths) |
| `bandwidth` | Total GHz = `total_slots × 12.5` |
| `channel_aggregated` | `k`, the number of parallel paths |
| `status` | `active` (later `inactive` on teardown; `failed` for blocked requests, which store `slots = 0`) |

**`channel_paths`** (one row per parallel path of the lightpath):

| Column | Value written at provisioning |
| --- | --- |
| `channel_id` | FK to `media_channels` |
| `source`, `destination`, `path` | `path` is a `TEXT[]` of `"device:port"` strings (source port of each hop plus the final ports), not link UUIDs |
| `slots` | `m_slots` for this path |
| `starting_index` | First-fit start slot index in the 384-slot grid |
| `central_frequency` | `f_min + (starting_index + m_slots/2) × 12.5 GHz`, stored in THz rounded to 4 decimals |
| `required_gsnr` | Mode OSNR threshold + system margin |
| `calculated_gsnr` | `final_gsnr_01nm_db` from QoT, i.e. the `min()` over the full-C-band comb (see Q1) |

**`links.bitmap`** is updated on every link of the path (bit = 1 means free; index 0 is the leftmost bit). Teardown frees the same slots and sets `media_channels.status = 'inactive'`.

**`media_channel_counters`** only holds aggregate counts and the total active bit rate.

### What is missing for the Q2/Q3 calculation

| Needed for interferers / the hop-by-hop calculation | Stored? | Notes |
| --- | --- | --- |
| Slot range (start index, number of slots) | Yes, in `channel_paths` | Centre frequency is derivable from it |
| Centre frequency | Yes | In THz, 4 decimals (0.1 GHz resolution; fine for 12.5 GHz slots) |
| Which links the channel crosses | Partly | `path` holds `"device:port"` strings, so links must be reconstructed by matching ports to `links`; there is no `channel_id ↔ link_uuid` mapping and no per-hop rows |
| **Baud rate** | **No** | Needed for the interferer's NLI contribution |
| **Roll-off** | **No** | Only affects the signal bandwidth, but also unstored |
| **Mode / format** (e.g. `mode 4`) | **No** | The selected mode is in the QoT result but is dropped by `commit_lightpath` |
| **Launch power / ROADM equalisation target** | **No** | Needed for NLI (∝ P³); with `target_pch_out_db` it is a constant of the ROADM config, not of the channel |
| `tx_osnr`, penalties | **No** | Only needed for the new channel's own result |
| **Achieved bit rate** of the selected mode | **No** | `bitrate` is the requested rate; a 100G request served by a 200G mode is indistinguishable |
| Number of transceivers per path (`required_transceivers`) | **No** | `channel_aggregated` is the number of paths, not transceivers |
| **Per-link / per-hop SNR contribution** | **No** | Only one end-to-end `calculated_gsnr` per path is kept |
| Current margin (`calculated_gsnr − required_gsnr`) | Derivable | Both columns exist, but `calculated_gsnr` is the value from provisioning time and is never updated when later channels are added |
| Direction (A→Z vs Z→A) | Implicit | Only the source→destination direction is stored |
| Transceiver model | Indirect | `media_channels.source` joins to `devices.model` |
| Per-link occupancy lookup by slot | Partly | `links.bitmap` says a slot is busy, not which channel owns it. You must scan `channel_paths` to find the owner |
| Frequency grid consistency | Issue | The bitmap has 384 slots (4.8 THz); the GNPy band is ≈304 slots (3.8 THz) (see Q1) |

### Observations

- The **baud rate can be recovered indirectly** only if each slot count maps to exactly one mode for the transceiver model. For `user-defined-type-1` the three modes need 3, 7 and 6 slots (37.5, 87.5 and 75 GHz), so it is unique there. It is not unique in general: e.g. `Nokia_QDDCO4_400ZR+` has 200G, 300G, 400G modes that all run at 60 Gbaud (same slot count), so the mode cannot be recovered from the slot count. Storing the mode explicitly is safer.
- `calculated_gsnr` is a **frozen value** from the full-load worst-case calculation. It is not affected by later provisioning, so it cannot support the "reverse check" (do existing channels still pass after a new one is admitted?) without recomputation.
- When `k > 1` paths are allocated, one `m_slots` and one GSNR (taken from `selected_paths[0]`) are applied to all k paths, even if the paths have different lengths.

### Minimal schema additions to consider (not applied; the schema is currently unchanged)

- In `channel_paths`: `mode_format`, `baud_rate_gbaud`, `roll_off`, `achieved_bitrate_gbps`, `launch_power_dbm`, and optionally `tx_osnr`.
- A per-hop table, e.g. `channel_path_links(channel_path_id, hop_index, link_uuid)`, so "which channels are on link L" is a direct query and the per-link spectrum can be built without parsing port strings.
- Optionally a per-link SNR contribution column or table, if per-link results are cached (see Q3).

---

## Q6. Why do you say GNPy considers 3.8 THz of the C-band? `eqpt_config.json` "SI" has 4.8 THz.

**Source of the 3.8 THz:** the `"SI"` block of [`eqpt_config.json`](eqpt_config.json) (lines 322–326) defines `"f_min": 191.3e12` and `"f_max": 195.1e12`, i.e. **3.8 THz**. Loading the file with GNPy confirms it (`SI f_min,f_max,width THz: 191.3 195.1 3.8`). I found no 4.8 THz value in that file.

**Where 4.8 THz comes from:** [`app/enums.py`](app/enums.py) has `slots = 384`, and 384 × 12.5 GHz = **4.8 THz**. That is the DB/bitmap grid, not the GNPy band. The two do not match: the DB offers 384 slots, while the GNPy comb covers about 304 (3.8 THz / 12.5 GHz).

### What GNPy actually propagates

- `qot.py` passes `f_min`/`f_max` from `SI` into every `PathRequest`. GNPy then builds the comb with `create_input_spectral_information(f_min, f_max, spacing, ...)`, and `filter_si` drops channels outside the amplifier band.
- The amplifier band is **not** the limit here. The `Edfa` types in this config get GNPy's default band of 191.275–196.125 THz (4.85 THz), wider than `SI`. So the `SI` range is what limits the comb.
- Measured with this config (`automatic_nch`, `create_input_spectral_information`):

| Channel spacing | Channels in comb | First / last centre (THz) |
| --- | --- | --- |
| 37.5 GHz | 102 | 191.3 / 195.0875 |
| 50 GHz | 77 | 191.3 / 195.1 |
| 75 GHz | 51 | 191.3 / 195.05 |
| 87.5 GHz | 44 | 191.3 / 195.0625 |

So the simulated spectrum stops at about 195.1 THz, and the part of the DB grid above it (up to 196.1 THz) is never present in any GNPy calculation.

### Corrections / side findings

- GNPy's comb has `floor(width/spacing) + 1` channels (77 at 50 GHz), while `qot.py` computes `ref_nb_channel = floor(...) = 76` for the design request. This is a minor mismatch in the reference design.
- In GNPy, `f_min` is the **centre** of the first channel (191.3 THz). In `spectrum_assignment()` the DB treats `f_min` as the **start of slot 0** (`central_frequency = f_min + (starting_index + m/2) × 12.5 GHz`). The two frequency origins differ by half a channel width, which matters once a channel's real centre frequency is fed into GNPy.
- GNPy's built-in defaults (used only if `SI` omits them) are 191.35–196.1 THz, not 191.3–195.1. Your file overrides them.

---

### Update after changing `SI` in `eqpt_config.json`

`SI` was changed to `f_min = 191.275e12`, `f_max = 196.125e12` (4.85 THz = 388 slots of 12.5 GHz). Re-measured with GNPy (default `Edfa` band is also 191.275–196.125 THz):

| Channel spacing | Comb built (`SI` range) | After amplifier-band filter (`filter_si`) | Occupied range (THz) |
| --- | --- | --- | --- |
| 37.5 GHz | 130 | 128 | 191.29375 – 196.09375 |
| 50 GHz | 98 | 96 | 191.3 – 196.1 |
| 75 GHz | 65 | 64 | 191.3125 – 196.1125 |
| 87.5 GHz | 56 | 54 | 191.31875 – 196.04375 |

- GNPy keeps only channels whose **whole slot** lies inside the amplifier band, so the first and last channel (centred on `f_min` and `f_max`) are dropped. For the 50 GHz reference comb the propagated spectrum is 191.3–196.1 THz, which equals the DB grid (384 slots × 12.5 GHz = 4.8 THz starting at `enums.f_min = 191.3e12`).
- The earlier "3.8 THz vs 4.8 THz" mismatch (Q1, Q6) therefore no longer applies to the band edges. The earlier statement about 3.8 THz was correct for the previous `SI` values (191.3–195.1 THz).
- Still open: GNPy's `f_min` is the centre of the first channel, while the DB uses `f_min` as the start of slot 0 (half-channel offset, see Q6). The DB grid (4.8 THz) and the filtered comb (≈4.8 THz) now cover the same range, but the comb's channel centres are on a grid anchored at 191.275 THz, not on the DB's 12.5 GHz slot boundaries.

### Fix applied: DB slot grid derived from `SI` ([`app/enums.py`](app/enums.py))

`enums.f_min` / `enums.slots` were hard-coded (`191.3e12`, `384`) and unrelated to `eqpt_config.json`. They are now derived from `SI`:

- `f_min` (lower edge of DB slot 0) = `SI.f_min + SI.spacing / 2`
- `f_max` = `SI.f_max - SI.spacing / 2`
- `slots = (f_max - f_min) / 12.5 GHz`; a `ValueError` is raised if this is not 384, because the DB bitmap default (`2^384 - 1`) is fixed by the schema.

With the current `SI` (191.275–196.125 THz, spacing 50 GHz) this gives `f_min = 191.3 THz`, `f_max = 196.1 THz`, `slots = 384`, so `central_frequency` values already stored are unchanged. Verified: for the 96 channels of the 50 GHz comb that survive the amplifier-band filter, the centre of the k-th 4-slot DB channel equals the GNPy comb centre (0 mismatches), and the comb's upper edge equals the DB grid end (196.1 THz).

Limits of the fix:
- The alignment is exact for the 50 GHz reference comb. Combs with other spacings (e.g. 37.5 / 75 / 87.5 GHz) are still anchored at `SI.f_min`; they only matter if the comb is used instead of explicit per-channel frequencies.
- `eqpt_config.json` is copied into the Docker image (`COPY . .`) and not mounted, so changing `SI` requires an image rebuild to take effect in the container.
