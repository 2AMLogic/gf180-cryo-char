# diecheck fixture

A cut of the five-macro stream (`flow/shuttle-stream/README.md`, GDS sha256
`84109514f98d9ad4564c1822713bde360eeca9822f1555c5666f9526644f1411`, read
2026-12-01) that `verification/test_netlist.py` runs the real pinned `klt
lvs` against. It is real geometry, not a drawing of one:

- `chip_top.gds`: one `gf180mcu_fd_io__bi_24t` pad (`bidir_PAD[8]`) with the
  seven `tiel` cells that hold its static controls and the real Metal1-3
  routes between them, clipped to a 212 x 651 um window; a lone
  `gf180mcu_fd_io__dvdd` pad with its package-terminal label; a lone
  `mim_452`. Nothing else of the die. The sealring and the shuttle marks were
  in the window and were removed for size only: with every placed cell a black
  box they extracted to no device and no net (the same run, 2026-12-01).
- `routed.def`: the ten instances and seven nets above in the DEF's own
  form, positions as the stream placed them.

What the cut can and cannot show. It is a cut: no filler rail joins the
cells' supply pins, so on the layout each `VDD`, `VSS`, `DVDD` and `DVSS`
pin is an island while the generated reference pairs them as the straps do.
That is the only mismatch the fixture's compare reports (22 entries, every
one of them a supply net or an instance left unpaired by one), and the tests
assert exactly that, so a signal-net mismatch can never hide among them:
every static-control net pairs, every abstract pin pairs by name, and the
package terminal anchors. The open control (`--break tie_pad1016_A.ZN`) adds
one entry, `net.merged` on `OPEN_TIE_PAD1016_A_ZN`.

Run the compare by hand from the repository root, with the pinned klt:

```sh
uv run --no-project --python 3.12 --with klayout==0.30.14 python -m layout.netlist pins \
    verification/fixtures/diecheck/chip_top.gds --out /tmp/pins.json
python3 -m layout.netlist emit verification/fixtures/diecheck/routed.def --pins /tmp/pins.json --out /tmp/chip_top.spice
python3 -m layout.netlist request --pins /tmp/pins.json --netlist chip_top.spice --out /tmp/lvs.req.json
cp verification/fixtures/diecheck/chip_top.gds /tmp/ && cd /tmp
uvx --from klayout-tools==0.9.2 klt lvs lvs.req.json --format json -o lvs.json
```
