# 0007 — The transistor arrays deferred from the Run 3 block

Status: proposed

This decision takes effect when the independently reviewed revision merges after operator ratification. It changes 304 rows of the structure map, codes 1 to 152 and 249 to 400, and no bound of Decision 0001. Both the EE and the market review apply to that revision, and a push starts them over.

This record is distinct from [Decision 0006](0006-run3-array-bank-cuts.md), which records that the v1 block delivery leaves the same 304 codes unplaced and masked in its controller and leaves open whether the arrays return. The two cover the same codes and do not conflict: 0006 describes what the v1 block omits; this record proposes how the structure map marks those rows. Where 0006's re-entry condition applies, a stage that qualifies unmasks through a new record, and this one is then superseded for that stage.

## Decision

The operator ruled on 2026-12-04 that the isolated FETs and the five transistor arrays route by the end of 2026-12-08 or are cut from the tape-out parent, so that a week remains for full-die DRC, LVS, fill and precheck before GDS is due on 2026-12-16 ([issue #330](https://github.com/2AMLogic/gf180-cryo-char/issues/330)). On 2026-12-07 the operator chose option `open-mims` and fixed how a cut is recorded: "A stage that is not routed and clean by then is left out of the tape-out parent. A cut stage is recorded as deferred, not dropped. Its structure-map rows name the reason and stay candidates to restore once the shared die's contents are settled (gf180-ws-run3#6 floorplan/experiments)." [Operator ruling](https://github.com/2AMLogic/gf180-cryo-char/issues/330#issuecomment-7473300522)

The records inspected, at `e9bb7c51` on 2026-12-08, show no array stage with an installed route that is clean on a native deck ([Evidence](#evidence)). The ruling gives the routing work through the end of 2026-12-08, so that observation does not by itself settle which stages qualify. This record therefore proposes the deferral **conditionally**: each of the five stages is cut from the Run 3 block and recorded as **deferred**, not dropped, if and only if it still has no installed, clean route at the cutoff. The per-stage list is final when it is checked against the tape-out parent named at that time with the per-stage evidence; a stage that qualifies is removed from the list and its rows lose the marker in the ratifying change.

- The structure-map rows of codes 1 to 152 and 249 to 400 keep their built GF180 device and geometry and add **Run 3: cut and code reserved, deferred** (proposed, conditional on no installed, clean route at the 2026-12-08 cutoff; none at e9bb7c51). The codes stay reserved, as they do for a drop ([0001](0001-characterization-targets.md), T2).
- The five array masters stay as built and recorded under [design/array-banks](../design/array-banks/README.md). Nothing else is shrunk or re-placed to make room, as the ruling directs.
- The `isolated-fets` and `decoder` stages are routed with zero router findings and clean on the native decks run on their streams (PRs #366 to #372) and are not part of this decision.

| Stage | Codes | Structures | Array nets | Master | Placed as |
|---|---|---:|---:|---|---|
| `array-nthin` | 1–80 | 80 | 240 | `array_nthin` | `dut_array_nthin` |
| `array-pthin` | 81–152 | 72 | 288 | `array_pthin` | `dut_array_pthin` |
| `array-nthick` | 249–304 | 56 | 168 | `array_nthick` | `dut_array_nthick` |
| `array-pthick` | 305–360 | 56 | 224 | `array_pthick` | `dut_array_pthick` |
| `array-nnative` | 361–400 | 40 | 120 | `array_nnative` | `dut_array_nnative` |
| All five | | 304 | 1,040 | | |

Each cut row requires a passing test on the controller revision delivered with the block before the block can be accepted with the cut, as in [Decision 0004](0004-run3-block-cuts.md). The controller must carry the 304 codes in its `CUT_PATHS` mask. From the first sampling edge for an address in 1–152 or 249–400 and while it is held, require `READY` low, all bank, member and ring enables low and all complementary switch enables high, bound to the digest of the delivered gate-level netlist; and the delivered block's reference and LVS match must leave every selector-bank contact that serves these codes on a net of its own. At `f922db2` (2026-12-08, the merge of PR #426) `main` carries two controllers. The standalone [rtl/cryo_char_ctrl.v](../rtl/cryo_char_ctrl.v) uses `CUT_PATHS = 0` and its bench covers codes 454 and 455 alone ([verification/tb_cut_codes.v](../verification/tb_cut_codes.v)). The v1 controller of [layout/block/controller/cryo_char_ctrl.v](../layout/block/controller/cryo_char_ctrl.v) masks the 304 codes with the two of Decision 0004, and [Decision 0006](0006-run3-array-bank-cuts.md) records that v1 delivery, 38 macros, as a proposal; this record neither ratifies nor re-tests it. The block of [layout/block/manifest.json](../layout/block/manifest.json) still places the five banks (43 macros, `cut_codes` 454 and 455). Whether the v1 gate-level netlist's bench, the delivered block's reference and its LVS match satisfy the conditions above for these rows is for the EE review of this record to confirm; it is not claimed here. The rows' status is for ratification.

**Coverage.** The five banks hold 304 of the map's 400 array-transistor entries: 152 standard-voltage, 112 thick-oxide and 40 native. With 454 and 455 cut by Decision 0004 and the arrays by this decision, the Run 3 block carries 66 of the 372 entries the map ports. The archive has no measured I–V trace for the 112 thick-oxide array devices or `pthin/17_6` ([0001](0001-characterization-targets.md), T2), so 191 of the deferred entries lose a Run 3 comparison that has a NIST reference. The sixteen isolated transistors of codes 401–416 remain the block's only FET current–voltage structures.

## Evidence

No record holds an array route that is installed and clean on a native deck. Nets open at each record's end, by stage:

| Stage | Committed trial, 16 iterations on the placement (PR #329) | Installed carrier, stage alone (PR #379) | Opened carrier, stage alone (PR #415) | With the 32 member enables re-routed (PR #423) | Operator's trial of 2026-12-05 |
|---|---:|---:|---:|---:|---:|
| `array-nnative` | 39 of 120 | 40 of 120, at the cap of 64 | 15 of 120 | 0 of 152, no finding | 0 of 120 |
| `array-nthick` | 81 of 168 | global route only | 11 of 168 | 2 of 200: `F1_256`, `F3_256` | 0 of 168 |
| `array-pthick` | 153 of 224 | global route only | 10 of 224 | 0 of 256, no finding | 2 of 224 |
| `array-nthin` | 190 of 240 | global route only | not run | not run | 55 of 240 |
| `array-pthin` | 244 of 288 | global route only | not run | not run | 106 of 288 |
| All five | 707 of 1,040 | | | | |

- **Committed trial** ([`trial-routing.json`](../flow/shuttle-stream/device-carrier/trial-routing.json)): the placement of PR #329, each array stage stopped at 16 iterations on 16 threads with 308 to 3,367 router findings.
- **Installed carrier** ([`array-trial.json`](../flow/shuttle-stream/device-carrier/array-trial.json)): the repaired carrier with its 582 fixed nets. Of the 1,040 nets, 383 end on a selector bank in the corridor between `spec_454` and `spec_455`, 306 on a contact row with another bank 4 µm above it and 351 in the open. The global route leaves four stages in overflow (1,543, 1,754, 4,257 and 3,285 cells, mostly Metal3). The native NMOS array, the smallest, ran to the cap of 64 on two threads: 80 routed, 40 open on 267 findings, 2,279 s. The other four detailed controls were not run to the cap: each already ends its 16 committed iterations with 81 to 244 nets open, and the ruling cuts whatever is not routed and clean on the day.
- **Opened carrier** ([`mim-exits-carrier.json`](../flow/shuttle-stream/device-carrier/mim-exits-carrier.json)): `spec_454` and `spec_455` give up their dummy Metal1 and Metal2, 1,010,553 µm² of Metal1 and 1,017,473 µm² of Metal2, on the operator's `open-mims` ruling. The exits are used and clear the ways north; what stays open ends where the decoder's fixed `member_enable` routes run on Metal2 along the selector banks' north contact rows. A second pass on each stage's own end closes no net.
- **Member enables re-routed** ([`array-members.json`](../flow/shuttle-stream/device-carrier/array-members.json)): with the decoder's 32 member-enable nets (`member_enable` and `member_enable_b`) ripped up and routed in the same run, the native NMOS array closes 152 of 152 in 9 iterations and the thick-oxide PMOS array 256 of 256 in 39, each with no finding; the thick-oxide NMOS array closes 198 of 200 on 4 findings. No route is installed, no native deck runs on a stream that carries these routes, and the member enables are the decoder's, routed again: they owe the antenna deck.
- **Operator's trial of 2026-12-05** ([comment](https://github.com/2AMLogic/gf180-cryo-char/issues/330#issuecomment-7435042573)): the revised placement, chained, before the isolated FETs and the decoder were routed, with the exits simulated by editing blockages and the LEF. Not replayed on the installed carrier; PR #415 records 15, 11 and 10 where it found 0, 0 and 2. It is the only record of the two thin-oxide arrays with the exits, and neither closes there.

The two thin-oxide arrays are cut under every option measured. The three ruled stages close only as trials on a carrier the Run 3 block does not carry.

## What a restore carries

A restore is decided at the die level once the shared die's contents are settled. The records leave these items for it:

- **A way north.** On the carrier the exits under `spec_454` and `spec_455` supply it: on the opened carrier 95 of the native array's 105 routed nets cross `spec_455` on Metal2, and routed with the native array the member enables themselves draw 17,979 µm of Metal1 and 12,937 µm of Metal2 under `spec_454`. The Run 3 block of Decision 0004 carries neither specimen, so this exit does not exist there, and no array net has been routed in the block. Its ways north are unmeasured.
- **The member enables route with the arrays.** Routed after the decoder, each ruled stage leaves nets open on the banks' north contact rows; routed together, two of the three close.
- **Two pins of `dut_array_nthick`.** `F1_256` and `F3_256` are 1 µm squares on Metal2 that the bank's abstract encloses in a 0.1 µm ring of its own Metal2 obstruction, and the router enters each through the ring. They are the bank's to open, in its abstract or at its access.
- **The antenna deck** on the re-routed member enables, and the decks of [issue #91](https://github.com/2AMLogic/gf180-cryo-char/issues/91) on the stream that carries the routes.
- **The two thin-oxide arrays** have no closing route in any record.

## Scope

The standalone carrier, its streams and records, the five archived masters, the selection banks and the `CUT` table of [layout/selection/bus_interface.py](../layout/selection/bus_interface.py) are unchanged: the standalone bus interface still builds codes 1–152 and 249–400, and each row's target column keeps its built form, as `test_no_map_row_states_a_cut_in_the_target_column` requires. [layout/selection/switch-banks.json](../layout/selection/switch-banks.json) repeats each row's target in `map_status`; it, the `banks_record_sha256` of [layout/selection/routing.json](../layout/selection/routing.json) and the `selection_routing` digest of the block's fit study and manifest are aligned with the new row text and change nothing else. Decision 0004's allocation, its cuts of 454 and 455 and the delivery boundary are unchanged.

## Verification

- [structure-map.md](structure-map.md): codes 1–152 and 249–400 carry the marker, no other row does, and each marked row still reads as built to the array-bank generator's `classify`. `verification/test_run3_array_deferral.py` holds the map, the switch-bank record and this decision's code ranges to each other.
- The T1 item 9 (digital) and item 10 attestation envelopes carry the map's new digest.
- The controller and block tests that accept the cut are the precondition above and are open.
