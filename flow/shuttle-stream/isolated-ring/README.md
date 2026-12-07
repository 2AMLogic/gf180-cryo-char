# Oscillator Kelvin paths on the populated carrier

These are checks of streams that others wrote, and they write no stream of their own. Two read the package-power stage, GDS SHA-256 `8aa79a57…` and DEF `a1f9c242…`. A later stage takes that stage as its parent and checks it with `fixture_routes.check_parent` against [its record](../device-carrier/package-power.json). The start-up bench reads the decoder stage that descends from it, GDS `1af49dc1…`, where the enable nets its control wiring stands for are routed, and the fourth check reads that stage's route archive, [its record](../device-carrier/decoder-routes-carrier.json).

The placement already installs the isolated-return oscillator bank and straps its guard contact `vsub` to package VSS. The stage that used to replace the bank here, `integrate_ring_return.py`, is removed; it remains in the history at `64548a3`. The carrier probe of the parent stage records what that stage used to read back: 1,188 local and 4,208 substrate pickups, all 5,396 joined when the isolation wells are removed, and `ring_vro` and `ring_vss` as two conductors of nine terminals each. Those figures are in the parent record and are not repeated in this directory.

Four results are new here.

| Check | Result | Record |
|---|---|---|
| Selected Kelvin paths through the two extracted selector masters | pass at all eight addresses on `8aa79a57…` | [return-paths.json](return-paths.json) |
| Routed enable nets of the eight addresses, decoder stage archive | pass at all eight addresses on `54924d9f…` | [routed-controls.json](routed-controls.json) |
| Nominal start-up bench, 18 runs on the decoder stage stream `1af49dc1…` | sequenced start accepted; simultaneous ramp refused at the four bank-62 addresses, three by 0.81486 V and the fourth by a simulator abort | [kelvin-injection.json](kelvin-injection.json) |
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

## Routed enable nets

The path check closes the gates with ideal complementary levels on the `ben` and `men` pins of the two masters. `check_ring_controls.py` names the routed nets that drive those pins, and their complements, on the die. It reads the decoder stage's route archive, SHA-256 `54924d9f…`, the 492 nets fixed before that stage and the 90 it closed, fixed into the stream GDS `1af49dc1…` and DEF `fa450719…`. For each oscillator address it requires `bank_enable[k]`, `bank_enable_b[k]`, `member_enable[m]` and `member_enable_b[m]` to leave the controller, reach the matching pin of `sw_bank_k`, and carry a route, where k is the address's bank and m its member. All eight addresses pass. Each member enable is one net of 25 to 27 terminals shared with 24 to 26 selector banks, so bank 62, which serves the four replicas, shares its member nets with bank 30.

The probe of the decoder stage already holds each of these nets one conductor over its declared terminals, and its oscillator supply and return records equal the parent's. This check adds the per-address cross-reference to the gates the path check closed. The start-up bench below switches those gates through the same wiring, the addressed member and its complement at one level on both banks; it does not simulate the controller's own output stage or the wires' parasitics.

| Fault | Observed |
|---|---|
| `sw_bank_30 men07` dropped from `member_enable[7]` | `member_enable[7] does not reach sw_bank_30.men07 for address 487` |
| Route removed from `bank_enable_b[62]` | `bank_enable_b[62] carries no route for address 994` |
| Controller terminal dropped from `member_enable[2]` | `member_enable[2] does not leave the controller for address 482` |
| `member_enable[3]` retargeted from `sw_bank_30` to `sw_bank_31` | `member_enable[3] does not reach sw_bank_30.men03 for address 483` |

## Current-mode start-up

The nominal ngspice-47 bench uses the 2,400 transistors extracted from the placed oscillator bank, the placed view of the isolated-return mask `87600d0f…` in the [bank record](../../../design/ro-isolation/return-trial/bank/README.md), and both extracted selector masters. Before it simulates, it requires the stream's `dut_ro_bank` to be that mask with its leads and contacts, by the placement's own readback, and records the mask's digest, the two masters' LVS counts and the tool versions. It holds RO_EN and READ low, leaves the eight oscillator outputs unloaded, and applies 0, +1 and −1 µA across the local rails for 6 µs each. The model uses ideal complementary control levels on the gates as the decoder stage routes them, the addressed member and its complement at one level on both selector banks and the bank enable per bank, 1 TΩ sense inputs, 50 fF at each local supply terminal, typical transistors at 25 °C and no package parasitics. On the die its fixture return is `ring_vss`, the pair-2 conductor of the package-power record, which the decoder stream keeps.

With logic up at 0.2 µs, the address selected at 1.0–1.05 µs and the 1.4 V fixture bias applied at 2.0–2.2 µs, all eight addresses settle near 1.39995 V at zero test current. Both force leads follow the ±1 µA steps within 0.106 nA and both sense inputs track their terminals within 0.151 µV. With fixed fixture force voltages, the bias across the bank ranges from 1.37167 to 1.42869 V during injection.

When 3.3 V logic and the fixture bias ramp together with the address already selected, the four bank-30 addresses still settle near 1.39995 V. Addresses 994, 996 and 999 settle near 0.81486 V and the fixture return carries 61.36 µA, supplied almost entirely by the logic rail. At 995 the simulator gives up at 1.88 µs on a timestep of 7.5e-20 s, after the bank has reached the same state, 0.81 V across the local rails and about 60.6 µA from the logic rail. The record holds that under `not_settled`, and the acceptance refuses the address for it. A high-side current reading alone would not show this.

The earlier record was measured with ngspice-46, with the unaddressed bank's member pins tied off, on the package-power stream `8aa79a57…`: the four replicas then settled near 0.81505 V with 61.35 µA. It is kept whole in [superseded.json](superseded.json). Three controls separate what changed.

- The simulator, not the wiring, ends 995. With the tie-off wiring under ngspice-47 the same deck gives up at 1.48 µs.
- The thread count changes nothing. 994 writes the same 578 rows with eight simulator threads and with one.
- The wiring moves the selected return's zero-current offset from 1.958 to 1.991 nA at 482 and from 1.945 to 1.992 nA at 994, and the eight addresses now agree within 1.1 pA where the two banks differed by 13 pA. The direct connection, which has no selector, reads 1.791 and 1.831 nA on its two force leads under both simulators.

| Control | Observed |
|---|---|
| Acceptance applied to the simultaneous-ramp runs | `Address 994 settles at 0.81486 V, not the 1.4 V fixture bias` |
| A force current of address 483 moved by 1 nA in the record | `Address 483 force_return_a misses the injected current by 9.085e-10 A` |
| A sense error of address 483 moved by 1 µV in the record | `Address 483 sense_high_error_v is 1.032e-06 V` |
| The reading of address 995 replaced by no result | `Address 995 did not settle` |
| A Metal2 square added to the placed bank | `Different physical masks for ro_bank / ro_bank` |
| The placed bank's wrapper without its leads | `Unexpected serialized hierarchy in dut_ro_bank` |
| ngspice-46 offered as the simulator | `The recorded start-up bench uses ngspice-47, not ngspice-46` |
| Bank extracted with KLayout Tools 0.9.2, which lacks the mixed-oxide body rule | `Extracted bank bodies {'nfet_vss': 316, 'nfet_vsub': 892, 'pfet_vprog': 16, 'pfet_vro': 1176} differ from the bank record {'nfet_vss': 1208, 'pfet_vprog': 16, 'pfet_vro': 1176}` |

The last control matters for a replay. An extractor without that rule puts 892 ring NFET bodies on the substrate guard. Before the bench refused such an extraction, it ran on one and reported all eight addresses near 1.39995 V in both start-up orders, hiding the bank-62 result. The bench now compares the extracted body rails with the bank record first.

These results cover disabled rings in a nominal model. Process and temperature corners, an enabled ring, package wiring, physical settling and cryogenic operation are not covered.

## Antenna

The native GF180D antenna deck, 24 rules in deep mode, reports 13 markers of `ANT.16_i_ANT.4` on this stream: Metal3 perimeter area over thin gate oxide above 400. `read_antenna.py` names the DEF wire under each marker. Three markers lie on the Metal3 route of `F1_424`, which joins selector bank 26 to contact `F1_424` of the MOS-capacitor bank. The other ten are 0.38 × 0.36 µm squares inside that bank, on the row of the same contact, where no DEF wire runs.

The same 13 markers, at the same coordinates, are on the passive-bank stream before it, GDS `28d294b6…`. The package-power stage adds only two Metal4 rectangles, so it neither made nor removed them. No repair is attempted here and no rule is waived. The earlier text of this directory said the die passed these 24 rules; no report was recorded for that statement, and it does not hold on this stream.

## Superseded records

The records first committed here described GDS `2f01739c…`, which `integrate_ring_return.py` wrote on the earlier supply repair `bc8e4265…`. That parent was rebuilt when the placement changed to open Kelvin site 481. [superseded.json](superseded.json) keeps the assembly, package and return-path records of that stream as they were measured, and the start-up bench record of the package-power stream, and says what replaces each.

### Compact placement (not the placement of the die)

[packing.json](packing.json), [packed-footprints.csv](packed-footprints.csv) and the figure below describe an alternative arrangement of the 45 macros. The die does not use it. Routing, pad access and every stream in this repository use the carrier placement, whose macros span 2.8868 × 2.7600 mm. Nothing in the routed chain depends on the compact arrangement.

The record was measured on the superseded stream and is kept as measured. A geometry-only search with MaxRects and CP-SAT fitted the 45 intact, unrotated footprints into 1.5918 × 2.58952 mm with 2.95% open area and at least 4 µm between all 990 pairs. The half-perimeter estimate over 1,363 core-only nets fell from 2.380 m to 1.873 m. The search itself is not in this repository, so the arrangement cannot be regenerated.

On the current stream `check_packing.py` refuses the file with `Incorrect or duplicated placed footprint dut_ro_bank`. The file gives the oscillator bank its 310.41 µm LEF outline. The bank drawn on this stream is 310.06 µm wide and starts 0.35 µm east of its origin; the superseded stream had a Metal2 rectangle at the origin that made the two agree. The other 44 footprints are unchanged. The checker is left as it is.

`check_packing.py` also computes a lower bound on the enclosure of any fixed-orientation arrangement at a given clearance. The superseded record gives 4.065192 mm² against the candidate's 4.121998 mm², at most 1.38% further reduction. The bound is tested on small cases with known answers; it was not recomputed for the current stream, because the checker stops at the footprint.

![Carrier placement and the compact alternative at the same scale, on the superseded stream](../figures/isolated-ring-packing.png)

## Replay

Build the package-power stage first; its two `candidate` files are the inputs of the two checks on that stream. The bench reads the decoder stage's stream, which the artifact broker holds ([decoder-routes.artifacts.json](../device-carrier/decoder-routes.artifacts.json)). Use KLayout's Python binding 0.30.14 and KLayout Tools at `bf6a337c59b674a192977a218853bed5d01715f2` or later for the extraction. The antenna run used KLayout 0.30.12 and the decks of the gf180mcuD PDK at `f6eeac7d…`. The bench refuses a simulator other than ngspice-47, its recorded one, because the refused start-up order ends differently under another version. The path check takes a few seconds and the antenna run about 50 seconds on three threads. `check_ring_controls.py` needs none of that and runs on stock Python (it imports only `ring_codes.py`): it reads the committed decoder archive and takes under a second. The bench takes about 21 minutes on two workers: its slowest run, 996 in the simultaneous order, needs about 19 CPU-minutes. The simulator is held to one thread and cut off at 3,600 CPU-seconds, so that budget measures its work and not the host's speed; no recorded run reached it. Run from the repository root.

```sh
export PYTHONPATH="$PWD:$PWD/flow/shuttle-stream"
flow="$PWD/flow/shuttle-stream"
tech="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
m="$flow/device-carrier/decoder-routes.artifacts.json"
uvx --from klayout-tools==0.9.2 klt artifact get "$m#candidate.gds" --repo 2AMLogic/gf180-cryo-char -o "$decoder/candidate.gds"
python "$flow/check_ring_return.py" "$parent/candidate.gds" "$PDK_ROOT/gf180mcuD" > return-paths.json
python "$flow/check_ring_controls.py" > routed-controls.json
python "$flow/measure_ring_kelvin.py" "$decoder/candidate.gds" "$PDK_ROOT/gf180mcuD" \
    --ngspice ngspice --workers 2 > kelvin-injection.json
klayout -b -r "$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc" \
    -rd "input=$parent/candidate.gds" -rd "report=$PWD/antenna.lyrdb" -rd variant=D \
    -rd run_mode=deep -rd threads=3 -rd decks=antenna
python "$flow/read_antenna.py" antenna.lyrdb "$parent/candidate.gds" "$parent/candidate.def" \
    "$lefs" "$tech"
```

`antenna.json` holds the reader's output for this stream and for the passive-bank stream, with the deck settings. The native report names the local deck path, so the record keeps the counts and marker coordinates and not the report file.
