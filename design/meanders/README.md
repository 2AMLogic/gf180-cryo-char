# Metal meanders and via chains with Kelvin terminals

The BEOL resistance family of the [structure map](../../spec/structure-map.md), rows 464–481: one uniform-width serpentine per routing metal (40 µm straight runs at the layer's minimum width and space, filling the 40 µm transverse window) and one alternating-layer via chain per via level (40 µm runs, one minimum via at every turn). `generate.py` builds every stream from the map rows alone; no source layout geometry was used. Every cell carries four Kelvin terminals after [the readout spec](../../spec/selection-readout.md): F1/S1 leave the top end and F2/S2 the bottom end, with the sense contact branching from the landing pad between the body and a marked 2 µm force-lead resistor, so LVS sees four distinct nets per code.

## Codes

| Code | NIST specimen | Source layer | Cell | Status |
|---|---|---|---|---|
| 465 | Restmet2 | M2 | `resmet_m2` | built, slot 0 |
| 466 | Restmet3 | M3 | `resmet_m3` | built, slot 1 |
| 467 | Restmet4 | M4 | `resmet_m4` | built, slot 2 |
| 468 | Restmet5 | M5 | `resmet_m5` | cut, slot 3 reserved (LVS, see below) |
| 471 | Restmet8 | M2 | `resmet_m2` | built, slot 4 |
| 472 | Restmet9 | M3 | `resmet_m3` | built, slot 5 |
| 473 | Restmet10 | M4 | `resmet_m4` | built, slot 6 |
| 474 | Restmet11 | M5 | `resmet_m5` | cut, slot 7 reserved (LVS, see below) |
| 478 | VDAISY2 | M1–M2 | `vdaisy_v1` | built, slot 8 |
| 479 | VDAISY3 | M2–M3 | `vdaisy_v2` | built, slot 9 |
| 480 | VDAISY4 | M3–M4 | `vdaisy_v3` | built, slot 10 |
| 481 | VDAISY5 | M4–M5 | `vdaisy_v4` | cut, no slot (LVS, see below) |
| 464, 470, 476 | Restmet1/7/13 | LI | — | dropped: no patterned local-interconnect layer in GF180D |
| 469, 475 | Restmet6/12 | M6 | — | dropped: five routing metals |
| 477 | VDAISY1 | LI–M1 | — | dropped: no LI–M1 interconnect |

The six dropped codes quote the map. MetalTop is `Metal5` (`81/0`) on the 5LM, 11K stack. Every cut or dropped code keeps its selection code reserved. `spec/structure-map.md` and `layout/selection/bus-interface.json` still list 468, 474 and 481 as built (48 pins promised, 36 exposed); reconciliation is tracked in [#127](https://github.com/2AMLogic/gf180-cryo-char/issues/127) and `verification/test_meanders.py` pins the divergence. The deck defect is filed as [klayout-tools #8371](https://github.com/2AMLogic/klayout-tools/issues/8371). [Machine-readable table](structures.json)

## Cells

| Cell | Runs / turns | Turn vias | Terminal vias | Width, space, pitch (nm) | Window used (µm) | Realized length (µm) | Squares | LVS body |
|---|---:|---:|---:|---|---:|---:|---:|---|
| `resmet_m2` | 71 / 70 | 0 | 0 | 280, 280, 560 | 39.48 | 2859.60 | 10 213 | one `rm2`, 2859.6 × 0.28 µm |
| `resmet_m3` | 71 / 70 | 0 | 2 | 280, 280, 560 | 39.48 | 2859.60 | 10 213 | one `rm3` |
| `resmet_m4` | 71 / 70 | 0 | 4 | 280, 280, 560 | 39.48 | 2859.60 | 10 213 | one `rm4` |
| `resmet_m5` | 44 / 43 | 0 | 6 | 440, 460, 900 | 39.14 | 1779.78 | 4 045 | one `tm11k` |
| `vdaisy_v1` | 91 / 90 | 90 | 2 | 280, 280, 440 | 39.88 | 3640.00 | 13 000 | 46 `rm1` + 45 `rm2` runs |
| `vdaisy_v2` | 91 / 90 | 90 | 0 | 280, 280, 440 | 39.88 | 3640.00 | 13 000 | 46 `rm2` + 45 `rm3` runs |
| `vdaisy_v3` | 91 / 90 | 90 | 2 | 280, 280, 440 | 39.88 | 3640.00 | 13 000 | 46 `rm3` + 45 `rm4` runs |
| `vdaisy_v4` | 64 / 63 | 63 | 5 | 440, 460, 620 | 39.50 | 2560.00 | 5 818 | 32 `rm4` + 32 `tm11k` runs |

The meander length is the centreline length, equal to area over width, which is also the length the PDK extractor reports. A chain shares one width, the larger of its two layers' minima, so both turn pads are the same size; its pitch is the smallest 20 nm multiple that keeps same-layer turn pads one space plus 40 nm apart. Terminal vias are the stack from the body layer to the Metal2 pins and are not part of the measured chain. Each code adds two `rm2` lead resistors of 2 µm between F and S. [Geometry and pin boxes per cell](structures.json)

## Kelvin terminals and pins

Pins are 1 µm Metal2 squares named after the analog selection bus interface of #90 (`F1_465`, `S1_465`, …). F2 and S2 sit on the lower slot edge at x = 0.42–1.42 and 5.32–6.32 µm; F1 and S1 sit on the upper slot edge at y = 47–48 µm, at x = 53–54 and 47.8–48.8 µm when the top run ends on the right (odd run count) and at x = 0.42–1.42 and 5.32–6.32 µm when it ends on the left (`resmet_m5`, `vdaisy_v4`). The slot origin of code *c* is `slot × 56 µm` along x, with the slot column of the table above.

## Bank

`meander_via_bank` is one north-edge macro of 11 slots on a 56 µm pitch, **616.0 × 48.6 µm, 0.0299 mm²**, outline (0, 0)–(616000, 48600) nm, nine placed codes and two reserved slots. Removing or reinstating a code never moves another one. The LEF abstract has `ORIGIN 0 0` and 36 Metal2 pins. [GDS](meander_via_bank.gds) · [LEF](meander_via_bank.lef) · [Socket](meander_via_bank.socket.json) · [Reference SPICE](meander_via_bank.spice)

### Socket and LEF abstract

[`meander_via_bank.socket.json`](meander_via_bank.socket.json) is the bank's `klt.socket/1` descriptor, the same shape as [`pres_bank.socket.json`](../resistors/pres_bank.socket.json): one pin per Kelvin terminal of the nine placed codes, named after `naming.dut_pin` in [`bus-interface.json`](../../layout/selection/bus-interface.json) and placed at the centre of its 1 µm square on the label layer `36/10`, where the stream carries the name. The reserved and dropped codes expose nothing. `klt socket-check` passes on the committed pair.

The LEF pin rectangles are the drawn pin squares, and the obstructions are the drawn routing metal those pins do not claim (datatype 0; one `RECT` or `POLYGON` per merged shape), the convention of the `klt lef-abstract` abstracts the sibling banks ship: dummy fill (`/4`) is not obstructed, and the pin landing window described below keeps it off every pin. The pins are interior, 1 µm inside the outline, so the switch bank of #90 lands on them with its Metal3 trunk and Via2 stubs, which the abstract leaves open: no Metal2 or Metal3 obstruction covers a pin or the column from it to the outline, and on the stream those columns hold neither drawn metal nor fill, so a stub lands on drawn Metal2 only. The pin rectangles are not extended to the outline as `pres_bank.lef`'s are: there the extension is drawn Metal2 (100 % occupied from pad to edge), while here it would declare metal the stream does not have and a Via2 landed in it would be an open. `verification/test_meander_socket.py` measures the abstract, the socket and the pins against the committed GDS and the bus contract.

## Physical verification

All eight cell streams and the bank pass the native GF180D KLayout deck with zero markers across the 763 categories of the complete variant-D run, and the curated deck with zero findings. Each standalone stream places its cell in a 20 µm fill margin so the die-level density rules can be evaluated on it; the bank fills its whole outline. [Verification record](verification.json)

LVS runs the PDK's own `gf180mcu.lvs` through `klt lvs` (`klayout-runset` engine, `metal_level=5LM`, `metal_top=11K`) because the curated deck cannot read `rm4` cards ([klayout-tools #8354](https://github.com/2AMLogic/klayout-tools/issues/8354)). On that runset the six placed cells and the bank match: 306 nets, 297 resistors and 36 pins by name, with W and L compared on every resistor. Three deliberate faults on the bank stream fail the same comparison: a 200 nm open in run 35 of code 466, a removed Via2 at turn 40 of code 479, and a Metal2 strap between F2 and S2 of code 471.

**The three MetalTop codes are cut.** The same runset leaves every top-metal resistor (`tm11k`) terminal on an isolated net: `resmet_m5` and `vdaisy_v4` mismatch only through those terminal nets, and a one-resistor control between two via stacks reports no pin matched. The cause is in the deck: `top_metal_con` is derived from `metal5_con` and connected only to `via4`, while the via4-to-Metal4 connection is registered on `metal5_con`; KLayout's connection graph keys on region objects, so a `tm11k` terminal never reaches another layer. The curated deck connects `tm11k` correctly (`resmet_m5` matches there) but cannot read the `rm4` cards `vdaisy_v4` and the placed codes 467, 473 and 480 need, so no single pinned deck can compare a bank that mixes `rm4` with `tm11k`; that bank-level requirement is why `resmet_m5` is cut as well. The cells, their DRC evidence and their LVS results on both decks are kept; lifting the cut is a one-entry change in `generate.py` once a pinned deck compares `tm11k` together with `rm4`. [Deck control](lvs-deck-control.json) · [`resmet_m5` on the runset](lvs-resmet_m5.json) · [`resmet_m5` on the curated deck](lvs-resmet_m5-curated.json) · [`vdaisy_v4` on the runset](lvs-vdaisy_v4.json)

## Density fill and pin landing window

The streams carry their own dummy fill: a lattice of 5 µm dummy-poly2 squares each over a 4 µm dummy-COMP square, and per metal three square passes (8, 3 and 1 µm) kept 2.2 µm from drawn metal and 1 µm from each other. The pinned eFuse partition fill used by the oscillator cores is not used here: its edge frame fills an FEOL-empty macro to 97 % COMP and it refuses the stream (DCF.1d). `density_fill()` brings the bank to COMP 39.8 %, poly2 51.4 %, Metal1 70.23 %, Metal2 56.40 %, Metal3 59.72 %, Metal4 64.54 % and MetalTop 75.09 % (`structures.json` records that pre-trim fill receipt for the bank and each cell).

Because `density_fill()` derives each metal pass's keep-out from that metal's own drawn shapes, the untrimmed fill leaves Metal2 dummy off the Metal2 pins while covering **27 of 36** bank pins (`34/4`, `42/4`, `46/4` on 18 pins each and `81/4` on 27) and **4 of 4** standalone-cell pins with dummy metal on the other layers. `generate.py` runs the shared [`layout/selection/landing.py`](../../layout/selection/landing.py) step immediately after `density_fill()` on every standalone cell stream and on `meander_via_bank`: each declared 1 µm pin box is grown by 2.5 µm (half the 1.0 µm trunk width plus `DM.n.3`) and cut out of `34/4`, `42/4`, `46/4` and `81/4`, dropping any cut fragment under MetalTop's `MT.1`/`MT.4`. After the trim, **0 of 36** bank pins and **0 of 4** pins on every standalone cell intersect dummy metal, the entire 843.32 µm² bank landing window is clear, and bank metal densities sit at Metal1 **68.71 %**, Metal2 **56.40 %**, Metal3 **58.51 %**, Metal4 **63.16 %** and Metal5 **73.35 %** (standalone cells ≥ 55.29 %), all well above the 30 % floor; before/after figures are recorded in `verification.json` (`bank.landing`, `cells.*.landing`).

## Replay

Use the gf180mcuD variant of open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` and KLayout CLI 0.30.12 on `PATH`. The scripts pin the KLayout 0.30.14 Python binding and KLT 0.9.2. Run from this directory.

```sh
uv run --script generate.py --out /tmp/cryo-meander-rebuild
uv run --script verify.py --pdk "$PDK_ROOT/gf180mcuD"
```

`verify.py` regenerates every stream twice into scratch directories and compares the GDS, LEF, socket, SPICE and `structures.json` byte for byte against each other and the committed files, builds an untrimmed control (`trim=False`) that must reproduce the 27-of-36 bank pin coverage, then repeats both DRC decks, the LVS runs, the fault controls and the landing-window check against the committed reports, writing every `drc-*.json` and `lvs-*.json` report into the scratch directory. `--record` copies those reports in and rewrites the verification record once every check has passed; a plain replay leaves every committed report untouched. Recorded reports carry stable paths: a committed input is spelled relative to the repository root, a scratch-built one by its bare name, and a deck file under the PDK as `$PDK_ROOT/gf180mcuD/libs.tech/...`, klt's token for the install root it is given as `--pdk-root`, so the PDK may sit at any absolute path. With the pinned open_pdks commit (`pdk.open_pdks` in `verification.json`) and KLT 0.9.2, a `--record` from any worktree on Linux reproduces every report and stream byte for byte (verified on Linux arm64 and amd64). That is a Linux property: on macOS arm64 (27.2.1, Python 3.12.11, the same `klayout==0.30.14` wheel) `generate.py` is deterministic, but the nine GDS files differ from the committed ones in bytes while being the same size and geometrically equal (`klayout.db.LayoutDiff` reports equal), so `verify.py` stops at its regeneration check and names the stream; `.lef`, `.spice`, `.socket.json` and `structures.json` match there. The cause is not identified. `python3 -m unittest discover -s verification -p 'test_meanders.py'` replays the pin-clearance check on the committed streams in CI without the PDK. These are layout and extraction results; no structure has been measured.
