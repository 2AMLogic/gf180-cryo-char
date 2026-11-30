# Isolated transistors 401–416 and their bank

The sixteen isolated transistors of the [structure map](../../spec/structure-map.md) are built from the pinned GF180D FET PCell and placed in one bank. Every dimension comes from the map's target column. [Generator](generate.py) · [Replay and evidence](verify.py) · [Record](verification.json) · [PCell source digests](pcell-pins.json)

## Per-code table

Source W × L is the workbook column; target is the map's drawn GF180 geometry; extracted is what the PDK LVS runset reads back from the committed cell. No code is cut. Codes stay reserved for anything cut later.

| Code | Model | Source W × L | Target W × L | Extracted W × L | Cell outline (µm) | Body, well and guard nets from extraction | Status |
|---|---|---|---|---|---|---|---|
| 401 | `nfet_03v3` | 0.36 × 1 | 0.42 × 1.13 | 0.42 × 1.13 | 19.8 × 18.6 | DNWELL `vdd` · LVPWELL `c401_b` · guard `vss` (104 contacts) | built |
| 402 | `nfet_03v3` | 1 × 1 | 1 × 1.13 | 1 × 1.13 | 19.8 × 18.6 | DNWELL `vdd` · LVPWELL `c402_b` · guard `vss` (106 contacts) | built |
| 403 | `nfet_03v3` | 0.36 × 0.15 | 0.42 × 0.28 | 0.42 × 0.28 | 19.8 × 18.6 | DNWELL `vdd` · LVPWELL `c403_b` · guard `vss` (100 contacts) | built |
| 404 | `nfet_03v3` | 1 × 0.15 | 1 × 0.28 | 1 × 0.28 | 19.8 × 18.6 | DNWELL `vdd` · LVPWELL `c404_b` · guard `vss` (102 contacts) | built |
| 405 | `pfet_03v3` | 0.42 × 1 | 0.42 × 1.13 | 0.42 × 1.13 | 7.8 × 6.2 | own N-well body `c405_b` | built |
| 406 | `pfet_03v3` | 1 × 1 | 1 × 1.13 | 1 × 1.13 | 7.8 × 6.2 | own N-well body `c406_b` | built |
| 407 | `pfet_03v3` | 0.42 × 0.15 | 0.42 × 0.28 | 0.42 × 0.28 | 7.8 × 6.2 | own N-well body `c407_b` | built |
| 408 | `pfet_03v3` | 1 × 0.15 | 1 × 0.28 | 1 × 0.28 | 7.8 × 6.2 | own N-well body `c408_b` | built |
| 409 | `nfet_06v0` | 0.5 × 1 | 0.5 × 1.28 | 0.5 × 1.28 | 19.8 × 18.6 | DNWELL `vdd` · LVPWELL `c409_b` · guard `vss` (104 contacts) | built |
| 410 | `nfet_06v0` | 1 × 1 | 1 × 1.28 | 1 × 1.28 | 19.8 × 18.6 | DNWELL `vdd` · LVPWELL `c410_b` · guard `vss` (106 contacts) | built |
| 411 | `nfet_06v0` | 0.5 × 0.42 | 0.5 × 0.7 | 0.5 × 0.7 | 19.8 × 18.6 | DNWELL `vdd` · LVPWELL `c411_b` · guard `vss` (102 contacts) | built |
| 412 | `nfet_06v0` | 1 × 0.42 | 1 × 0.7 | 1 × 0.7 | 19.8 × 18.6 | DNWELL `vdd` · LVPWELL `c412_b` · guard `vss` (104 contacts) | built |
| 413 | `pfet_06v0` | 0.5 × 1 | 0.5 × 1.13 | 0.5 × 1.13 | 7.8 × 6.7 | own N-well body `c413_b` | built |
| 414 | `pfet_06v0` | 1 × 1 | 1 × 1.13 | 1 × 1.13 | 7.8 × 6.7 | own N-well body `c414_b` | built |
| 415 | `pfet_06v0` | 0.5 × 0.42 | 0.5 × 0.55 | 0.5 × 0.55 | 7.8 × 6.7 | own N-well body `c415_b` | built |
| 416 | `pfet_06v0` | 1 × 0.42 | 1 × 0.55 | 1 × 0.55 | 7.8 × 6.7 | own N-well body `c416_b` | built |

Codes 401 and 403 request 0.36 µm in the workbook; the body-tied PCell widens both to 0.42 µm, as the map records.

## Cells

Each NMOS is the foundry `nfet` PCell with Bulk Tie, one finger, 0.52 µm diffusion, 0.38 µm guard ring, contacts between fingers, the gate contact on top, and both `deepnwell` and `pcmpgr` set. The PCell draws the contacted P+ body inside the LVPWELL, the DNWELL, and a contacted P+ guard ring with its Metal1 loop around the DNWELL. The generator adds what the primitive leaves unconnected:

- the **DNWELL pickup**: a 0.42 µm contacted N+ strip with its Nplus extension in the lower band of the DNWELL, spanning the LVPWELL width, at least 0.96 µm inside the DNWELL edge and 1.13 µm from the LVPWELL; its Metal2 jumper leaves the ring at the cell's bottom edge as `vdd`;
- the **VSS connection**: a via on the guard ring's Metal1 at its upper-right corner and a Metal2 jumper to the cell's top edge as `vss`;
- **Metal2 jumpers** from the source, drain, gate and body pads over the ring to pads on the cell edges, raised to Metal3 pins `c<code>_s`, `c<code>_d`, `c<code>_g` and `c<code>_b`. The drain's pad sits between the gate landing above and the body tie beside it, so its jumper rises as a strip 0.09 µm right of the via's landing.

Each PMOS is the foundry `pfet` PCell with Bulk Tie in its own contacted N-well and no DNWELL. Its four jumpers stay on Metal1 and end in the same Metal3 pin names. The fifth source terminal `X` has no counterpart in [selection-readout.md](../../spec/selection-readout.md), so no shape, label or netlist pin carries it.

The NMOS cell outline is 19.8 × 18.6 µm with its origin inside the cell; the PMOS outline is 7.8 µm wide and 6.2–6.7 µm tall. [Coordinates and hashes](verification.json)

## Bank macro

`isofet_bank` places the cells in four rows of four (401–404, 405–408, 409–412, 413–416) on a 22.8 µm column pitch with 3.0 µm channels and a 3.0 µm margin. Its outline is the bounding box (1200, 1200) to (93000, 62090) nm, 91.8 × 60.9 µm or **5590 µm²**; the raw GDS origin is at its lower-left corner less 1.2 µm. [Bank netlist](isofet_bank.spice)

| Pin | Layer | Force/sense pair | Where |
|---|---|---|---|
| `c<code>_d` | Metal3 (42/10) | 1 | top edge of each cell |
| `c<code>_g` | Metal3 (42/10) | 2 | top edge of each cell |
| `c<code>_s` | Metal3 (42/10) | 3 | left edge of each cell |
| `c<code>_b` | Metal3 (42/10) | 4 | right edge of each cell |
| `vdd` | Metal2 (36/10) | — | bottom-left, (1500, 1500) nm |
| `vss` | Metal2 (36/10) | — | top-right, (92700, 53900) nm |

VDD runs on a Metal2 trunk at the left margin and below each NMOS row, collecting the eight DNWELL pickups; VSS runs on a trunk at the right margin and above each NMOS row, collecting the eight guard rings. No two supply rails cross. Every pin centre is in the record in bank nanometres for die placement; nothing above Metal3 is drawn, so Metal4 and Metal5 stay free for the selection routing in #90.

## Physical verification

**Native DRC.** The complete foundry deck (variant D, `decks=all,-density`) reports zero markers on every cell and on the bank; run standalone on the bank, its own log ends in `DRC RESULT: SUCCESS (0 violations)`. The deck executes 767 rule ids on the bank with every deck selected and 758 with the density deck excluded; the nine that differ are the die-level density rules DCF.1b, DCF.1d, PL.8, M1.4, M2.4, M3.4, M4.4, M5.4 and MT.3. Those measure coverage over the whole input extent, and DCF.6b forbids dummy COMP within 4 µm of a DNWELL, so no isolated-NMOS cell can satisfy them. Run once on the bank with the full deck they are the only markers, and the record keeps that run as the macro's density evidence for the die-level fill in #91. klt reports `coverage_unknown` for a run with an excluded deck; that is filed upstream as [klayout-tools#8338](https://github.com/2AMLogic/klayout-tools/issues/8338). [Reports](reports/)

**Curated DRC.** `klt drc --deck gf180mcu` reports four markers per transistor — `nplus.enclosing.comp.1`, `nplus.space.pcomp.1`, `pplus.enclosing.comp.1` and `pplus.space.ncomp.1` — on every cell (4), the bank (64) and, as a control, on each bare primitive of the four models (4). They all fall on the butted body tie the foundry PCell draws, which the native deck accepts (PP.3d, NP.3d, DF.11). The curated result remains recorded as a violation; the integration adds nothing to it. The deck gap is tracked in [klayout-tools#7969](https://github.com/2AMLogic/klayout-tools/issues/7969) and [#7970](https://github.com/2AMLogic/klayout-tools/issues/7970).

**LVS.** `klt lvs` with the PDK's own `gf180mcu.lvs` runset matches the bank against the reference generated from the same map rows: 16 of 16 transistors with gate length and width, 64 of 64 nets and 64 of 64 pins named by selection code. The two supplies carry no transistor terminal, so the runset drops them from the extracted netlist; they are shown by extraction instead. The curated extraction deck cannot hold an isolated 6V NMOS body ([klayout-tools#8337](https://github.com/2AMLogic/klayout-tools/issues/8337)), which is why the PDK runset is used.

**The three connections.** From the runset's extraction database, every isolated NMOS shows three distinct nets: its DNWELL polygon and pickup contacts are on `vdd`, its LVPWELL polygon and body-tie contact are on its own `c<code>_b`, and the 100–106 contacts of its guard ring are on `vss`. Every transistor's four terminals extract to `c<code>_d`, `c<code>_g`, `c<code>_s` and `c<code>_b` in that order. The layout provides the nets; holding the DNWELL at VDD, the body at or below DNWELL, and the guard at VSS so both well junctions stay reverse biased is the measurement condition [die-plan.md](../../spec/die-plan.md) states, and is not a property of the mask.

## Replay

Use the gf180mcuD variant of open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, KLayout CLI 0.30.12 on PATH for the native decks, and `klt` 0.9.2, which the verify script pins beside the KLayout 0.30.14 binding and gdsfactory 7.27.2 that the PDK PCell needs. The generator checks the PCell source digests before it runs.

```sh
uv run --script design/isolated-fets/generate.py --pdk "$PDK_ROOT/gf180mcuD"
uv run --script design/isolated-fets/verify.py --pdk "$PDK_ROOT/gf180mcuD"
```

The generator rewrites the sixteen cell streams, the bank and the reference. The verify script regenerates them into a scratch directory and byte-compares every one with the committed file, then reruns both DRC decks on each cell and the bank, the LVS runset and the extraction, and compares the record with `verification.json`. Pass `--record` to replace the streams, the reports and the record. The pin record is derived from the generator, never typed in.
