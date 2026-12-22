# v1 block controller

`cryo_char_ctrl.v` here is the controller of `cryo_char_block` v1 and the source of the
delivered `cryo_char_ctrl.gl.v`, `.lef`, `.def`, `.gds` and `.spef` (built by
`build_ctrl_v1.py`, which regenerates this file). The build script writes the source
through the one emitter it shares with v2, `layout/block/controller_rtl.py`, handing it
only this directory and its own `CUT_PATHS` literal; `verification/test_controller_rtl.py`
holds that replay to this file byte-for-byte.

It is a deliberate second copy of `rtl/cryo_char_ctrl.v`, not an edit of it. Both declare
`module cryo_char_ctrl`, so never compile them in one elaboration. Which one applies:

| Copy | Authoritative for | `CUT_PATHS` | Receiver-mode pins |
|---|---|---|---|
| `layout/block/controller/cryo_char_ctrl.v` (this directory) | the v1 block bundle (`layout/block/v1/`) | bits 1..152, 249..400, 454, 455 | `ro_read`, `ro_read_b` |
| `rtl/cryo_char_ctrl.v` | the pre-v1 attested controller: `signoff/attest/item1-digital.json`, `signoff/block-manifest.signoff.json`, `layout/spot.py`, `flow/readout/` | `0` | none |

`rtl/` is not edited because its source, synthesis request and gate netlist are pinned by the
signed attestations above; changing its ports or default would invalidate them and every bench
that binds it with `.*`. `verification/test_block_v1.py`
(`test_v1_controller_differs_from_the_attested_rtl_only_as_documented`) fails if the two sources
drift apart beyond the `CUT_PATHS` default, the two Decision 0005 ports with `ro_mode_inv`, and
one dropped comment.

Gate-level cut behaviour of the v1 netlist is recorded by
`verification/test_cut_codes.py` against its SHA-256; see
[Decision 0004](../../../spec/0004-run3-block-cuts.md).
