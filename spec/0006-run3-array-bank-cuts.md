# 0006 — Run 3 v1 block: the five transistor-array banks are not in the block, and their 304 select codes are masked

Status: proposed

This is a process-and-coverage record for review. It changes the status of 304 structure-map rows (1–152 and 249–400), so it needs both the EE and market reviews and the operator's ratification before the rows are cut. Nothing here is ratified by this PR.

## Decision (proposed)

The v1 `cryo_char_block` bundle (`layout/block/v1/`) delivers 38 macros, not the 43 of Decision 0004: the five transistor-array banks (NIST FET modules mapped to codes 1–152 and 249–400) are not placed. Their 304 select codes are **masked** in the v1 controller (`CUT_PATHS`), together with the two Decision 0004 specimen cuts 454 and 455: 306 codes in all. A masked code holds `READY` low and every bank, member and ring enable low. The codes stay **reserved**; no structure is dropped or renumbered.

| Codes | Structures | Reason | Re-entry |
|---|---|---|---|
| 1–152 | thin-oxide NFET/PFET array bank(s) | array banks not delivered in v1 (shared-die region and the 2026-12-13 freeze) | Open: unmasks only if gf180-cryo-char#330 lands the arrays before the freeze, via a new decision record and a controller re-synthesis |
| 249–400 | thick-oxide and native NFET array banks | as above | as above |
| 454, 455 | PeriMIMC1, PeriMIMC2 | Decision 0004 (operator-accepted) | Decision 0004 |

## Evidence

- Mask: `CUT_PATHS` in `layout/block/controller/cryo_char_ctrl.v` has exactly the 306 bits above; `layout/block/v1/manifest.json` `cut_codes` equals them (`test_block_v1.py`).
- Gate level (T3 supersession of Decision 0004's `CUT_PATHS=0` run): Decision 0004's T3 paragraph records `rtl/cryo_char_ctrl.gl.v` (`edba685c…`, `CUT_PATHS=0`: 6 violations), which remains preserved and pinned by `test_superseded_netlist_result_is_recorded`. For the delivered v1 block, that gate-level result is superseded by `layout/block/controller/cryo_char_ctrl.gl.v` (SHA-256 `be02a349…`): `verification/test_cut_codes.py` runs both `tb_cut_codes.v` (`test_delivered_netlist_opens_both_cut_codes`: all 8 observations on codes 454 and 455 fully open, `CUT_VIOLATIONS=0`) and the exhaustive 1024-code bench `tb_ctrl_v1.v` (`test_delivered_netlist_blocks_all_cut_and_unmapped_codes`: 80 valid codes assert `READY`, 944 cut/unmapped codes hold `READY` low) against the PDK cell models.
- Geometry signoff (`#405` AC4): Spot record [`20261208-015448-92722cf-cryo-char-block-v1`](../layout/block/records/20261208-015448-92722cf-cryo-char-block-v1/record.md) (group `cryo4-blockcheck-20261208T003035Z`, promoted with `--no-artifact` on a non-crew host) binds the delivered `layout/block/v1/cryo_char_block.gds.gz` (`4c013e7d…`, uncompressed `f1709825…`), physical-port DEF `84c8f536…` and SPICE `19420861…` to the filled integration stream `80093142…` (`62,665,326` bytes, verified by `fill-readback.json`): DRC, density and antenna each report `0` violations, LVS matches `1654/1654` nets and `28/28` top-level pins (`status: "match"`), and the `--break ctrl.clk` control reports `OPEN_CTRL_CLK` (`status: "mismatch"`), verified by `CryoCharBlockV1RecordTests` in `verification/test_block_v1.py`.
- Contract: `layout/block/v1/contract.json` carries `v1_masked_codes`, the list a shared-die integrator must treat as unselectable; `scenarios.region.cut` remains the Decision 0004 specimen list.

## Structure-map rows

The 304 rows in `spec/structure-map.md` are pinned by `verification/test_structure_map.py` and are **not edited in this PR**. On ratification, the ratifying change annotates each row (and rows 484–485's stale "still enables" sentences, now superseded by the v1 controller) as masked per this record, with the test updated in the same change.

## Not decided here

Whether the arrays return for Run 3, and the T3 routed-block disconnection check, which Decision 0004 keeps open.
