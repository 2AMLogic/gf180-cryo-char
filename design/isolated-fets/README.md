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

`isofet_bank` places the cells in four rows of four (401–404, 405–408, 409–412, 413–416) on a 22.8 µm column pitch with 3.0 µm channels and a 3.0 µm core margin inside a 15 µm density-fill perimeter. Its outline is the bounding box (−13800, −13800) to (108000, 77090) nm, 121.8 × 90.9 µm or **11,070 µm²**; the raw GDS origin sits inside the macro, and every pin centre is recorded in bank nanometres. [Bank netlist](isofet_bank.spice) · [Fill report](isofet_bank.fill.json)

| Pin | Layer | Force/sense pair | Where |
|---|---|---|---|
| `c<code>_d` | Metal3 (42/10) | 1 | top edge of each cell |
| `c<code>_g` | Metal3 (42/10) | 2 | top edge of each cell |
| `c<code>_s` | Metal3 (42/10) | 3 | left edge of each cell |
| `c<code>_b` | Metal3 (42/10) | 4 | right edge of each cell |
| `vdd` | Metal2 (36/10) | — | bottom-left corner, (−13500, −13500) nm |
| `vss` | Metal2 (36/10) | — | top-right corner, (107700, 76790) nm |

VDD runs on a Metal2 trunk at the left of the core and below each NMOS row, collecting the eight DNWELL pickups and exiting to the bottom-left perimeter corner; VSS runs on a trunk at the right of the core and above each NMOS row, collecting the eight guard rings and exiting to the top-right perimeter corner. No two supply rails cross. Drawn routing stops at Metal3 (nothing is drawn on Metal4, Metal5 or MetalTop); the pinned GF180 density-fill script populates dummy layers (`22/4`, `30/4`, `34/4`, `36/4`, `42/4`, `46/4`, `81/4`) in a separate subcell `isofet_bank__density_fill`, bringing the standalone macro to 49.53 % COMP, 49.72 % Poly2, 55.67 % Metal1, 37.84 % Metal2, 67.25 % Metal3 and 90.22 % Metal4/Metal5 while keeping the dummy fill isolated in its own subcell for die-level routing and fill in #90/#91.

## Physical verification

**Native DRC.** The complete foundry deck (`gf180mcu.drc`, variant D, `decks=all`) reports `status: clean` and zero violations across all 763 declared categories on the filled bank and on every one of the sixteen cells. Each bare cell (8–20 µm) is checked inside a solo filled macro frame because global density rules measure coverage over the input extent (NMOS cells in a 7 µm perimeter frame; PMOS cells in a 40 × 40 µm frame with a P+ substrate ring, matching `design/resistors`). No rule or sub-deck is excluded or waived. [Reports](reports/)

**Curated DRC.** `klt drc --deck gf180mcu` reports four markers per transistor — `nplus.enclosing.comp.1`, `nplus.space.pcomp.1`, `pplus.enclosing.comp.1` and `pplus.space.ncomp.1` — on every cell (4), the bank (64) and, as a control, on each bare primitive of the four models (4). They all fall on the butted body tie the foundry PCell draws, which the native deck accepts (PP.3d, NP.3d, DF.11). The curated result remains recorded as a violation; the integration adds nothing to it. The deck gap is tracked in [klayout-tools#7969](https://github.com/2AMLogic/klayout-tools/issues/7969) and [#7970](https://github.com/2AMLogic/klayout-tools/issues/7970).

**Landing window.** The bank's two Metal2 supply pads get the [pin landing window](../../layout/selection/README.md#pin-landing-window) every other structure macro cuts after its fill (#171): the decks merge dummy metal into drawn metal and `DM.n.3` keeps dummy 2.0 µm from drawn metal on its own layer, and the die plan holds the eight DNWELL pickups at VDD and the guard rings at VSS ([die-plan.md](../../spec/die-plan.md)), so the integration must land on both pads. The pinned fill put dummy over **both** pads, `vdd` and `vss`, on `34/4`, `42/4`, `46/4` and `81/4`, 100 % of each. `generate.py` cuts the window out of those four layers after the fill runs, with the shared step in [`layout/selection/landing.py`](../../layout/selection/landing.py): every declared pad grown by 2.5 µm, the trunk's half width plus `DM.n.3`, clipped to the outline. The declared pad is the 0.6 µm Metal2 pad the generator draws at the trunk's corner end under the label. The untrimmed build (`--no-trim`) is the control: 2 of 2 pads under dummy on all four layers; the committed stream has **0** on all four layers and the whole window clear. The window is 19.22 µm² over 0.17 % of the bank, 9.61 µm² at each corner, and each pad sits whole inside it after the clip. The trim takes the bank's Metal1 55.67 → 55.49 % and Metal3 67.25 → 67.07 % and Metal4 and Metal5 90.22 → 90.04 %, all above the 30 % bound; Metal2 stays at 37.84 % because its own-layer halo already keeps it off the pads. The native deck stays `clean` and the LVS record is unchanged. The fill receipt carries the script's own, pre-trim figures; the post-trim density and the per-pad coverage are in the record's `landing` entry. [Record](verification.json)

**LVS.** `klt lvs` with the PDK's own `gf180mcu.lvs` runset matches the bank against the reference generated from the same map rows: 16 of 16 transistors with gate length and width, 64 of 64 nets and 64 of 64 pins named by selection code. The two supplies carry no transistor terminal, so the runset drops them from the extracted netlist; they are shown by extraction instead. The curated extraction deck cannot hold an isolated 6V NMOS body ([klayout-tools#8337](https://github.com/2AMLogic/klayout-tools/issues/8337)), which is why the PDK runset is used.

**The three connections.** From the runset's extraction database, every isolated NMOS shows three distinct nets: its DNWELL polygon and pickup contacts are on `vdd`, its LVPWELL polygon and body-tie contact are on its own `c<code>_b`, and the 100–106 contacts of its guard ring are on `vss`. Every transistor's four terminals extract to `c<code>_d`, `c<code>_g`, `c<code>_s` and `c<code>_b` in that order. The layout provides the nets; holding the DNWELL at VDD, the body at or below DNWELL, and the guard at VSS so both well junctions stay reverse biased is the measurement condition [die-plan.md](../../spec/die-plan.md) states, and is not a property of the mask.

## Replay

Use the gf180mcuD variant of open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, KLayout CLI 0.30.12 on PATH for the native decks, and `klt` 0.9.2, which the verify script pins beside the KLayout 0.30.14 binding and gdsfactory 7.27.2 that the PDK PCell needs. Both scripts check the PCell source digests and the SHA-256 of the shared GF180 density-fill script before running; pass `--fill-script /path/to/fill_partitions.py` for an offline build. [Pinned fill generator](https://github.com/2AMLogic/gf180-efuse-otp/blob/5ff12fe481ca9c52c653896f298aea3241184c51/layout/fill_partitions.py)

```sh
uv run --script design/isolated-fets/generate.py --pdk "$PDK_ROOT/gf180mcuD"
uv run --script design/isolated-fets/verify.py --pdk "$PDK_ROOT/gf180mcuD"
```

The generator rewrites the sixteen cell streams, the filled bank, its fill report and the reference. The verify script regenerates them into a scratch directory and byte-compares every one with the committed file, then reruns both DRC decks on each cell (native DRC in its solo fill frame, curated DRC on the bare cell) and the bank, the LVS runset and the extraction, then builds the untrimmed control (`--no-trim`) and measures the landing window of both supply pads: dummy over both on the control, none on the committed stream, the whole window clear and the metal density after the cut against the fill's bounds, and compares the record with `verification.json`. Pass `--record` to replace the streams, the reports and the record. The pin record is derived from the generator, never typed in.
