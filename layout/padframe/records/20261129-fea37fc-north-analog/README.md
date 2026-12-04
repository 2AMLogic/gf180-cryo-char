# Nine-analog-pad frame comparison

The replacement Spot worker built the configured 1×1 SRAM diagnostic shell from source commit `fea37fc5211bfabb31b8df61480314fc9a5c7fe7`. The input tarball digest was `3c436b1679e548b2de664c7e9cb453348053b54230a458cdc9ac79dfe6e3a508`. The first worker was reclaimed after 2,007 seconds. Its terminal status is included. The successful attempt took 5,695 seconds (`layout/build/records/20261129-013754-fea37fc-north-analog/record.json`, SHA-256 `a23652c6a67ac1166b51a221b35083eefa3256395ae1cd494ad8ff52d16c5687`; [build record](../../../build/records/20261129-013754-fea37fc-north-analog/record.md)).

The new GDS digest is `eae682f00f45abff127fb1c2fafa6141a230b74d5e0eb133efb1b53ddd904bcc` (175,351,346 bytes). All 74 bond openings match the reference prechecked template (`6a97d4cbd25f4feccf44ed9ac0887d6254208b83050c3e8934672e35d3e8a8a8`) in position, rectangle and orientation. Exactly seven north-side bidirectional pads changed to analog. The frame now has nine analog pads, 33 bidirectional pads, 14 input pads, eight power pads and ten ground pads.

The complete I/O placement comparison (`io-masters.json`, comparing the prechecked template against the configured nine-analog-pad GDS) matches 1,140 instances after the seven expected substitutions. A zero-tolerance KLayout hierarchy comparison also matches the geometry of all 11 I/O and filler cell masters. The single-fault control moved the analog pad centered at (886000, 5064000) nm exactly 1 nm east in a copy of the configured GDS. The bond-center check rejected it.

## Independent official wafer.space precheck

The exact 175,351,346-byte configured GDS (`eae682f00f45abff127fb1c2fafa6141a230b74d5e0eb133efb1b53ddd904bcc`) passed the independent official `wafer.space` precheck on attempt 3 (group `cryo4-north-analog-precheck-20261128`, shard `s00`, `retry_count: 2`, `wall_seconds: 5238`, `exit_code: 0`):

- Record path: [`layout/precheck/records/20261130-212834-e210793-north-analog/record.md`](../../../precheck/records/20261130-212834-e210793-north-analog/record.md)
- Record JSON: `layout/precheck/records/20261130-212834-e210793-north-analog/record.json` (SHA-256 `d83e5dbad6abdc23ae22bd5b8d1ff935b527ffa993875a259c4ec9034a2ad01a`)
- Input GDS: `north-analog.gds` (175,351,346 bytes, SHA-256 `eae682f00f45abff127fb1c2fafa6141a230b74d5e0eb133efb1b53ddd904bcc`)
- Verdict: `pass` — 0 KLayout DRC errors, 0 Magic DRC errors, 0 KLayout antenna errors, 0 density errors, 0 zero-area polygon errors

## Replay

Rebuild the three JSON reports from the reference and configured GDS with the following commands, run from the repo root. Supply their paths as shell variables `REF_GDS` and `FRAME_GDS`. The independently committed die pointer identifies the reference GDS.

```sh
RECORD_DIR=layout/padframe/records/20261129-fea37fc-north-analog
uv run --script layout/padframe/check.py "$REF_GDS" "$FRAME_GDS" > "$RECORD_DIR/comparison.json"
uv run --script layout/padframe/check_displacement.py "$REF_GDS" "$FRAME_GDS" > "$RECORD_DIR/displaced.json"
uv run --script layout/padframe/check_masters.py "$REF_GDS" "$FRAME_GDS" "$RECORD_DIR/comparison.json" "$RECORD_DIR/io-masters.json"
```
