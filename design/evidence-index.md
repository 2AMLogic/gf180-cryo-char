# Evidence index by NIST structure ID

Where the characterization evidence of every transistor structure and every ring specimen of the [structure map](../spec/structure-map.md) is recorded, keyed so that a silicon result joins the [NIST dataset](https://data.nist.gov/od/id/mds2-2997) by identifier. [verification/test_evidence_index.py](../verification/test_evidence_index.py) checks both tables against the map, the artifact manifest, the bank's terminal table and the measurement files. Nothing here edits a record: a later result is a new record that supersedes the old one and says why.

## Transistors: Id–Vg and Id–Vd

All 320 retained transistor codes are accounted for below: 307 PDK-modeled codes are in `cryo-direct-fet-baselines.tar.gz`, named by SHA-256 in [evidence.artifacts.json](evidence.artifacts.json), while the 13 thin-oxide native-Vt NMOS codes (`368–373, 387–393`, `nfet_03v3_nvt_unofficial` — not a GF180MCU PDK device; [Decision 0007](../spec/0007-thin-oxide-native-nmos.md)) have **0** SPICE-modeled bias points because GF180MCU-D provides no SPICE model for a native-Vt gate without `Dualgate` (their pre-conversion `nfet_06v0_nvt` sweep from freeze revision `2b81cbc7` remains preserved in the same immutable archive). The 96 dropped LVT codes 153–248 have no row. In the archive's `fet-sweeps.csv.gz` each row is one terminal bias and carries the selection code, the workbook cell and the NIST `source_id` beside the source geometry, the GF180 model, the drawn W/L, the corner, the sweep, four terminal voltages and four signed terminal currents.

<!-- index:fets:begin -->

| Codes | NIST module | GF180 model | Bias points | Evidence record |
|---|---|---|---:|---|
| 1–80 | nthin | nfet_03v3 | 38,000 | `evidence.artifacts.json#cryo-direct-fet-baselines.tar.gz` |
| 81–152 | pthin | pfet_03v3 | 34,200 | `evidence.artifacts.json#cryo-direct-fet-baselines.tar.gz` |
| 249–304 | nthick | nfet_06v0 | 47,600 | `evidence.artifacts.json#cryo-direct-fet-baselines.tar.gz` |
| 305–360 | pthick | pfet_06v0 | 47,600 | `evidence.artifacts.json#cryo-direct-fet-baselines.tar.gz` |
| 361–367, 374–386, 394–400 | nnative | nfet_06v0_nvt | 22,950 | `evidence.artifacts.json#cryo-direct-fet-baselines.tar.gz` |
| 368–373, 387–393 | nnative | nfet_03v3_nvt_unofficial | 0 | `evidence.artifacts.json#cryo-direct-fet-baselines.tar.gz` |
| 401–404 | ISOFet1 | nfet_03v3 | 1,900 | `evidence.artifacts.json#cryo-direct-fet-baselines.tar.gz` |
| 405–408 | ISOFet2 | pfet_03v3 | 1,900 | `evidence.artifacts.json#cryo-direct-fet-baselines.tar.gz` |
| 409–412 | ISOFet3 | nfet_06v0 | 3,400 | `evidence.artifacts.json#cryo-direct-fet-baselines.tar.gz` |
| 413–416 | ISOFet4 | pfet_06v0 | 3,400 | `evidence.artifacts.json#cryo-direct-fet-baselines.tar.gz` |

<!-- index:fets:end -->

**What the record holds.** ngspice 46 at 25 °C on a 3.3 V rail, each device an ideal four-terminal model at its target W/L with one finger and its body at the source potential, at the five model corners typical, FF, SS, FS and SF. It uses the wafer.space shuttle models at `ac7d8696`, whose digests equal the `wafer-space` entries of `sim/readout/ring_inputs.json`. Id–Vg runs at two drain magnitudes and Id–Vd at three gate magnitudes in 0.1 V steps, so a 3.3 V device has 95 bias points per corner and a 6 V or thick-oxide native device 170: 200,950 modeled points across the 307 SPICE-modeled codes (plus 11,050 pre-conversion `nfet_06v0_nvt` points at freeze revision `2b81cbc7` for the 13 codes converted to unmodeled `nfet_03v3_nvt_unofficial` by Decision 0007).

**What the record does not hold.** No extracted device, well, guard, selection switch, wiring or pad; no temperature but 25 °C; no body bias, every body sitting at its source potential, so the independent bodies of 401–416 are not exercised. On the NIST side the source archive has no I–V trace for the 113 thick-oxide and `pthin/17_6` array IDs and no data for the 16 isolated structures, so those codes have a GF180 baseline and nothing to join it to. The physical verification of the same codes is recorded in [array-banks](array-banks/README.md) and [isolated-fets](isolated-fets/README.md).

Read the record with:

```sh
klt artifact get design/evidence.artifacts.json#cryo-direct-fet-baselines.tar.gz -o cryo-direct-fet-baselines.tar.gz
CRYO_FET_BASELINES=cryo-direct-fet-baselines.tar.gz python3 -m unittest verification.test_evidence_index
```

The second command checks the fetched archive's rows against the map for every code; the test skips that check when the variable is unset.

## Rings: frequency against supply

Each row is one specimen's frequency points in one file: the VRO values at which that port has at least one simulated frequency. A replica shares its primary code's library and differs in placement. The port and address of each specimen are in the [bank's terminal table](bank/README.md#terminals).

<!-- index:rings:begin -->

| Code | Port | NIST library | GF180 library | Evidence record | VRO with a frequency |
|---:|---:|---|---|---|---|
| 482 | 0 | sky130hd | Foundry 7-track | `rings/measurements.csv` | 1.4 V, 3.6 V |
| 482 | 0 | sky130hd | Foundry 7-track | `ro-isolation/measurements.csv` | 1.4 V, 1.8 V, 2.6 V, 3.6 V |
| 482 | 0 | sky130hd | Foundry 7-track | `ro-isolation/measurements-1p8v.csv` | 1.8 V |
| 994 | 4 | sky130hd | Foundry 7-track | `rings/measurements.csv` | 1.4 V |
| 483 | 1 | sky130hs | Foundry 9-track | `rings/measurements.csv` | 1.4 V |
| 484 | 2 | sky130hvl | Foundry 9-track | `rings/measurements.csv` | 1.4 V, 3.6 V |
| 484 | 2 | sky130hvl | Foundry 9-track | `ro-isolation/measurements.csv` | 1.4 V, 1.8 V, 2.6 V, 3.6 V |
| 484 | 2 | sky130hvl | Foundry 9-track | `ro-isolation/measurements-1p8v.csv` | 1.8 V |
| 995 | 5 | sky130hs | Foundry 9-track | `rings/measurements.csv` | 1.4 V |
| 996 | 6 | sky130hvl | Foundry 9-track | `rings/measurements.csv` | 1.4 V |
| 487 | 3 | sky130osu12Tms | OSU 12-track | `rings/measurements.csv` | 1.4 V, 3.6 V |
| 487 | 3 | sky130osu12Tms | OSU 12-track | `ro-isolation/measurements.csv` | 1.4 V, 1.8 V, 2.6 V, 3.6 V |
| 487 | 3 | sky130osu12Tms | OSU 12-track | `ro-isolation/measurements-1p8v.csv` | 1.8 V |
| 999 | 7 | sky130osu12Tms | OSU 12-track | `rings/measurements.csv` | 1.4 V |

<!-- index:rings:end -->

**What the records hold.** ngspice 47 on the open_pdks models at `f6eeac7d`, with the extracted core, its extracted level shifter and a routed divider clock tree. [rings/measurements.csv](rings/measurements.csv) runs all eight ports at 1.4 V and fast −40 °C, ports 0, 2 and 3 also at 1.4 V for typical 25 °C and slow 125 °C and at 3.6 V for five processes at −40, 25 and 125 °C. [ro-isolation/measurements.csv](ro-isolation/measurements.csv) adds 1.8 and 2.6 V at fast −40 °C through the switched receiver, and [ro-isolation/measurements-1p8v.csv](ro-isolation/measurements-1p8v.csv) holds 1.8 V at the same three corners. Each file's digest is pinned by the manifest beside it.

**What they do not hold.** The sweep against supply is on one specimen per family: code 483 and the four replicas carry the single 1.4 V fast −40 °C point. No record holds die-level interconnect, the real enable driver, pads or fixture, and no frequency has been measured on silicon.

## Not indexed here

The capacitor, diode, resistor, meander and via-chain families have their own records under [layout/mim](../layout/mim/measurements.csv), [design/moscap](moscap/README.md), [design/diodes](diodes/README.md), [design/resistors](resistors/README.md) and [design/meanders](meanders/README.md), and the readout path's controls under [sim](../sim/README.md). They are outside this index's two tables.
