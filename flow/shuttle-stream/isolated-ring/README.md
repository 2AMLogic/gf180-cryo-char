# Oscillator Kelvin paths on the populated carrier

These are checks of one stream, and they write no stream of their own. The stream is the package-power stage, GDS SHA-256 `8aa79a57…` and DEF `a1f9c242…`. A later stage takes that stage as its parent and checks it with `fixture_routes.check_parent` against [its record](../device-carrier/package-power.json).

The placement already installs the isolated-return oscillator bank and straps its guard contact `vsub` to package VSS. The stage that used to replace the bank here, `integrate_ring_return.py`, is removed; it remains in the history at `64548a3`. The carrier probe of the parent stage records what that stage used to read back: 1,188 local and 4,208 substrate pickups, all 5,396 joined when the isolation wells are removed, and `ring_vro` and `ring_vss` as two conductors of nine terminals each. Those figures are in the parent record and are not repeated in this directory.

Three results are new here.

| Check | Result on `8aa79a57…` | Record |
|---|---|---|
| Selected Kelvin paths through the two extracted selector masters | pass at all eight addresses | [return-paths.json](return-paths.json) |
| Nominal start-up bench, 18 runs | sequenced start accepted, simultaneous ramp refused at the four bank-62 addresses | [kelvin-injection.json](kelvin-injection.json) |
| Native antenna deck, 24 rules | **fail**, 13 markers of `ANT.16_i_ANT.4` on net `F1_424` | [antenna.json](antenna.json) |

## Selected Kelvin paths

`check_ring_return.py` cuts selector masters `sw_bank_30` and `sw_bank_62` from the die, extracts them and compares each with its schematic. Bank 30 matches 56 devices, 40 nets and 36 pins, and bank 62 matches 40 devices, 28 nets and 24 pins. With ideal complementary control levels on the extracted transmission gates, each of the eight addresses connects F1 and S1 to `ring_vro` and F2 and S2 to `ring_vss` through two gates per path. Opening one of the four branches leaves its Kelvin partner connected in all 32 cases, and a disabled bank or member reaches no bus. The check uses ideal control levels and the switch list, not a transistor simulation.

Each refusal below was observed on the parent stream. The first four edit the extracted switch list and the fifth draws on the mask.

| Fault | Observed |
|---|---|
| Member gate from `F1_B30` to `F1_482` removed | `Expected two transmission gates between F1 and ring_vro at 482` |
| Gate added from `F1_482` to `F2_482`, switched by `men02` | `Shorted oscillator supply at 482` |
| Every `men02` gate of bank 30 switched by `ben` | `Disabled oscillator 482 reaches a measurement bus` |
| Sense branch `S1_B30` joined to force branch `F1_B30` | `Opening 482 F1 also compromised its Kelvin partner` |
| Metal2 bar between the F1 and S1 pin labels of `sw_bank_30` | `LVS mismatch {'nets': {'layout': 39, 'reference': 40, 'matched': 34}, 'devices': {'layout': 56, 'reference': 56, 'matched': 54}, 'pins': {'layout': 35, 'reference': 36, 'matched': 36}}` |

## Current-mode start-up

The nominal ngspice-46 bench uses the 2,400 transistors extracted from the placed oscillator bank and both extracted selector masters. It holds RO_EN and READ low, leaves the eight oscillator outputs unloaded, and applies 0, +1 and −1 µA across the local rails for 6 µs each. The model uses ideal complementary control levels, 1 TΩ sense inputs, 50 fF at each local supply terminal, typical transistors at 25 °C and no package parasitics.

With logic up at 0.2 µs, the address selected at 1.0–1.05 µs and the 1.4 V fixture bias applied at 2.0–2.2 µs, all eight addresses settle near 1.39995 V at zero test current. Both force leads follow the ±1 µA steps within 0.106 nA and both sense inputs track their terminals within 0.152 µV. With fixed fixture force voltages, the bias across the bank ranges from 1.37167 to 1.42869 V during injection.

When 3.3 V logic and the fixture bias ramp together with the address already selected, the four bank-30 addresses still settle near 1.39995 V. The four bank-62 replicas settle near 0.81505 V and the fixture return carries 61.35 µA, supplied almost entirely by the logic rail. A high-side current reading alone would not show this.

Every measured value equals the earlier record on the superseded stream, to the last digit. Only the stream digest in the file changed.

| Control | Observed |
|---|---|
| Acceptance applied to the simultaneous-ramp runs | `Address 994 settles at 0.81505 V, not the 1.4 V fixture bias` |
| A force current of address 483 moved by 1 nA in the record | `Address 483 force_return_a misses the injected current by 9.086e-10 A` |
| A sense error of address 483 moved by 1 µV in the record | `Address 483 sense_high_error_v is 1.032e-06 V` |
| Bank extracted with KLayout Tools 0.9.2, which lacks the mixed-oxide body rule | `Extracted bank bodies {'nfet_vss': 316, 'nfet_vsub': 892, 'pfet_vprog': 16, 'pfet_vro': 1176} differ from the bank record {'nfet_vss': 1208, 'pfet_vprog': 16, 'pfet_vro': 1176}` |

The last control matters for a replay. An extractor without that rule puts 892 ring NFET bodies on the substrate guard. Before the bench refused such an extraction, it ran on one and reported all eight addresses near 1.39995 V in both start-up orders, hiding the bank-62 result. The bench now compares the extracted body rails with the bank record first.

These results cover disabled rings in a nominal model. Process and temperature corners, an enabled ring, package wiring, physical settling and cryogenic operation are not covered.

## Antenna

The native GF180D antenna deck, 24 rules in deep mode, reports 13 markers of `ANT.16_i_ANT.4` on this stream: Metal3 perimeter area over thin gate oxide above 400. `read_antenna.py` names the DEF wire under each marker. Three markers lie on the Metal3 route of `F1_424`, which joins selector bank 26 to contact `F1_424` of the MOS-capacitor bank. The other ten are 0.38 × 0.36 µm squares inside that bank, on the row of the same contact, where no DEF wire runs.

The same 13 markers, at the same coordinates, are on the passive-bank stream before it, GDS `28d294b6…`. The package-power stage adds only two Metal4 rectangles, so it neither made nor removed them. No repair is attempted here and no rule is waived. The earlier text of this directory said the die passed these 24 rules; no report was recorded for that statement, and it does not hold on this stream.

## Superseded records

The records first committed here described GDS `2f01739c…`, which `integrate_ring_return.py` wrote on the earlier supply repair `bc8e4265…`. That parent was rebuilt when the placement changed to open Kelvin site 481. [superseded.json](superseded.json) keeps the assembly, package and return-path records of that stream as they were measured and says what replaces each.

### Compact placement (not the placement of the die)

[packing.json](packing.json), [packed-footprints.csv](packed-footprints.csv) and the figure below describe an alternative arrangement of the 45 macros. The die does not use it. Routing, pad access and every stream in this repository use the carrier placement, whose macros span 2.8868 × 2.7600 mm. Nothing in the routed chain depends on the compact arrangement.

The record was measured on the superseded stream and is kept as measured. A geometry-only search with MaxRects and CP-SAT fitted the 45 intact, unrotated footprints into 1.5918 × 2.58952 mm with 2.95% open area and at least 4 µm between all 990 pairs. The half-perimeter estimate over 1,363 core-only nets fell from 2.380 m to 1.873 m. The search itself is not in this repository, so the arrangement cannot be regenerated.

On the current stream `check_packing.py` refuses the file with `Incorrect or duplicated placed footprint dut_ro_bank`. The file gives the oscillator bank its 310.41 µm LEF outline. The bank drawn on this stream is 310.06 µm wide and starts 0.35 µm east of its origin; the superseded stream had a Metal2 rectangle at the origin that made the two agree. The other 44 footprints are unchanged. The checker is left as it is.

`check_packing.py` also computes a lower bound on the enclosure of any fixed-orientation arrangement at a given clearance. The superseded record gives 4.065192 mm² against the candidate's 4.121998 mm², at most 1.38% further reduction. The bound is tested on small cases with known answers; it was not recomputed for the current stream, because the checker stops at the footprint.

![Carrier placement and the compact alternative at the same scale, on the superseded stream](../figures/isolated-ring-packing.png)

## Replay

Build the package-power stage first; its two `candidate` files are the inputs. Use KLayout's Python binding 0.30.14 and KLayout Tools at `bf6a337c59b674a192977a218853bed5d01715f2` or later for the extraction. The antenna run used KLayout 0.30.12 and the decks of the gf180mcuD PDK at `f6eeac7d…`. The path check takes a few seconds, the bench about 40 seconds on four workers and the antenna run about 50 seconds on three threads. Run from the repository root.

```sh
export PYTHONPATH="$PWD:$PWD/flow/shuttle-stream"
flow="$PWD/flow/shuttle-stream"
tech="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
python "$flow/check_ring_return.py" "$parent/candidate.gds" "$PDK_ROOT/gf180mcuD" > return-paths.json
python "$flow/measure_ring_kelvin.py" "$parent/candidate.gds" "$PDK_ROOT/gf180mcuD" \
    --ngspice ngspice --workers 4 > kelvin-injection.json
klayout -b -r "$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc" \
    -rd "input=$parent/candidate.gds" -rd "report=$PWD/antenna.lyrdb" -rd variant=D \
    -rd run_mode=deep -rd threads=3 -rd decks=antenna
python "$flow/read_antenna.py" antenna.lyrdb "$parent/candidate.gds" "$parent/candidate.def" \
    "$lefs" "$tech"
```

`antenna.json` holds the reader's output for this stream and for the passive-bank stream, with the deck settings. The native report names the local deck path, so the record keeps the counts and marker coordinates and not the report file.
