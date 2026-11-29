# Nine-analog-pad frame comparison

The replacement Spot worker built the configured 1×1 SRAM diagnostic shell from source commit `fea37fc5211bfabb31b8df61480314fc9a5c7fe7`. The input tarball digest was `3c436b1679e548b2de664c7e9cb453348053b54230a458cdc9ac79dfe6e3a508`. The first worker was reclaimed after 2,007 seconds. Its terminal status is included. The successful attempt took 5,695 seconds.

The new GDS digest is `eae682f00f45abff127fb1c2fafa6141a230b74d5e0eb133efb1b53ddd904bcc`. All 74 bond openings match the reference in position, rectangle and orientation. Exactly seven north-side bidirectional pads changed to analog. The frame now has nine analog pads, 33 bidirectional pads, 14 input pads, eight power pads and ten ground pads.

The complete I/O placement comparison matches 1,140 instances after the seven expected substitutions. A zero-tolerance KLayout hierarchy comparison also matches the geometry of all 11 I/O and filler cell masters. The single-fault control moved the analog pad centered at (886000, 5064000) nm exactly 1 nm east in a copy of the configured GDS. The bond-center check rejected it.

Rebuild the three JSON reports from the reference and configured GDS with the following commands, run from the repo root. Supply their paths as shell variables `REF_GDS` and `FRAME_GDS`. The independently committed die pointer identifies the reference GDS.

```sh
uv run --script layout/padframe/check.py "$REF_GDS" "$FRAME_GDS" > comparison.json
uv run --script layout/padframe/check_displacement.py "$REF_GDS" "$FRAME_GDS" > displaced.json
uv run --script layout/padframe/check_masters.py "$REF_GDS" "$FRAME_GDS" comparison.json io-masters.json
```
