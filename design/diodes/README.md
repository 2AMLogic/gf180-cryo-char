# GF180D area diodes

Four specimens from the area-diode rows of the [structure map](../../spec/structure-map.md), each five parallel 40 × 40 µm junctions drawn by the foundry diode PCell at 5/6 V inside a p-substrate tap ring, plus the bank that stacks them as a placeable macro. Codes 445 and 450 share one geometry and 446 and 451 another, but every workbook cell keeps its own selection code, cell and placement.

| Code | Workbook cell | NIST specimen | Source device | GF180D port | Status |
|---|---|---|---|---|---|
| 445 | AreaDiodes!B3 | AreaDiode1 | sky130_fd_pr__diode_pw2nd_05v5 | diode_nd2ps_06v0, five parallel 40 × 40 junctions | Built |
| 446 | AreaDiodes!B13 | AreaDiode2 | sky130_fd_pr__diode_pd2nw_05v5 | diode_pd2nw_06v0, five parallel 40 × 40 junctions | Built |
| 447 | AreaDiodes!B23 | AreaDiode3 | sky130_fd_pr__diode_pw2nd_05v5_lvt | — | Dropped: no matching threshold-implant option for this structure in GF180D |
| 448 | AreaDiodes!B33 | AreaDiode4 | sky130_fd_pr__diode_pd2nw_05v5_lvt | — | Dropped: no matching threshold-implant option for this structure in GF180D |
| 449 | AreaDiodes!B43 | AreaDiode5 | sky130_fd_pr__diode_pw2nd_05v5_nvt | — | Dropped: no matching threshold-implant option for this structure in GF180D |
| 450 | AreaDiodes!B53 | AreaDiode6 | sky130_fd_pr__diode_pw2nd_05v5 | diode_nd2ps_06v0, five parallel 40 × 40 junctions | Built |
| 451 | AreaDiodes!B63 | AreaDiode7 | sky130_fd_pr__diode_pd2nw_05v5 | diode_pd2nw_06v0, five parallel 40 × 40 junctions | Built |

No code is cut in this record. The generator reads the seven rows itself and refuses to run if they change, a dropped row keeps its reserved code, and `--cut <code>` removes one placement from the bank for the freeze-time cut check. A cut is CLI-only: the map row stays built, a row marked `Cut` is refused, and cutting every code is refused because the bank would be empty.

## Specimens

Each specimen is one row of five junctions on a 45.68 µm pitch with the PCell's default 0.36 µm side tap, a 2 µm Metal1 strap above the row stubbed into every plate, a 2 µm Metal2 strap below it with a four-via column on every tap, and a p+ tap ring around the whole row. The outline is **235.48 × 99.12 µm** (23,340.8 µm²) anchored at (0,0). The 22 µm bands above and below the junction row are empty of front-end layers on purpose: a standalone stream has to meet the global Poly2 density, and the fill lattice needs two 6 µm rows at 8 µm pitch to reach it. [Verification record](verification.json)

| Code | Junction class | Extracted per junction | Per specimen | Outline |
|---|---|---|---|---|
| 445, 450 | diode_nd2ps_06v0 | 1600.0 µm², 160.0 µm | 5 × 1600.0 µm² = 8000.0 µm², 800.0 µm | 235.48 × 99.12 µm |
| 446, 451 | diode_pd2nw_06v0 | 1600.0 µm², 160.0 µm | 5 × 1600.0 µm² = 8000.0 µm², 800.0 µm | 235.48 × 99.12 µm |

The map's target is five parallel 40 × 40 µm junctions; extraction finds exactly that area and perimeter on every one of the twenty devices, and the LVS comparison includes both parameters.

### Terminals and ties

The source terminals are `1=C1 2=A1`; the [readout](../../spec/selection-readout.md) assigns pair 1 to the anode and pair 2 to the cathode and holds the well or substrate ties at their permitted potentials. The two classes tie differently, and the generator states each in its netlist:

- **diode_nd2ps_06v0 (445, 450)**: an N+ junction in the p-substrate. The anode *is* the substrate, so the five P+ ties are strapped on Metal2 to the ring's lower bar and the anode terminal is `VSS`. The cathode is the N+ plate on `C<code>`. Pair 1 of these two codes is therefore the substrate itself: the bank's `F1_445` and `F1_450` pins sit on the `VSS` rail and must be held at VSS whenever 445 or 450 is selected.
- **diode_pd2nw_06v0 (446, 451)**: a P+ junction in its own N-well. The anode is the P+ plate on `A<code>` (pair 1) and the cathode is the N-well through its N+ tap on `C<code>` (pair 2). The p-substrate around every well is tied to `VSS` by the ring, which keeps the well-to-substrate junction reverse biased as long as VSS stays at or below the cathode.

Per-specimen pins, in µm from the specimen origin and all on Metal2: `VSS` on the rail at the left edge (0.50, 49.56); the cathode or anode exit at the right edge (234.98, 72.185); the pd2nw cathode exit at (234.98, 27.56). Each exit is a 1 µm Metal2 line that crosses the ring's Metal1 side bar without a via and reaches the outline.

## Bank

`area_diode_bank` stacks the four specimens at x = 0 and y = 0, 109.12, 218.24 and 327.36 µm with a 10 µm gap and carries the `VSS` rail along the whole left edge. It draws its pins against the [selection bus interface](../../layout/selection/README.md), whose diode class has a shared sense contact: every specimen exposes one DUT pin per terminal, `F1_<code>` for the anode and `F2_<code>` for the cathode, on Metal2 as the interface requires. The outline is **240.48 × 426.48 µm**, 102,559.9 µm² (0.103 mm²), anchored at (0,0). [Socket descriptor](area_diode_bank.socket.json) · [LEF abstract](area_diode_bank.lef)

| Pin | Layer | x (µm) | y (µm) | Terminal |
|---|---|---|---|---|
| `F1_445` | Metal2 | 0.50 | 52.06 | `VSS` |
| `F1_450` | Metal2 | 0.50 | 270.30 | `VSS` |
| `VSS` | Metal2 | 0.50 | 424.48 | `VSS` |
| `F2_445` | Metal2 | 239.98 | 72.19 | `C445` |
| `F2_446` | Metal2 | 239.98 | 136.68 | `C446` |
| `F1_446` | Metal2 | 239.98 | 181.31 | `A446` |
| `F2_450` | Metal2 | 239.98 | 290.43 | `C450` |
| `F2_451` | Metal2 | 239.98 | 354.92 | `C451` |
| `F1_451` | Metal2 | 239.98 | 399.55 | `A451` |

The verification record repeats every pin centre in nanometres. The sense branch of each pair leaves from the DUT side of its force switch, as the interface specifies, so the bank draws no sense pins.

## Physical verification

Released KLT 0.9.2 matched every specimen against its own netlist generated from the same map rows: five devices with area and perimeter compared, and two nets for 445 and 450 or three for 446 and 451, every pin anchored by name. The bank matched seven nets, twenty devices and seven terminals against the bank netlist, and extraction places all eight DUT pins on their terminal's net, including the two pair-1 pins of 445 and 450 on `VSS`. `klt socket-check` passes the stream against the descriptor and `klt lef-abstract` covers all nine pins with none unroutable. [LVS request](lvs.json) · [LVS report](lvs.report.json) · [Extraction](extract.report.json) · [Extracted bank netlist](area_diode_bank.extracted.spice)

All five filled streams pass the curated deck and the native GF180D deck with zero markers across the 763 categories of the complete variant-D run. The fill meets every global bound with margin: COMP 52.9 % and Poly2 20.9 % per specimen, 47.8 % and 18.7 % in the bank, and every metal between 52.7 % (Metal2, M2.4) and 86.4 %. [Native DRC report](drc-native.json) · [Fill receipts](area_diode_bank.fill.json)

**Landing window.** Every stream gets the [pin landing window](../../layout/selection/README.md#pin-landing-window) the selection bus needs at a Via2 stub: the decks merge dummy metal into drawn metal and `DM.n.3` keeps dummy 2.0 µm from drawn metal on its own layer, so dummy fill over a pin pad is a die-level violation where the stub lands. The pinned fill put dummy over all **9** bank pads and every specimen pad, 2 on 445 and 450 and 3 on 446 and 451, on `34/4`, `42/4`, `46/4` and `81/4`. `generate.py` cuts the window out of those four layers after the fill runs, with the shared step in [`layout/selection/landing.py`](../../layout/selection/landing.py): every declared pad grown by 2.5 µm, the trunk's half width plus `DM.n.3`, clipped to the outline. The declared pad is the top-level Metal2 box under each pin label, which is what the [LEF abstract](area_diode_bank.lef) declares for the pin: the 1 µm exit line at the right edge, and the whole `VSS` rail for the three pins that sit on it. The untrimmed build (`--no-trim`) is the control: 9 of 9 bank pads and every specimen pad under dummy; the committed streams have **0** on all four layers and the whole window clear. The window is 1,762.68 µm² over 1.72 % of the bank, and 503.64 µm² (445, 450) or 660.36 µm² (446, 451) over 2.16 % or 2.83 % of a specimen. The trim takes the bank's Metal1 61.00 → 60.77 % and Metal3, Metal4 and Metal5 80.62 → 78.92 %, and a specimen's Metal1 61.96 → 61.88 % (445, 450) or 61.69 % (446, 451) and Metal3 to Metal5 86.37 → 84.38 % or 83.84 %, all above the 30 % bound; Metal2 stays at 59.99 % in the bank and 63.75 % or 52.67 % in a specimen because its own-layer halo already keeps it off the pins. The fill receipts carry the fill script's own, pre-trim figures; the post-trim density and the per-pad coverage are in the record's `landing` entries. [Record](verification.json)

Two controls show the checks bite. Removing any one code with `--cut` leaves a three-specimen bank that matches its reduced netlist and passes both decks. Cutting the middle cathode stub of 445 in the committed bank adds an eighth physical net and fails LVS.

## Sources

gLayout at the pinned commit has no diode primitive, so the junctions come from the open_pdks `f6eeac7` PCells `diode_nd2ps` and `diode_pd2nw` with `wa = la = 40 µm`, `cw = 0.36 µm` and `volt = 5/6V`; the generator checks the PCell parameter coercion and the SHA-256 of every PCell source file it loads. The substrate ring is gLayout's `tapring`, drawn from the mapped GF180 rules. Everything else is klayout.db assembly, and the streams are filled with the pinned GF180 density-fill script. Nothing was traced from the SKY130 layout. [PCell digests](pdk-pins.json)

## Replay

Use the gf180mcuD variant of open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, KLT 0.9.2 and KLayout CLI on PATH, with `PDK_ROOT` set to the directory holding `gf180mcuD`. The generator pins the KLayout 0.30.14 Python binding with gdsfactory 7.27.2 for the PCells, gLayout `9727626` on Python 3.10 for the ring, and the fill script by SHA-256. `verify.py` regenerates every stream and compares it byte for byte before repeating extraction, LVS, the socket check, the abstract, both decks, the cut banks and the severed-strap control, then builds the untrimmed control and measures the landing window of every pin: dummy over every pad on the control, none on the committed stream, the whole window clear and the metal density after the cut against the fill's bounds; it takes about four minutes. `--no-trim` leaves the fill over the pins, the untrimmed control. Pass `--fill-script /path/to/fill_partitions.py` to `generate.py` for an offline build. Run from this directory.

```sh
uv run --script generate.py --pdk "$PDK_ROOT/gf180mcuD" --out /tmp/cryo-diode-rebuild
uv run --script verify.py --pdk "$PDK_ROOT/gf180mcuD"
```

The regenerated streams, netlists, descriptor and fill receipts match the committed files byte for byte, a fresh LEF abstract matches the committed one, and the [LVS request](lvs.json), [LVS report](lvs.report.json), [extraction](extract.report.json) and [native DRC report](drc-native.json) are rendered afresh and must match their committed files too; only the wall clock KLT took and the other PDK roots it searched are left out of that comparison, since neither repeats from one run or host to the next. `verify.py --record` rewrites the verification record, the abstract and those four files after an intentional change. The pin measurement also runs in CI without the PDK: `python3 -m unittest discover -s verification -p 'test_area_diodes.py'` replays it on the committed streams.
