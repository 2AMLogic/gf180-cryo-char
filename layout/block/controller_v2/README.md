# Block v2 Controller (`cryo_char_ctrl`, 45/45-macro full catalog coverage)

This directory holds the synthesized, placed-and-routed, parasitic-extracted
and corner-STA-characterized controller macro placed inside `layout/block/v2/`
(all 45/45 populated macros including `mim_454`, `mim_455` and all 5 transistor-array
banks, `3,048 x 1,700 um`, Release A.3).

## Authority

| Controller copy | Role | `CUT_PATHS` | `RO_READ` (`ro_read` / `ro_read_b`) |
|---|---|---|---|
| `rtl/cryo_char_ctrl.v` (`rtl/cryo_char_ctrl.gl.v`) | T1 item 1 / item 9 digital signoff baseline (`signoff/attest/*`) | `0` (all 386 mapped codes enabled) | absent |
| `layout/block/controller/cryo_char_ctrl.v` | `layout/block/v1/` (38-macro v1 block, Release A.2) | 306 bits (`1..152, 249..400, 454, 455`) | present (`ro_mode_inv`) |
| `layout/block/controller_v2/cryo_char_ctrl.v` | `layout/block/v2/` (45-macro full v2 block, Release A.3) | `0` (all 386 mapped codes enabled; 0 cuts) | present (`ro_mode_inv`) |

`verification/test_block_v2.py` enforces that `layout/block/controller_v2/cryo_char_ctrl.v`
differs from `rtl/cryo_char_ctrl.v` only in the Decision 0005 (`Status: proposed`)
`ro_read` / `ro_read_b` ports with `ro_mode_inv` and one comment line, and runs
the exhaustive 1,024-code bench (`tb_ctrl_v2.v`, `386` valid / `638` unmapped)
on both RTL and the delivered gate-level netlist (`cryo_char_ctrl.gl.v`) against
real GF180D cell models.

`build_ctrl_v2.py` regenerates that source through the one emitter it shares with
v1, `layout/block/controller_rtl.py`, handing it only this directory and its own
`CUT_PATHS` literal; `verification/test_controller_rtl.py` holds that replay to
the committed file byte-for-byte.
