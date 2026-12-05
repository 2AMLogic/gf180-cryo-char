# Metal meanders and via chains with Kelvin terminals

The BEOL resistance family of the [structure map](../../spec/structure-map.md), rows 464–481: one uniform-width serpentine per routing metal (40 µm straight runs at the layer's minimum width and space, filling the 40 µm transverse window) and one alternating-layer via chain per via level (40 µm runs, one minimum via at every turn). `generate.py` builds every stream from the map rows alone; no source layout geometry was used. Every cell carries four Kelvin terminals after [the readout spec](../../spec/selection-readout.md): F1/S1 leave the top end and F2/S2 the bottom end, with the sense contact branching from the landing pad between the body and a marked 2 µm force-lead resistor, so LVS sees four distinct nets per code.

## Codes

| Code | NIST specimen | Source layer | Cell | Status |
|---|---|---|---|---|
| 465 | Restmet2 | M2 | `resmet_m2` | built, slot 0 |
| 466 | Restmet3 | M3 | `resmet_m3` | built, slot 1 |
| 467 | Restmet4 | M4 | `resmet_m4` | built, slot 2 |
| 468 | Restmet5 | M5 | `resmet_m5` | built, slot 3 |
| 471 | Restmet8 | M2 | `resmet_m2` | built, slot 4 |
| 472 | Restmet9 | M3 | `resmet_m3` | built, slot 5 |
| 473 | Restmet10 | M4 | `resmet_m4` | built, slot 6 |
| 474 | Restmet11 | M5 | `resmet_m5` | built, slot 7 |
| 478 | VDAISY2 | M1–M2 | `vdaisy_v1` | built, slot 8 |
| 479 | VDAISY3 | M2–M3 | `vdaisy_v2` | built, slot 9 |
| 480 | VDAISY4 | M3–M4 | `vdaisy_v3` | built, slot 10 |
| 481 | VDAISY5 | M4–M5 | `vdaisy_v4` | built, slot 11 |
| 464, 470, 476 | Restmet1/7/13 | LI | — | dropped: no patterned local-interconnect layer in GF180D |
| 469, 475 | Restmet6/12 | M6 | — | dropped: five routing metals |
| 477 | VDAISY1 | LI–M1 | — | dropped: no LI–M1 interconnect |

MetalTop is Metal5 (81/0) on the 5LM, 11K stack. All twelve built codes expose four Kelvin terminals, as specified in the structure map and selector contract. The six dropped codes retain their addresses. [Machine-readable table](structures.json) · [MetalTop integration decision](https://github.com/2AMLogic/gf180-cryo-char/issues/127)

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

`meander_via_bank` spans twelve slots at 56 µm pitch, **672.0 × 48.6 µm, 0.0326592 mm²**. Codes 468 and 474 occupy the previously reserved slots 3 and 7. Code 481 occupies the additional slot 11. The other nine placements keep their coordinates. The LEF has origin (0, 0) and 48 Metal2 pins. [GDS](meander_via_bank.gds) · [LEF](meander_via_bank.lef) · [Socket](meander_via_bank.socket.json) · [Reference SPICE](meander_via_bank.spice)

### Socket and LEF abstract

[`meander_via_bank.socket.json`](meander_via_bank.socket.json) is the bank's `klt.socket/1` descriptor, the same shape as [`pres_bank.socket.json`](../resistors/pres_bank.socket.json): one pin per Kelvin terminal of the twelve placed codes, named after `naming.dut_pin` in [`bus-interface.json`](../../layout/selection/bus-interface.json) and placed at the centre of its 1 µm square on the label layer `36/10`, where the stream carries the name. The six dropped codes have no pins. `klt socket-check` passes on the committed pair.

The LEF pin rectangles are the drawn pin squares, and the obstructions are the drawn routing metal those pins do not claim (datatype 0; one `RECT` or `POLYGON` per merged shape), the convention of the `klt lef-abstract` abstracts the sibling banks ship: dummy fill (`/4`) is not obstructed, and the pin landing window described below keeps it off every pin. The pins are interior, 1 µm inside the outline, so the switch bank of #90 lands on them with its Metal3 trunk and Via2 stubs, which the abstract leaves open: no Metal2 or Metal3 obstruction covers a pin or the column from it to the outline, and on the stream those columns hold neither drawn metal nor fill, so a stub lands on drawn Metal2 only. The pin rectangles are not extended to the outline as `pres_bank.lef`'s are: there the extension is drawn Metal2 (100 % occupied from pad to edge), while here it would declare metal the stream does not have and a Via2 landed in it would be an open. `verification/test_meander_socket.py` measures the abstract, the socket and the pins against the committed GDS and the bus contract.

## Physical verification

All eight cell streams and the bank pass the native GF180D KLayout deck with zero markers across the 763 categories of the complete variant-D run, and the curated deck with zero findings. Each standalone stream places its cell in a 20 µm fill margin so the die-level density rules can be evaluated on it; the bank fills its whole outline. [Verification record](verification.json)

The pinned KLayout Tools GF180 deck compares the complete 5LM/11K bank to its SPICE reference, including mixed Metal4 and MetalTop resistor sections and resistor lengths and widths. It matches **369 resistors, 381 nets and all 48 named pins**. Four deliberate changes to bank masks fail this comparison. They sever a Metal3 meander run at address 466, remove a Via2 at turn 40 of address 479, remove a Via4 at turn 40 of address 481, and join F2 to S2 at address 471. [Bank comparison](lvs-meander_via_bank-curated.json) · [Via4 open](lvs-bank-open-via4.json)

The foundry runset independently matches the six standalone cells that use Metal1 through Metal4. It reports mismatches for each of the two standalone cells containing MetalTop and for the complete bank. Keep these results alongside the passing mixed-deck comparison. On the isolated one-resistor control between two via stacks the runset reports a graph match, but extracts zero of its two external pins. The verifier checks those counts explicitly. Every positive specimen comparison requires all pins to match by name. [Bank on the foundry runset](lvs-meander_via_bank.json) · [MetalTop meander](lvs-resmet_m5.json) · [Metal4–Metal5 chain](lvs-vdaisy_v4.json) · [Single-resistor control](lvs-deck-control.json)

## Density fill and pin landing window

Each stream carries dummy poly2, COMP and metal fill. Before pin trimming, bank densities are 39.84% COMP, 51.44% poly2 and 70.41%, 56.22%, 59.94%, 61.75% and 65.42% for Metals 1 through 5. [Fill receipts](structures.json)

Dummy metal covers 24 of the 48 bank pins before trimming. The shared trimming step clears the 2.5 µm margin around the pin boxes on layers 34/4, 42/4, 46/4 and 81/4. All 48 pins and the full 1,094.856 µm² landing window are clear afterward. Final bank metal densities are 68.58%, 56.22%, 58.51%, 60.16% and 63.70% in layer order. All four pins of each standalone cell also clear the check. [Landing measurements](verification.json) · [Trimming implementation](../../layout/selection/landing.py)

## Replay

Use the gf180mcuD variant of open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` and KLayout CLI 0.30.12 on `PATH`. The scripts pin the KLayout 0.30.14 Python binding and the verifier pins klayout-tools commit `b78864e82bb0f44e320554c1fc0114e31745fc61`. The byte-for-byte GDS replay uses Linux x86-64. Run from this directory.

```sh
uv run --script generate.py --out /tmp/cryo-meander-rebuild
uv run --script verify.py --pdk "$PDK_ROOT/gf180mcuD"
```

`verify.py` regenerates every stream twice into scratch directories and compares the GDS, LEF, socket, SPICE and `structures.json` byte for byte against each other and the committed files, builds an untrimmed control (`trim=False`) that must reproduce the 24-of-48 bank pin coverage, then repeats both DRC decks, the LVS runs, the fault controls and the landing-window check against the committed reports, writing every `drc-*.json` and `lvs-*.json` report into the scratch directory. `--record` copies those reports in and rewrites the verification record once every check has passed; a plain replay leaves every committed report untouched.

Recorded reports spell committed inputs relative to the repository root, scratch-built inputs by their bare names, and deck paths under the pinned PDK as `$PDK_ROOT/gf180mcuD/libs.tech/...`. Moving the PDK to a different absolute path preserves those deck paths. For byte-identical native DRC reports, use a flat PDK installation matching the recorded `provenance.pdk` (`store_layout` is `flat` and `install` is `null`). KLT includes the installation layout and receipt in each report. Native DRC reports omit the console log, which contains per-run timestamps and memory readings. Rule results, coverage and deck provenance remain available for byte-for-byte comparison.

GDS regeneration is byte-exact on Linux only. The earlier bank streams reproduced on both Linux arm64 and amd64. On macOS arm64 (27.2.1, Python 3.12.11, KLayout binding 0.30.14), two builds agreed, but the nine GDS files differed from the committed bytes. Their sizes matched and `klayout.db.LayoutDiff` found equal geometry. The cause is unknown. The LEF, SPICE, socket and `structures.json` files matched.

`python3 -m unittest discover -s verification -p 'test_meanders.py'` replays the pin-clearance check on the committed streams in CI without the PDK. These are layout and extraction results; no structure has been measured.
