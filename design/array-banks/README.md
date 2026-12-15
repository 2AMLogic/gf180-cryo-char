# Array-transistor banks

Five placeable GF180D macros hold the 304 buildable array transistors of the [structure map](../../spec/structure-map.md), selection codes 1–400. The map drops the 96 LVT codes (153–248) because GF180D has no matching threshold implant; their codes stay reserved and the table below says so. Every other code is one foundry FET PCell (`nfet`/`pfet` at 3.3 V or 6 V, `nfet_06v0_nvt`) drawn at the target column's W × L with a bulk tie, one finger and the gate contact on top; in `array_nnative` (codes 361–400), 27 codes stay thick-oxide `nfet_06v0_nvt` while 13 codes (368–373 at `W = 0.9 µm` and 387–393 at `W = 5.3 µm`, `L = 1.8–9.38 µm`) have `Dualgate` (`55/0`) stripped from their `nfet_06v0_nvt` PCell to form thin-oxide (`3.3 V`) native-Vt NMOS devices permitted by GF180D rule `NAT.4` (`L >= 1.80 µm`). Those 13 cells carry the unofficial label `nfet_03v3_nvt_unofficial`: **it is not a GF180MCU PDK device and has no foundry SPICE model** ([Decision 0007](../../spec/0007-thin-oxide-native-nmos.md)). The generator refuses any code whose PCell coercion changes the mapped geometry, which is why it clears the PCell's 0.42 µm body-tie width clamp (`con_bet_fin=False`) for the two 3.3 V N-channel codes narrower than that.

| Macro | Codes | Devices | Outline (µm) | Area (mm²) | Pins | Body |
|---|---:|---:|---|---:|---:|---|
| `array_nthin` | 1–80 | 80 | 124.54 × 197.12 | 0.0245 | 241 | one `VSS` rail |
| `array_pthin` | 81–152 | 72 | 140.40 × 205.16 | 0.0288 | 288 | one well tie per code |
| `array_nthick` | 249–304 | 56 | 127.96 × 213.72 | 0.0273 | 169 | one `VSS` rail |
| `array_pthick` | 305–360 | 56 | 145.28 × 247.88 | 0.0360 | 224 | one well tie per code |
| `array_nnative` | 361–400 | 40 (27 `nfet_06v0_nvt` + 13 `nfet_03v3_nvt_unofficial`) | 109.23 × 153.00 | 0.0167 | 121 | one `VSS` rail |

The five macros take 0.133 mm² together. Each device sits in a row of a column; its S, G and D terminals rise on Metal2 to a column of 1.2 µm pads on a 2.5 µm pitch, ordered D, G, S from the strip's left edge (B, D, G, S for the P-channel banks). N-channel bodies are the substrate, so every bulk tie joins a Metal1 `VSS` rail and the macro carries one `VSS` pad; each P-channel device keeps its own well and a `c<code>_B` pad. Pin names are `c<code>_D`, `c<code>_G`, `c<code>_S`, `c<code>_B` and `VSS`, labelled on Metal2 (`36/10`) for the force/sense pairs of [selection-readout](../../spec/selection-readout.md): pair 1 D, pair 2 G, pair 3 S, pair 4 B (the `VSS` pad for an N-channel code). [Outline and pin boxes](interface.json) · [Contract-named sockets](#bus-interface)

## Physical verification

`verify.py` runs the foundry's own GF180D deck through KLT on every one of the 304 cells and on each assembled bank, with every rule deck except `density`, and the curated deck on the same 309 layouts. The foundry deck reports zero markers on all of them across the 763 rule categories it declares for variant D. The density deck (`DCF.1b`, `DCF.1d`, `PL.8`, `M1.4`–`M5.4`, `MT.3`) is written over the entire die and is met with dummy fill at die level, so it belongs to the die-level runs (#91, #92); the record carries each macro's measured layer densities for that step. No rule is waived.

The curated deck of the pinned KLT 0.9.2 flags the butted N+/P+ edge of the foundry PCell's own bulk tie: four markers on every bare cell, in all five flavours, and exactly N times that on each bank. The bank counts equal the sum over its bare cells, so the routing adds nothing. Upstream fixed the three N-channel rules after 0.9.2 (klayout-tools #7955, #7970, #7987); the P-channel `pplus.enclosing.comp.1` case is still open there (#7969). The curated results stay recorded as found.

Each bank matches its reference netlist, generated from the same map rows with every device's L and W compared: all devices, all nets and all pins. Swapping the W/L of the first and last code in the reference fails every bank with four property errors, so a code drawn at another code's geometry cannot pass. The curated deck has no native-Vt class (klayout-tools #8334), and unmodified foundry `gf180mcu.lvs` (`mos_derivations.lvs`) derives `ngate_nat` from `ngate_6v_n_dw.and(nat)` while excluding `nat` from `ngate_3p3v` (so a thin-oxide native gate without `Dualgate` extracts as no transistor at all). Accordingly, `array_nnative` is compared three ways: (1) through the curated deck with a `device_map` across all 40 gates and 121 pins; (2) against the **unmodified** PDK `gf180mcu.lvs` runset with the 13 `nfet_03v3_nvt_unofficial` instances omitted, matching all 27 `nfet_06v0_nvt` devices and 82 device-connected nets/pins while failing a 27-device plain 6 V `nfet_06v0` negative control; and (3) against a **locally patched** copy of `gf180mcu.lvs` that derives `ngate_nat_lv_unofficial = ngate_lv_n_dw.and(nat).not(nmos_exclude_)` as `nfet_03v3_nvt_unofficial` (**not a PDK device**), matching 13 `nfet_03v3_nvt_unofficial` at their exact target W/L and 27 `nfet_06v0_nvt` across all 121 nets and pins while failing an all-`nfet_06v0_nvt` 40-device negative control with 13 unmatched devices per side. [Evidence](verification.json) · [Unmodified runset match](array_nnative.lvs-runset.json) · [Plain 6 V control](array_nnative.lvs-runset-plain6v.json) · [Patched runset match](array_nnative.lvs-runset-patched.json) · [Patched all-6 V control](array_nnative.lvs-runset-patched-all6v.json)

## Codes

Status of every array code. The 113 entries without a NIST I–V trace (all of `nthick`, all of `pthick` and `pthin/17_6`) are built as the map requires and marked **none**; `verify.py --nist-archive` derives the set from the archive's `transistormodule` files and checks it against the map's statement. A code that is not DRC-clean and LVS-matched at the 2026-12-09 freeze is recorded here as `cut` with its reason and keeps its reserved code; none is cut today.

<!-- codes:begin -->

| Code | NIST module / specimen | GF180 device | Drawn W × L (µm) | Pins D, G, S, B | NIST I–V trace | Status |
|---:|---|---|---|---|---|---|
| 1 | nthin/1_1 | nfet_03v3 | 0.36 × 0.28 | c001_D, c001_G, c001_S, VSS | yes | built |
| 2 | nthin/1_2 | nfet_03v3 | 0.39 × 0.28 | c002_D, c002_G, c002_S, VSS | yes | built |
| 3 | nthin/1_3 | nfet_03v3 | 0.42 × 0.28 | c003_D, c003_G, c003_S, VSS | yes | built |
| 4 | nthin/1_4 | nfet_03v3 | 0.42 × 0.31 | c004_D, c004_G, c004_S, VSS | yes | built |
| 5 | nthin/1_5 | nfet_03v3 | 0.42 × 0.38 | c005_D, c005_G, c005_S, VSS | yes | built |
| 6 | nthin/1_6 | nfet_03v3 | 0.42 × 0.63 | c006_D, c006_G, c006_S, VSS | yes | built |
| 7 | nthin/1_7 | nfet_03v3 | 0.42 × 1.13 | c007_D, c007_G, c007_S, VSS | yes | built |
| 8 | nthin/1_8 | nfet_03v3 | 0.42 × 2.13 | c008_D, c008_G, c008_S, VSS | yes | built |
| 9 | nthin/2_1 | nfet_03v3 | 0.42 × 4.13 | c009_D, c009_G, c009_S, VSS | yes | built |
| 10 | nthin/2_2 | nfet_03v3 | 0.42 × 8.13 | c010_D, c010_G, c010_S, VSS | yes | built |
| 11 | nthin/2_3 | nfet_03v3 | 0.42 × 20.13 | c011_D, c011_G, c011_S, VSS | yes | built |
| 12 | nthin/2_4 | nfet_03v3 | 0.52 × 0.28 | c012_D, c012_G, c012_S, VSS | yes | built |
| 13 | nthin/2_5 | nfet_03v3 | 0.54 × 0.28 | c013_D, c013_G, c013_S, VSS | yes | built |
| 14 | nthin/2_6 | nfet_03v3 | 0.54 × 0.31 | c014_D, c014_G, c014_S, VSS | yes | built |
| 15 | nthin/2_7 | nfet_03v3 | 0.55 × 0.28 | c015_D, c015_G, c015_S, VSS | yes | built |
| 16 | nthin/2_8 | nfet_03v3 | 0.55 × 0.38 | c016_D, c016_G, c016_S, VSS | yes | built |
| 17 | nthin/3_1 | nfet_03v3 | 0.55 × 0.63 | c017_D, c017_G, c017_S, VSS | yes | built |
| 18 | nthin/3_2 | nfet_03v3 | 0.55 × 1.13 | c018_D, c018_G, c018_S, VSS | yes | built |
| 19 | nthin/3_3 | nfet_03v3 | 0.55 × 2.13 | c019_D, c019_G, c019_S, VSS | yes | built |
| 20 | nthin/3_4 | nfet_03v3 | 0.55 × 4.13 | c020_D, c020_G, c020_S, VSS | yes | built |
| 21 | nthin/3_5 | nfet_03v3 | 0.55 × 8.13 | c021_D, c021_G, c021_S, VSS | yes | built |
| 22 | nthin/3_6 | nfet_03v3 | 0.6 × 0.28 | c022_D, c022_G, c022_S, VSS | yes | built |
| 23 | nthin/3_7 | nfet_03v3 | 0.61 × 0.28 | c023_D, c023_G, c023_S, VSS | yes | built |
| 24 | nthin/3_8 | nfet_03v3 | 0.61 × 0.38 | c024_D, c024_G, c024_S, VSS | yes | built |
| 25 | nthin/4_1 | nfet_03v3 | 0.64 × 0.28 | c025_D, c025_G, c025_S, VSS | yes | built |
| 26 | nthin/4_2 | nfet_03v3 | 0.65 × 0.28 | c026_D, c026_G, c026_S, VSS | yes | built |
| 27 | nthin/4_3 | nfet_03v3 | 0.65 × 0.31 | c027_D, c027_G, c027_S, VSS | yes | built |
| 28 | nthin/4_4 | nfet_03v3 | 0.65 × 0.38 | c028_D, c028_G, c028_S, VSS | yes | built |
| 29 | nthin/4_5 | nfet_03v3 | 0.65 × 0.63 | c029_D, c029_G, c029_S, VSS | yes | built |
| 30 | nthin/4_6 | nfet_03v3 | 0.65 × 1.13 | c030_D, c030_G, c030_S, VSS | yes | built |
| 31 | nthin/4_7 | nfet_03v3 | 0.65 × 2.13 | c031_D, c031_G, c031_S, VSS | yes | built |
| 32 | nthin/4_8 | nfet_03v3 | 0.65 × 4.13 | c032_D, c032_G, c032_S, VSS | yes | built |
| 33 | nthin/5_1 | nfet_03v3 | 0.65 × 8.13 | c033_D, c033_G, c033_S, VSS | yes | built |
| 34 | nthin/5_2 | nfet_03v3 | 0.65 × 20.13 | c034_D, c034_G, c034_S, VSS | yes | built |
| 35 | nthin/5_3 | nfet_03v3 | 0.74 × 0.28 | c035_D, c035_G, c035_S, VSS | yes | built |
| 36 | nthin/5_4 | nfet_03v3 | 0.74 × 0.38 | c036_D, c036_G, c036_S, VSS | yes | built |
| 37 | nthin/5_5 | nfet_03v3 | 0.74 × 8.13 | c037_D, c037_G, c037_S, VSS | yes | built |
| 38 | nthin/5_6 | nfet_03v3 | 0.84 × 0.28 | c038_D, c038_G, c038_S, VSS | yes | built |
| 39 | nthin/5_7 | nfet_03v3 | 1 × 0.28 | c039_D, c039_G, c039_S, VSS | yes | built |
| 40 | nthin/5_8 | nfet_03v3 | 1 × 0.31 | c040_D, c040_G, c040_S, VSS | yes | built |
| 41 | nthin/6_1 | nfet_03v3 | 1 × 0.38 | c041_D, c041_G, c041_S, VSS | yes | built |
| 42 | nthin/6_2 | nfet_03v3 | 1 × 1.13 | c042_D, c042_G, c042_S, VSS | yes | built |
| 43 | nthin/6_3 | nfet_03v3 | 1 × 2.13 | c043_D, c043_G, c043_S, VSS | yes | built |
| 44 | nthin/6_4 | nfet_03v3 | 1 × 4.13 | c044_D, c044_G, c044_S, VSS | yes | built |
| 45 | nthin/6_5 | nfet_03v3 | 1 × 8.13 | c045_D, c045_G, c045_S, VSS | yes | built |
| 46 | nthin/6_6 | nfet_03v3 | 1.26 × 0.28 | c046_D, c046_G, c046_S, VSS | yes | built |
| 47 | nthin/6_7 | nfet_03v3 | 1.68 × 0.28 | c047_D, c047_G, c047_S, VSS | yes | built |
| 48 | nthin/6_8 | nfet_03v3 | 1.68 × 0.31 | c048_D, c048_G, c048_S, VSS | yes | built |
| 49 | nthin/7_1 | nfet_03v3 | 1.68 × 0.38 | c049_D, c049_G, c049_S, VSS | yes | built |
| 50 | nthin/7_2 | nfet_03v3 | 1.68 × 1.13 | c050_D, c050_G, c050_S, VSS | yes | built |
| 51 | nthin/7_3 | nfet_03v3 | 1.68 × 2.13 | c051_D, c051_G, c051_S, VSS | yes | built |
| 52 | nthin/7_4 | nfet_03v3 | 1.68 × 4.13 | c052_D, c052_G, c052_S, VSS | yes | built |
| 53 | nthin/7_5 | nfet_03v3 | 1.68 × 8.13 | c053_D, c053_G, c053_S, VSS | yes | built |
| 54 | nthin/7_6 | nfet_03v3 | 1.68 × 20.13 | c054_D, c054_G, c054_S, VSS | yes | built |
| 55 | nthin/7_7 | nfet_03v3 | 2 × 0.28 | c055_D, c055_G, c055_S, VSS | yes | built |
| 56 | nthin/7_8 | nfet_03v3 | 3 × 0.28 | c056_D, c056_G, c056_S, VSS | yes | built |
| 57 | nthin/8_1 | nfet_03v3 | 3 × 0.31 | c057_D, c057_G, c057_S, VSS | yes | built |
| 58 | nthin/8_2 | nfet_03v3 | 3 × 0.38 | c058_D, c058_G, c058_S, VSS | yes | built |
| 59 | nthin/8_3 | nfet_03v3 | 3 × 0.63 | c059_D, c059_G, c059_S, VSS | yes | built |
| 60 | nthin/8_4 | nfet_03v3 | 3 × 1.13 | c060_D, c060_G, c060_S, VSS | yes | built |
| 61 | nthin/8_5 | nfet_03v3 | 3 × 2.13 | c061_D, c061_G, c061_S, VSS | yes | built |
| 62 | nthin/8_6 | nfet_03v3 | 3 × 4.13 | c062_D, c062_G, c062_S, VSS | yes | built |
| 63 | nthin/8_7 | nfet_03v3 | 3 × 8.13 | c063_D, c063_G, c063_S, VSS | yes | built |
| 64 | nthin/8_8 | nfet_03v3 | 5 × 0.28 | c064_D, c064_G, c064_S, VSS | yes | built |
| 65 | nthin/9_1 | nfet_03v3 | 5 × 0.31 | c065_D, c065_G, c065_S, VSS | yes | built |
| 66 | nthin/9_2 | nfet_03v3 | 5 × 0.38 | c066_D, c066_G, c066_S, VSS | yes | built |
| 67 | nthin/9_3 | nfet_03v3 | 5 × 0.63 | c067_D, c067_G, c067_S, VSS | yes | built |
| 68 | nthin/9_4 | nfet_03v3 | 5 × 1.13 | c068_D, c068_G, c068_S, VSS | yes | built |
| 69 | nthin/9_5 | nfet_03v3 | 5 × 2.13 | c069_D, c069_G, c069_S, VSS | yes | built |
| 70 | nthin/9_6 | nfet_03v3 | 5 × 4.13 | c070_D, c070_G, c070_S, VSS | yes | built |
| 71 | nthin/9_7 | nfet_03v3 | 5 × 8.13 | c071_D, c071_G, c071_S, VSS | yes | built |
| 72 | nthin/9_8 | nfet_03v3 | 7 × 0.28 | c072_D, c072_G, c072_S, VSS | yes | built |
| 73 | nthin/10_1 | nfet_03v3 | 7 × 0.31 | c073_D, c073_G, c073_S, VSS | yes | built |
| 74 | nthin/10_2 | nfet_03v3 | 7 × 0.38 | c074_D, c074_G, c074_S, VSS | yes | built |
| 75 | nthin/10_3 | nfet_03v3 | 7 × 0.63 | c075_D, c075_G, c075_S, VSS | yes | built |
| 76 | nthin/10_4 | nfet_03v3 | 7 × 1.13 | c076_D, c076_G, c076_S, VSS | yes | built |
| 77 | nthin/10_5 | nfet_03v3 | 7 × 2.13 | c077_D, c077_G, c077_S, VSS | yes | built |
| 78 | nthin/10_6 | nfet_03v3 | 7 × 4.13 | c078_D, c078_G, c078_S, VSS | yes | built |
| 79 | nthin/10_7 | nfet_03v3 | 7 × 8.13 | c079_D, c079_G, c079_S, VSS | yes | built |
| 80 | nthin/10_8 | nfet_03v3 | 7 × 20.13 | c080_D, c080_G, c080_S, VSS | yes | built |
| 81 | pthin/11_1 | pfet_03v3 | 0.42 × 0.28 | c081_D, c081_G, c081_S, c081_B | yes | built |
| 82 | pthin/11_2 | pfet_03v3 | 0.42 × 0.31 | c082_D, c082_G, c082_S, c082_B | yes | built |
| 83 | pthin/11_3 | pfet_03v3 | 0.42 × 0.38 | c083_D, c083_G, c083_S, c083_B | yes | built |
| 84 | pthin/11_4 | pfet_03v3 | 0.42 × 0.63 | c084_D, c084_G, c084_S, c084_B | yes | built |
| 85 | pthin/11_5 | pfet_03v3 | 0.42 × 1.13 | c085_D, c085_G, c085_S, c085_B | yes | built |
| 86 | pthin/11_6 | pfet_03v3 | 0.42 × 2.13 | c086_D, c086_G, c086_S, c086_B | yes | built |
| 87 | pthin/11_7 | pfet_03v3 | 0.42 × 4.13 | c087_D, c087_G, c087_S, c087_B | yes | built |
| 88 | pthin/11_8 | pfet_03v3 | 0.42 × 8.13 | c088_D, c088_G, c088_S, c088_B | yes | built |
| 89 | pthin/12_1 | pfet_03v3 | 0.42 × 20.13 | c089_D, c089_G, c089_S, c089_B | yes | built |
| 90 | pthin/12_2 | pfet_03v3 | 0.55 × 0.28 | c090_D, c090_G, c090_S, c090_B | yes | built |
| 91 | pthin/12_3 | pfet_03v3 | 0.55 × 0.38 | c091_D, c091_G, c091_S, c091_B | yes | built |
| 92 | pthin/12_4 | pfet_03v3 | 0.55 × 0.63 | c092_D, c092_G, c092_S, c092_B | yes | built |
| 93 | pthin/12_5 | pfet_03v3 | 0.55 × 1.13 | c093_D, c093_G, c093_S, c093_B | yes | built |
| 94 | pthin/12_6 | pfet_03v3 | 0.55 × 2.13 | c094_D, c094_G, c094_S, c094_B | yes | built |
| 95 | pthin/12_7 | pfet_03v3 | 0.55 × 4.13 | c095_D, c095_G, c095_S, c095_B | yes | built |
| 96 | pthin/12_8 | pfet_03v3 | 0.55 × 8.13 | c096_D, c096_G, c096_S, c096_B | yes | built |
| 97 | pthin/13_1 | pfet_03v3 | 0.55 × 20.13 | c097_D, c097_G, c097_S, c097_B | yes | built |
| 98 | pthin/13_2 | pfet_03v3 | 0.64 × 0.28 | c098_D, c098_G, c098_S, c098_B | yes | built |
| 99 | pthin/13_3 | pfet_03v3 | 0.64 × 0.31 | c099_D, c099_G, c099_S, c099_B | yes | built |
| 100 | pthin/13_4 | pfet_03v3 | 0.64 × 0.38 | c100_D, c100_G, c100_S, c100_B | yes | built |
| 101 | pthin/13_5 | pfet_03v3 | 0.64 × 0.63 | c101_D, c101_G, c101_S, c101_B | yes | built |
| 102 | pthin/13_6 | pfet_03v3 | 0.64 × 1.13 | c102_D, c102_G, c102_S, c102_B | yes | built |
| 103 | pthin/13_7 | pfet_03v3 | 0.64 × 4.13 | c103_D, c103_G, c103_S, c103_B | yes | built |
| 104 | pthin/13_8 | pfet_03v3 | 0.64 × 20.13 | c104_D, c104_G, c104_S, c104_B | yes | built |
| 105 | pthin/14_1 | pfet_03v3 | 0.84 × 0.28 | c105_D, c105_G, c105_S, c105_B | yes | built |
| 106 | pthin/14_2 | pfet_03v3 | 1 × 0.28 | c106_D, c106_G, c106_S, c106_B | yes | built |
| 107 | pthin/14_3 | pfet_03v3 | 1 × 0.31 | c107_D, c107_G, c107_S, c107_B | yes | built |
| 108 | pthin/14_4 | pfet_03v3 | 1 × 0.38 | c108_D, c108_G, c108_S, c108_B | yes | built |
| 109 | pthin/14_5 | pfet_03v3 | 1 × 0.63 | c109_D, c109_G, c109_S, c109_B | yes | built |
| 110 | pthin/14_6 | pfet_03v3 | 1 × 1.13 | c110_D, c110_G, c110_S, c110_B | yes | built |
| 111 | pthin/14_7 | pfet_03v3 | 1 × 2.13 | c111_D, c111_G, c111_S, c111_B | yes | built |
| 112 | pthin/14_8 | pfet_03v3 | 1 × 4.13 | c112_D, c112_G, c112_S, c112_B | yes | built |
| 113 | pthin/15_1 | pfet_03v3 | 1 × 8.13 | c113_D, c113_G, c113_S, c113_B | yes | built |
| 114 | pthin/15_2 | pfet_03v3 | 1.26 × 0.28 | c114_D, c114_G, c114_S, c114_B | yes | built |
| 115 | pthin/15_3 | pfet_03v3 | 1.26 × 1.13 | c115_D, c115_G, c115_S, c115_B | yes | built |
| 116 | pthin/15_4 | pfet_03v3 | 1.26 × 20.13 | c116_D, c116_G, c116_S, c116_B | yes | built |
| 117 | pthin/15_5 | pfet_03v3 | 1.65 × 0.28 | c117_D, c117_G, c117_S, c117_B | yes | built |
| 118 | pthin/15_6 | pfet_03v3 | 1.68 × 0.28 | c118_D, c118_G, c118_S, c118_B | yes | built |
| 119 | pthin/15_7 | pfet_03v3 | 1.68 × 0.31 | c119_D, c119_G, c119_S, c119_B | yes | built |
| 120 | pthin/15_8 | pfet_03v3 | 1.68 × 0.38 | c120_D, c120_G, c120_S, c120_B | yes | built |
| 121 | pthin/16_1 | pfet_03v3 | 1.68 × 0.63 | c121_D, c121_G, c121_S, c121_B | yes | built |
| 122 | pthin/16_2 | pfet_03v3 | 1.68 × 1.13 | c122_D, c122_G, c122_S, c122_B | yes | built |
| 123 | pthin/16_3 | pfet_03v3 | 1.68 × 4.13 | c123_D, c123_G, c123_S, c123_B | yes | built |
| 124 | pthin/16_4 | pfet_03v3 | 1.68 × 8.13 | c124_D, c124_G, c124_S, c124_B | yes | built |
| 125 | pthin/16_5 | pfet_03v3 | 1.68 × 20.13 | c125_D, c125_G, c125_S, c125_B | yes | built |
| 126 | pthin/16_6 | pfet_03v3 | 2 × 0.28 | c126_D, c126_G, c126_S, c126_B | yes | built |
| 127 | pthin/16_7 | pfet_03v3 | 3 × 0.28 | c127_D, c127_G, c127_S, c127_B | yes | built |
| 128 | pthin/16_8 | pfet_03v3 | 3 × 0.31 | c128_D, c128_G, c128_S, c128_B | yes | built |
| 129 | pthin/17_1 | pfet_03v3 | 3 × 0.38 | c129_D, c129_G, c129_S, c129_B | yes | built |
| 130 | pthin/17_2 | pfet_03v3 | 3 × 0.63 | c130_D, c130_G, c130_S, c130_B | yes | built |
| 131 | pthin/17_3 | pfet_03v3 | 3 × 1.13 | c131_D, c131_G, c131_S, c131_B | yes | built |
| 132 | pthin/17_4 | pfet_03v3 | 3 × 2.13 | c132_D, c132_G, c132_S, c132_B | yes | built |
| 133 | pthin/17_5 | pfet_03v3 | 3 × 4.13 | c133_D, c133_G, c133_S, c133_B | yes | built |
| 134 | pthin/17_6 | pfet_03v3 | 3 × 8.13 | c134_D, c134_G, c134_S, c134_B | **none** | built |
| 135 | pthin/17_7 | pfet_03v3 | 3 × 20.13 | c135_D, c135_G, c135_S, c135_B | yes | built |
| 136 | pthin/17_8 | pfet_03v3 | 5 × 0.28 | c136_D, c136_G, c136_S, c136_B | yes | built |
| 137 | pthin/18_1 | pfet_03v3 | 5 × 0.31 | c137_D, c137_G, c137_S, c137_B | yes | built |
| 138 | pthin/18_2 | pfet_03v3 | 5 × 0.38 | c138_D, c138_G, c138_S, c138_B | yes | built |
| 139 | pthin/18_3 | pfet_03v3 | 5 × 0.63 | c139_D, c139_G, c139_S, c139_B | yes | built |
| 140 | pthin/18_4 | pfet_03v3 | 5 × 1.13 | c140_D, c140_G, c140_S, c140_B | yes | built |
| 141 | pthin/18_5 | pfet_03v3 | 5 × 2.13 | c141_D, c141_G, c141_S, c141_B | yes | built |
| 142 | pthin/18_6 | pfet_03v3 | 5 × 4.13 | c142_D, c142_G, c142_S, c142_B | yes | built |
| 143 | pthin/18_7 | pfet_03v3 | 5 × 8.13 | c143_D, c143_G, c143_S, c143_B | yes | built |
| 144 | pthin/18_8 | pfet_03v3 | 7 × 0.28 | c144_D, c144_G, c144_S, c144_B | yes | built |
| 145 | pthin/19_1 | pfet_03v3 | 7 × 0.31 | c145_D, c145_G, c145_S, c145_B | yes | built |
| 146 | pthin/19_2 | pfet_03v3 | 7 × 0.38 | c146_D, c146_G, c146_S, c146_B | yes | built |
| 147 | pthin/19_3 | pfet_03v3 | 7 × 0.63 | c147_D, c147_G, c147_S, c147_B | yes | built |
| 148 | pthin/19_4 | pfet_03v3 | 7 × 1.13 | c148_D, c148_G, c148_S, c148_B | yes | built |
| 149 | pthin/19_5 | pfet_03v3 | 7 × 2.13 | c149_D, c149_G, c149_S, c149_B | yes | built |
| 150 | pthin/19_6 | pfet_03v3 | 7 × 4.13 | c150_D, c150_G, c150_S, c150_B | yes | built |
| 151 | pthin/19_7 | pfet_03v3 | 7 × 8.13 | c151_D, c151_G, c151_S, c151_B | yes | built |
| 152 | pthin/19_8 | pfet_03v3 | 7 × 20.13 | c152_D, c152_G, c152_S, c152_B | yes | built |
| 153 | nthin_lvt/20_1 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 154 | nthin_lvt/20_2 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 155 | nthin_lvt/20_3 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 156 | nthin_lvt/20_4 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 157 | nthin_lvt/20_5 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 158 | nthin_lvt/20_6 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 159 | nthin_lvt/20_7 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 160 | nthin_lvt/20_8 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 161 | nthin_lvt/21_1 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 162 | nthin_lvt/21_2 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 163 | nthin_lvt/21_3 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 164 | nthin_lvt/21_4 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 165 | nthin_lvt/21_5 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 166 | nthin_lvt/21_6 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 167 | nthin_lvt/21_7 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 168 | nthin_lvt/21_8 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 169 | nthin_lvt/22_1 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 170 | nthin_lvt/22_2 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 171 | nthin_lvt/22_3 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 172 | nthin_lvt/22_4 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 173 | nthin_lvt/22_5 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 174 | nthin_lvt/22_6 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 175 | nthin_lvt/22_7 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 176 | nthin_lvt/22_8 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 177 | nthin_lvt/23_1 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 178 | nthin_lvt/23_2 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 179 | nthin_lvt/23_3 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 180 | nthin_lvt/23_4 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 181 | nthin_lvt/23_5 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 182 | nthin_lvt/23_6 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 183 | nthin_lvt/23_7 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 184 | nthin_lvt/23_8 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 185 | nthin_lvt/24_1 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 186 | nthin_lvt/24_2 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 187 | nthin_lvt/24_3 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 188 | nthin_lvt/24_4 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 189 | nthin_lvt/24_5 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 190 | nthin_lvt/24_6 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 191 | nthin_lvt/24_7 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 192 | nthin_lvt/24_8 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 193 | nthin_lvt/25_1 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 194 | nthin_lvt/25_2 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 195 | nthin_lvt/25_3 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 196 | nthin_lvt/25_4 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 197 | nthin_lvt/25_5 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 198 | nthin_lvt/25_6 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 199 | nthin_lvt/25_7 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 200 | nthin_lvt/25_8 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 201 | nthin_lvt/26_1 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 202 | nthin_lvt/26_2 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 203 | nthin_lvt/26_3 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 204 | nthin_lvt/26_4 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 205 | nthin_lvt/26_5 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 206 | nthin_lvt/26_6 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 207 | nthin_lvt/26_7 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 208 | nthin_lvt/26_8 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 209 | pthin_lvt/27_1 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 210 | pthin_lvt/27_2 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 211 | pthin_lvt/27_3 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 212 | pthin_lvt/27_4 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 213 | pthin_lvt/27_5 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 214 | pthin_lvt/27_6 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 215 | pthin_lvt/27_7 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 216 | pthin_lvt/27_8 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 217 | pthin_lvt/28_1 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 218 | pthin_lvt/28_2 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 219 | pthin_lvt/28_3 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 220 | pthin_lvt/28_4 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 221 | pthin_lvt/28_5 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 222 | pthin_lvt/28_6 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 223 | pthin_lvt/28_7 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 224 | pthin_lvt/28_8 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 225 | pthin_lvt/29_1 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 226 | pthin_lvt/29_2 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 227 | pthin_lvt/29_3 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 228 | pthin_lvt/29_4 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 229 | pthin_lvt/29_5 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 230 | pthin_lvt/29_6 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 231 | pthin_lvt/29_7 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 232 | pthin_lvt/29_8 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 233 | pthin_lvt/30_1 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 234 | pthin_lvt/30_2 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 235 | pthin_lvt/30_3 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 236 | pthin_lvt/30_4 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 237 | pthin_lvt/30_5 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 238 | pthin_lvt/30_6 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 239 | pthin_lvt/30_7 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 240 | pthin_lvt/30_8 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 241 | pthin_lvt/31_1 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 242 | pthin_lvt/31_2 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 243 | pthin_lvt/31_3 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 244 | pthin_lvt/31_4 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 245 | pthin_lvt/31_5 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 246 | pthin_lvt/31_6 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 247 | pthin_lvt/31_7 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 248 | pthin_lvt/31_8 | — | — | — | n/a | dropped: no matching threshold-implant option for this structure in GF180D |
| 249 | nthick/32_1 | nfet_06v0 | 0.5 × 0.7 | c249_D, c249_G, c249_S, VSS | **none** | built |
| 250 | nthick/32_2 | nfet_06v0 | 0.5 × 1.03 | c250_D, c250_G, c250_S, VSS | **none** | built |
| 251 | nthick/32_3 | nfet_06v0 | 0.5 × 1.28 | c251_D, c251_G, c251_S, VSS | **none** | built |
| 252 | nthick/32_4 | nfet_06v0 | 0.5 × 1.78 | c252_D, c252_G, c252_S, VSS | **none** | built |
| 253 | nthick/32_5 | nfet_06v0 | 0.5 × 3.28 | c253_D, c253_G, c253_S, VSS | **none** | built |
| 254 | nthick/32_6 | nfet_06v0 | 0.5 × 5.28 | c254_D, c254_G, c254_S, VSS | **none** | built |
| 255 | nthick/32_7 | nfet_06v0 | 0.5 × 7.28 | c255_D, c255_G, c255_S, VSS | **none** | built |
| 256 | nthick/32_8 | nfet_06v0 | 0.5 × 10.28 | c256_D, c256_G, c256_S, VSS | **none** | built |
| 257 | nthick/33_1 | nfet_06v0 | 0.5 × 15.28 | c257_D, c257_G, c257_S, VSS | **none** | built |
| 258 | nthick/33_2 | nfet_06v0 | 0.5 × 20.28 | c258_D, c258_G, c258_S, VSS | **none** | built |
| 259 | nthick/33_3 | nfet_06v0 | 0.6 × 0.7 | c259_D, c259_G, c259_S, VSS | **none** | built |
| 260 | nthick/33_4 | nfet_06v0 | 0.6 × 0.98 | c260_D, c260_G, c260_S, VSS | **none** | built |
| 261 | nthick/33_5 | nfet_06v0 | 0.6 × 1.28 | c261_D, c261_G, c261_S, VSS | **none** | built |
| 262 | nthick/33_6 | nfet_06v0 | 0.6 × 3.28 | c262_D, c262_G, c262_S, VSS | **none** | built |
| 263 | nthick/33_7 | nfet_06v0 | 0.6 × 5.28 | c263_D, c263_G, c263_S, VSS | **none** | built |
| 264 | nthick/33_8 | nfet_06v0 | 0.6 × 15.28 | c264_D, c264_G, c264_S, VSS | **none** | built |
| 265 | nthick/34_1 | nfet_06v0 | 0.6 × 20.28 | c265_D, c265_G, c265_S, VSS | **none** | built |
| 266 | nthick/34_2 | nfet_06v0 | 0.8 × 0.7 | c266_D, c266_G, c266_S, VSS | **none** | built |
| 267 | nthick/34_3 | nfet_06v0 | 0.8 × 1.03 | c267_D, c267_G, c267_S, VSS | **none** | built |
| 268 | nthick/34_4 | nfet_06v0 | 0.8 × 1.28 | c268_D, c268_G, c268_S, VSS | **none** | built |
| 269 | nthick/34_5 | nfet_06v0 | 0.8 × 1.78 | c269_D, c269_G, c269_S, VSS | **none** | built |
| 270 | nthick/34_6 | nfet_06v0 | 0.8 × 5.28 | c270_D, c270_G, c270_S, VSS | **none** | built |
| 271 | nthick/34_7 | nfet_06v0 | 1 × 0.7 | c271_D, c271_G, c271_S, VSS | **none** | built |
| 272 | nthick/34_8 | nfet_06v0 | 1 × 1.03 | c272_D, c272_G, c272_S, VSS | **none** | built |
| 273 | nthick/35_1 | nfet_06v0 | 1 × 1.28 | c273_D, c273_G, c273_S, VSS | **none** | built |
| 274 | nthick/35_2 | nfet_06v0 | 1 × 1.78 | c274_D, c274_G, c274_S, VSS | **none** | built |
| 275 | nthick/35_3 | nfet_06v0 | 1 × 3.28 | c275_D, c275_G, c275_S, VSS | **none** | built |
| 276 | nthick/35_4 | nfet_06v0 | 1 × 5.28 | c276_D, c276_G, c276_S, VSS | **none** | built |
| 277 | nthick/35_5 | nfet_06v0 | 1 × 7.28 | c277_D, c277_G, c277_S, VSS | **none** | built |
| 278 | nthick/35_6 | nfet_06v0 | 1 × 10.28 | c278_D, c278_G, c278_S, VSS | **none** | built |
| 279 | nthick/35_7 | nfet_06v0 | 1 × 20.28 | c279_D, c279_G, c279_S, VSS | **none** | built |
| 280 | nthick/35_8 | nfet_06v0 | 2 × 0.7 | c280_D, c280_G, c280_S, VSS | **none** | built |
| 281 | nthick/36_1 | nfet_06v0 | 2 × 1.03 | c281_D, c281_G, c281_S, VSS | **none** | built |
| 282 | nthick/36_2 | nfet_06v0 | 2 × 1.28 | c282_D, c282_G, c282_S, VSS | **none** | built |
| 283 | nthick/36_3 | nfet_06v0 | 2 × 1.78 | c283_D, c283_G, c283_S, VSS | **none** | built |
| 284 | nthick/36_4 | nfet_06v0 | 2 × 3.28 | c284_D, c284_G, c284_S, VSS | **none** | built |
| 285 | nthick/36_5 | nfet_06v0 | 2 × 5.28 | c285_D, c285_G, c285_S, VSS | **none** | built |
| 286 | nthick/36_6 | nfet_06v0 | 2 × 7.28 | c286_D, c286_G, c286_S, VSS | **none** | built |
| 287 | nthick/36_7 | nfet_06v0 | 4 × 0.7 | c287_D, c287_G, c287_S, VSS | **none** | built |
| 288 | nthick/36_8 | nfet_06v0 | 4 × 1.03 | c288_D, c288_G, c288_S, VSS | **none** | built |
| 289 | nthick/37_1 | nfet_06v0 | 4 × 1.28 | c289_D, c289_G, c289_S, VSS | **none** | built |
| 290 | nthick/37_2 | nfet_06v0 | 4 × 1.78 | c290_D, c290_G, c290_S, VSS | **none** | built |
| 291 | nthick/37_3 | nfet_06v0 | 4 × 3.28 | c291_D, c291_G, c291_S, VSS | **none** | built |
| 292 | nthick/37_4 | nfet_06v0 | 4 × 5.28 | c292_D, c292_G, c292_S, VSS | **none** | built |
| 293 | nthick/37_5 | nfet_06v0 | 4 × 7.28 | c293_D, c293_G, c293_S, VSS | **none** | built |
| 294 | nthick/37_6 | nfet_06v0 | 8 × 0.7 | c294_D, c294_G, c294_S, VSS | **none** | built |
| 295 | nthick/37_7 | nfet_06v0 | 8 × 1.28 | c295_D, c295_G, c295_S, VSS | **none** | built |
| 296 | nthick/37_8 | nfet_06v0 | 8 × 3.28 | c296_D, c296_G, c296_S, VSS | **none** | built |
| 297 | nthick/38_1 | nfet_06v0 | 8 × 5.28 | c297_D, c297_G, c297_S, VSS | **none** | built |
| 298 | nthick/38_2 | nfet_06v0 | 8 × 7.28 | c298_D, c298_G, c298_S, VSS | **none** | built |
| 299 | nthick/38_3 | nfet_06v0 | 8 × 10.28 | c299_D, c299_G, c299_S, VSS | **none** | built |
| 300 | nthick/38_4 | nfet_06v0 | 8 × 20.28 | c300_D, c300_G, c300_S, VSS | **none** | built |
| 301 | nthick/38_5 | nfet_06v0 | 20 × 0.7 | c301_D, c301_G, c301_S, VSS | **none** | built |
| 302 | nthick/38_6 | nfet_06v0 | 20 × 1.78 | c302_D, c302_G, c302_S, VSS | **none** | built |
| 303 | nthick/38_7 | nfet_06v0 | 20 × 10.28 | c303_D, c303_G, c303_S, VSS | **none** | built |
| 304 | nthick/38_8 | nfet_06v0 | 20 × 20.28 | c304_D, c304_G, c304_S, VSS | **none** | built |
| 305 | pthick/39_1 | pfet_06v0 | 0.5 × 0.55 | c305_D, c305_G, c305_S, c305_B | **none** | built |
| 306 | pthick/39_2 | pfet_06v0 | 0.5 × 0.88 | c306_D, c306_G, c306_S, c306_B | **none** | built |
| 307 | pthick/39_3 | pfet_06v0 | 0.5 × 1.13 | c307_D, c307_G, c307_S, c307_B | **none** | built |
| 308 | pthick/39_4 | pfet_06v0 | 0.5 × 1.63 | c308_D, c308_G, c308_S, c308_B | **none** | built |
| 309 | pthick/39_5 | pfet_06v0 | 0.5 × 3.13 | c309_D, c309_G, c309_S, c309_B | **none** | built |
| 310 | pthick/39_6 | pfet_06v0 | 0.5 × 5.13 | c310_D, c310_G, c310_S, c310_B | **none** | built |
| 311 | pthick/39_7 | pfet_06v0 | 0.5 × 7.13 | c311_D, c311_G, c311_S, c311_B | **none** | built |
| 312 | pthick/39_8 | pfet_06v0 | 0.5 × 10.13 | c312_D, c312_G, c312_S, c312_B | **none** | built |
| 313 | pthick/40_1 | pfet_06v0 | 0.5 × 15.13 | c313_D, c313_G, c313_S, c313_B | **none** | built |
| 314 | pthick/40_2 | pfet_06v0 | 0.5 × 20.13 | c314_D, c314_G, c314_S, c314_B | **none** | built |
| 315 | pthick/40_3 | pfet_06v0 | 0.6 × 0.55 | c315_D, c315_G, c315_S, c315_B | **none** | built |
| 316 | pthick/40_4 | pfet_06v0 | 0.6 × 0.83 | c316_D, c316_G, c316_S, c316_B | **none** | built |
| 317 | pthick/40_5 | pfet_06v0 | 0.6 × 1.13 | c317_D, c317_G, c317_S, c317_B | **none** | built |
| 318 | pthick/40_6 | pfet_06v0 | 0.6 × 3.13 | c318_D, c318_G, c318_S, c318_B | **none** | built |
| 319 | pthick/40_7 | pfet_06v0 | 0.6 × 5.13 | c319_D, c319_G, c319_S, c319_B | **none** | built |
| 320 | pthick/40_8 | pfet_06v0 | 0.6 × 15.13 | c320_D, c320_G, c320_S, c320_B | **none** | built |
| 321 | pthick/41_1 | pfet_06v0 | 0.6 × 20.13 | c321_D, c321_G, c321_S, c321_B | **none** | built |
| 322 | pthick/41_2 | pfet_06v0 | 0.8 × 0.55 | c322_D, c322_G, c322_S, c322_B | **none** | built |
| 323 | pthick/41_3 | pfet_06v0 | 0.8 × 0.88 | c323_D, c323_G, c323_S, c323_B | **none** | built |
| 324 | pthick/41_4 | pfet_06v0 | 0.8 × 1.13 | c324_D, c324_G, c324_S, c324_B | **none** | built |
| 325 | pthick/41_5 | pfet_06v0 | 0.8 × 5.13 | c325_D, c325_G, c325_S, c325_B | **none** | built |
| 326 | pthick/41_6 | pfet_06v0 | 0.8 × 7.13 | c326_D, c326_G, c326_S, c326_B | **none** | built |
| 327 | pthick/41_7 | pfet_06v0 | 1 × 0.55 | c327_D, c327_G, c327_S, c327_B | **none** | built |
| 328 | pthick/41_8 | pfet_06v0 | 1 × 0.88 | c328_D, c328_G, c328_S, c328_B | **none** | built |
| 329 | pthick/42_1 | pfet_06v0 | 1 × 1.13 | c329_D, c329_G, c329_S, c329_B | **none** | built |
| 330 | pthick/42_2 | pfet_06v0 | 1 × 1.63 | c330_D, c330_G, c330_S, c330_B | **none** | built |
| 331 | pthick/42_3 | pfet_06v0 | 1 × 3.13 | c331_D, c331_G, c331_S, c331_B | **none** | built |
| 332 | pthick/42_4 | pfet_06v0 | 1 × 5.13 | c332_D, c332_G, c332_S, c332_B | **none** | built |
| 333 | pthick/42_5 | pfet_06v0 | 1 × 7.13 | c333_D, c333_G, c333_S, c333_B | **none** | built |
| 334 | pthick/42_6 | pfet_06v0 | 1 × 10.13 | c334_D, c334_G, c334_S, c334_B | **none** | built |
| 335 | pthick/42_7 | pfet_06v0 | 1 × 20.13 | c335_D, c335_G, c335_S, c335_B | **none** | built |
| 336 | pthick/42_8 | pfet_06v0 | 2 × 0.55 | c336_D, c336_G, c336_S, c336_B | **none** | built |
| 337 | pthick/43_1 | pfet_06v0 | 2 × 0.88 | c337_D, c337_G, c337_S, c337_B | **none** | built |
| 338 | pthick/43_2 | pfet_06v0 | 2 × 1.13 | c338_D, c338_G, c338_S, c338_B | **none** | built |
| 339 | pthick/43_3 | pfet_06v0 | 2 × 1.63 | c339_D, c339_G, c339_S, c339_B | **none** | built |
| 340 | pthick/43_4 | pfet_06v0 | 2 × 3.13 | c340_D, c340_G, c340_S, c340_B | **none** | built |
| 341 | pthick/43_5 | pfet_06v0 | 2 × 5.13 | c341_D, c341_G, c341_S, c341_B | **none** | built |
| 342 | pthick/43_6 | pfet_06v0 | 2 × 7.13 | c342_D, c342_G, c342_S, c342_B | **none** | built |
| 343 | pthick/43_7 | pfet_06v0 | 4 × 0.55 | c343_D, c343_G, c343_S, c343_B | **none** | built |
| 344 | pthick/43_8 | pfet_06v0 | 4 × 0.88 | c344_D, c344_G, c344_S, c344_B | **none** | built |
| 345 | pthick/44_1 | pfet_06v0 | 4 × 1.63 | c345_D, c345_G, c345_S, c345_B | **none** | built |
| 346 | pthick/44_2 | pfet_06v0 | 4 × 3.13 | c346_D, c346_G, c346_S, c346_B | **none** | built |
| 347 | pthick/44_3 | pfet_06v0 | 4 × 5.13 | c347_D, c347_G, c347_S, c347_B | **none** | built |
| 348 | pthick/44_4 | pfet_06v0 | 4 × 7.13 | c348_D, c348_G, c348_S, c348_B | **none** | built |
| 349 | pthick/44_5 | pfet_06v0 | 8 × 0.55 | c349_D, c349_G, c349_S, c349_B | **none** | built |
| 350 | pthick/44_6 | pfet_06v0 | 8 × 1.13 | c350_D, c350_G, c350_S, c350_B | **none** | built |
| 351 | pthick/44_7 | pfet_06v0 | 8 × 3.13 | c351_D, c351_G, c351_S, c351_B | **none** | built |
| 352 | pthick/44_8 | pfet_06v0 | 8 × 5.13 | c352_D, c352_G, c352_S, c352_B | **none** | built |
| 353 | pthick/45_1 | pfet_06v0 | 8 × 7.13 | c353_D, c353_G, c353_S, c353_B | **none** | built |
| 354 | pthick/45_2 | pfet_06v0 | 8 × 10.13 | c354_D, c354_G, c354_S, c354_B | **none** | built |
| 355 | pthick/45_3 | pfet_06v0 | 8 × 20.13 | c355_D, c355_G, c355_S, c355_B | **none** | built |
| 356 | pthick/45_4 | pfet_06v0 | 20 × 0.55 | c356_D, c356_G, c356_S, c356_B | **none** | built |
| 357 | pthick/45_5 | pfet_06v0 | 20 × 1.13 | c357_D, c357_G, c357_S, c357_B | **none** | built |
| 358 | pthick/45_6 | pfet_06v0 | 20 × 5.13 | c358_D, c358_G, c358_S, c358_B | **none** | built |
| 359 | pthick/45_7 | pfet_06v0 | 20 × 10.13 | c359_D, c359_G, c359_S, c359_B | **none** | built |
| 360 | pthick/45_8 | pfet_06v0 | 20 × 20.13 | c360_D, c360_G, c360_S, c360_B | **none** | built |
| 361 | nnative/46_1 | nfet_06v0_nvt | 0.8 × 1.8 | c361_D, c361_G, c361_S, VSS | yes | built |
| 362 | nnative/46_2 | nfet_06v0_nvt | 0.8 × 2.08 | c362_D, c362_G, c362_S, VSS | yes | built |
| 363 | nnative/46_3 | nfet_06v0_nvt | 0.8 × 2.38 | c363_D, c363_G, c363_S, VSS | yes | built |
| 364 | nnative/46_4 | nfet_06v0_nvt | 0.8 × 3.38 | c364_D, c364_G, c364_S, VSS | yes | built |
| 365 | nnative/46_5 | nfet_06v0_nvt | 0.8 × 5.38 | c365_D, c365_G, c365_S, VSS | yes | built |
| 366 | nnative/46_6 | nfet_06v0_nvt | 0.8 × 9.38 | c366_D, c366_G, c366_S, VSS | yes | built |
| 367 | nnative/46_7 | nfet_06v0_nvt | 0.8 × 21.38 | c367_D, c367_G, c367_S, VSS | yes | built |
| 368 | nnative/46_8 | nfet_03v3_nvt_unofficial | 0.9 × 1.8 | c368_D, c368_G, c368_S, VSS | yes | built |
| 369 | nnative/47_1 | nfet_03v3_nvt_unofficial | 0.9 × 2.08 | c369_D, c369_G, c369_S, VSS | yes | built |
| 370 | nnative/47_2 | nfet_03v3_nvt_unofficial | 0.9 × 2.38 | c370_D, c370_G, c370_S, VSS | yes | built |
| 371 | nnative/47_3 | nfet_03v3_nvt_unofficial | 0.9 × 3.38 | c371_D, c371_G, c371_S, VSS | yes | built |
| 372 | nnative/47_4 | nfet_03v3_nvt_unofficial | 0.9 × 5.38 | c372_D, c372_G, c372_S, VSS | yes | built |
| 373 | nnative/47_5 | nfet_03v3_nvt_unofficial | 0.9 × 9.38 | c373_D, c373_G, c373_S, VSS | yes | built |
| 374 | nnative/47_6 | nfet_06v0_nvt | 1.1 × 1.8 | c374_D, c374_G, c374_S, VSS | yes | built |
| 375 | nnative/47_7 | nfet_06v0_nvt | 1.1 × 2.08 | c375_D, c375_G, c375_S, VSS | yes | built |
| 376 | nnative/47_8 | nfet_06v0_nvt | 1.1 × 2.38 | c376_D, c376_G, c376_S, VSS | yes | built |
| 377 | nnative/48_1 | nfet_06v0_nvt | 1.1 × 3.38 | c377_D, c377_G, c377_S, VSS | yes | built |
| 378 | nnative/48_2 | nfet_06v0_nvt | 1.1 × 5.38 | c378_D, c378_G, c378_S, VSS | yes | built |
| 379 | nnative/48_3 | nfet_06v0_nvt | 1.1 × 9.38 | c379_D, c379_G, c379_S, VSS | yes | built |
| 380 | nnative/48_4 | nfet_06v0_nvt | 1.1 × 21.38 | c380_D, c380_G, c380_S, VSS | yes | built |
| 381 | nnative/48_5 | nfet_06v0_nvt | 1.3 × 1.8 | c381_D, c381_G, c381_S, VSS | yes | built |
| 382 | nnative/48_6 | nfet_06v0_nvt | 1.3 × 2.38 | c382_D, c382_G, c382_S, VSS | yes | built |
| 383 | nnative/48_7 | nfet_06v0_nvt | 1.3 × 2.88 | c383_D, c383_G, c383_S, VSS | yes | built |
| 384 | nnative/48_8 | nfet_06v0_nvt | 1.3 × 3.38 | c384_D, c384_G, c384_S, VSS | yes | built |
| 385 | nnative/49_1 | nfet_06v0_nvt | 1.3 × 5.38 | c385_D, c385_G, c385_S, VSS | yes | built |
| 386 | nnative/49_2 | nfet_06v0_nvt | 1.3 × 9.38 | c386_D, c386_G, c386_S, VSS | yes | built |
| 387 | nnative/49_3 | nfet_03v3_nvt_unofficial | 5.3 × 1.8 | c387_D, c387_G, c387_S, VSS | yes | built |
| 388 | nnative/49_4 | nfet_03v3_nvt_unofficial | 5.3 × 2.08 | c388_D, c388_G, c388_S, VSS | yes | built |
| 389 | nnative/49_5 | nfet_03v3_nvt_unofficial | 5.3 × 2.38 | c389_D, c389_G, c389_S, VSS | yes | built |
| 390 | nnative/49_6 | nfet_03v3_nvt_unofficial | 5.3 × 2.88 | c390_D, c390_G, c390_S, VSS | yes | built |
| 391 | nnative/49_7 | nfet_03v3_nvt_unofficial | 5.3 × 3.38 | c391_D, c391_G, c391_S, VSS | yes | built |
| 392 | nnative/49_8 | nfet_03v3_nvt_unofficial | 5.3 × 5.38 | c392_D, c392_G, c392_S, VSS | yes | built |
| 393 | nnative/50_1 | nfet_03v3_nvt_unofficial | 5.3 × 9.38 | c393_D, c393_G, c393_S, VSS | yes | built |
| 394 | nnative/50_2 | nfet_06v0_nvt | 7.3 × 1.8 | c394_D, c394_G, c394_S, VSS | yes | built |
| 395 | nnative/50_3 | nfet_06v0_nvt | 7.3 × 1.88 | c395_D, c395_G, c395_S, VSS | yes | built |
| 396 | nnative/50_4 | nfet_06v0_nvt | 7.3 × 2.38 | c396_D, c396_G, c396_S, VSS | yes | built |
| 397 | nnative/50_5 | nfet_06v0_nvt | 7.3 × 2.88 | c397_D, c397_G, c397_S, VSS | yes | built |
| 398 | nnative/50_6 | nfet_06v0_nvt | 7.3 × 3.38 | c398_D, c398_G, c398_S, VSS | yes | built |
| 399 | nnative/50_7 | nfet_06v0_nvt | 7.3 × 9.38 | c399_D, c399_G, c399_S, VSS | yes | built |
| 400 | nnative/50_8 | nfet_06v0_nvt | 7.3 × 21.38 | c400_D, c400_G, c400_S, VSS | yes | built |

<!-- codes:end -->

## Replay

Use the gf180mcuD variant of open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, KLayout CLI 0.30.12 on `PATH`, and the pinned KLT 0.9.2. Run from this directory; the generator writes its scratch through a temporary directory only.

```sh
uv run --script generate.py --pdk "$PDK_ROOT/gf180mcuD"
uv run --script generate.py --pdk "$PDK_ROOT/gf180mcuD" --check
uv run --script verify.py --pdk "$PDK_ROOT/gf180mcuD" --nist-archive /tmp/nist-mpw5.zip
```

`--check` rebuilds all five banks into scratch and compares every GDS, reference, socket and `interface.json` byte for byte. `verify.py` without `--record` repeats the 309 DRC runs on both decks, five LVS compares, five swapped-geometry faults and the native-Vt runset pair, and must reproduce the record and the 17 KLT envelopes byte for byte, apart from the host's `klayout -v` string in the record and the PDK search roots klt lists under `provenance.pdk.ambiguous_sources`; a replay writes nothing under this directory, and any envelope that differs from its committed file fails the run. With two workers it takes about eleven minutes on this host. Pass `--record` only to record a new result; it rewrites the envelopes too.

## Bus interface

The selection switches and bus routing (#90) connect to these pads. A macro is origin-aligned with its outline at (0, 0); `interface.json` gives each pin's Metal2 box and every cell's code, model and drawn W/L. The pad grid is one column per macro column, so a switch bank can abut a macro's east edge at the 2.5 µm pitch.

Each macro also carries a `klt.socket/1` descriptor ([`array_nthin.socket.json`](array_nthin.socket.json) and its four siblings), the shape the diode, resistor and ring-oscillator macros publish, so an integrator that enumerates sockets sees the five banks. It is `interface.json`'s pad list in the same order and at the same box centres on `36/10`, with only the names moved onto #90's contract ([`bus-interface.json`](../../layout/selection/bus-interface.json): `naming.dut_pin` filled with `classes.fet.terminals`): `c<code>_D` is `F1_<code>`, `c<code>_G` is `F2_<code>`, `c<code>_S` is `F3_<code>`, `c<code>_B` is `F4_<code>`, and the N-channel `VSS` pad keeps its name. An N-channel code has no `F4_<code>` pad: its body is the substrate, held at VSS through the bank's one `VSS` pad, so the socket lists no body pin for it; since [#133](https://github.com/2AMLogic/gf180-cryo-char/issues/133) the contract agrees, class `fet_substrate` holding `B` in `vss_roles` rather than naming `F4_<code>` for those 176 codes.

The translation lives in the socket only. The stream, the reference netlist and `interface.json` keep the `c<code>_*` labels, so the GDS bytes and the recorded DRC and LVS evidence above are unchanged. `klt socket-check` matches a pin name verbatim against the stream's labels, so it does not pass these five descriptors against the shipped streams; the same descriptor with the `c<code>_*` names at the same coordinates passes, which places every socket position on a drawn label. Relabelling the pads would make them `socket-check`-clean, at the cost of re-recording the evidence; the GDS freezes on 2026-12-09.
