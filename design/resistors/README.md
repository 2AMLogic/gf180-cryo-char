# GF180D precision-resistor bank

One placeable macro, `pres_bank`, holds the eight precision resistors of selection codes 456–463 from the [structure map](../../spec/structure-map.md), each placed twice. `spec/selection-readout.md` reserves `ADDR[9]` for the replica of the precision resistors and rings, and the map says to place the second PRES1/PRES2 set as separate specimens with the same W/L. That makes **16 physical resistors**, two per code, and the per-code table below records it. The map's target column supplies every drawn W and L; `generate.py` parses those rows and nothing else.

| Code | NIST module | W × L (µm) | Device | Status | Replicas | Nominal R (Ω) |
|---|---|---|---|---|---|---:|
| 456 | PRES1/R2 | 0.8 × 20.45 | ppolyf_u | Built | 2 | 8,946.9 |
| 457 | PRES1/R3 | 6.18 × 20.45 | ppolyf_u | Built | 2 | 1,158.2 |
| 458 | PRES1/R1 | 0.8 × 0.8 | ppolyf_u | Built | 2 | 350.0 |
| 459 | PRES1/R4 | 6.18 × 0.8 | ppolyf_u | Built | 2 | 45.3 |
| 460 | PRES2/R2 | 1 × 20.65 | ppolyf_u_1k | Built | 2 | 20,650.0 |
| 461 | PRES2/R3 | 6.38 × 20.65 | ppolyf_u_1k | Built | 2 | 3,236.7 |
| 462 | PRES2/R1 | 1 × 1 | ppolyf_u_1k | Built | 2 | 1,000.0 |
| 463 | PRES2/R4 | 6.38 × 1 | ppolyf_u_1k | Built | 2 | 156.7 |

No code is cut. The nominal resistance is the deck's sheet resistance (350 Ω/□ for `ppolyf_u`, 1 kΩ/□ for `ppolyf_u_1k`) times L/W; it is not a measurement. Replica 0 is `d<code>_0_*` and replica 1 is `d<code>_1_*`; `ADDR[9]` selects between them. Codes 457 and 461 list `7=R3T` in the workbook; the map says that terminal is the bottom-force tap, so the bottom end carries `F2`/`S2` like every other code.

## Cell construction

Each code is one cell, `pres_<code>`, with its body along y and end 1 on top. The body follows the PDK PCell (`ppolyf_u_resistor`, `ppolyf_u_high_Rs_resistor`): `RES_MK` is the map's W × L, SAB overlaps it 0.28 µm across the width (0.1 µm along the length for the 1 kΩ flavour), and the PPLUS and RESISTOR marker follow the PCell. The PCell's 0.8 × 0.8 and 1 × 1 bodies fall under `SB.13`'s 2 µm² SAB minimum, so 458 and 462 widen the SAB sideways until it clears. Note the PCell's own parameter names are swapped relative to its descriptions (`l` is the width, `w` the length); the generator does not use the PCell interface for that reason.

The four-terminal Kelvin head is the port's addition. Each salicided poly end carries two 0.4 µm Metal1 islands on a 0.69 µm pitch, 0.29 µm apart: an inner sense island and an outer force island, each with its own contact row and its own via. The contacts stay 0.35 µm from the SAB edge (0.25 µm on the `ppolyf_u_1k` cells, whose SAB extends 0.1 µm along the length), clear of the 0.22 µm minimum of `PRES.7` and `HRES.8`. Each island leaves on its own Metal2 column past the body edge, so the sense lead never shares metal with the force lead. [Cell geometry](generate.py)

The bank places the sixteen cells in one row — replica 0, codes ascending, then replica 1 — and runs each force column straight to the macro edge; each sense column jogs beside its force column so the pair crosses the fill band together. End 1 (`F1`, `S1`) lands on the top edge and end 2 (`F2`, `S2`) on the bottom edge, matching the force/sense convention in [selection-readout.md](../../spec/selection-readout.md). A P+ substrate ring sits inside the fill border and is tied to `vss` pads at the west and east edges. [Pin table](verification.json) · [Socket descriptor](pres_bank.socket.json) · [LEF abstract](pres_bank.lef)

The outline is **156 × 85 µm** (13,260 µm², 0.013 mm²), lower-left at the origin. The cells occupy about 96 × 25 µm of it. The rest is density fill: `DPF.8` keeps dummy poly2 19.7 µm from every `RES_MK`, and `DCF.1b`/`PL.8`/`M1.4`–`M5.4` are global, so a standalone macro with resistor marks needs a fill border before it clears them. The pinned `fill_partitions.py` brings the bank to 37.8 % COMP, 44.6 % poly2 and 36.5–89.3 % metal ([fill report](pres_bank.fill.json), the script's own record before the landing trim below); the trim takes the metals to 31.3–51.6 % and leaves Metal2 at 36.5 %.

## Physical verification

All results are in [verification.json](verification.json) and replayed by `verify.py`.

- **DRC.** The bank and each cell pass the native GF180D deck (`gf180mcu.drc`, variant D, all decks) with zero violations across the 763 declared categories. Each cell is checked as a solo macro (both replicas of one code in the bank frame) because a bare 2–9 µm cell cannot carry the global density rules. The curated deck is also clean on all nine streams.
- **LVS.** The bank matches the generated reference: 33 nets, 16 devices, 33 pins, with L and W compared on both `ppolyf_u` and `ppolyf_u_1k`. Each cell extracts from the bank with exactly the map's W and L. Removing one SAB deletes both replicas of that resistor and reports 14 of 16 devices.
- **Kelvin wiring.** The pinned deck cannot see the fourth terminal: its resistor extractor takes the whole salicided end as one terminal, so it joins `F1` and `S1` into one net ([upstream gap](https://github.com/2AMLogic/klayout-tools/issues/8335)). LVS therefore names each end by its force pin. `verify.py` proves the four wires with a deck-independent `klt components` probe: on Metal1/Metal2/Via1 alone the 64 terminal pins are 64 separate components; adding the head poly (poly2 outside `RES_MK`) joined by contact merges exactly each sense with its own force, giving 32 pairs and leaving the body out. Two deliberate Metal1 straps on code 456 replica 0 confirm the probe: a force–sense strap passes LVS but merges the `F1` and `S1` component (64 components instead of 65), and a strap from the top sense to the bottom force merges both ends of the DUT into one four-terminal component (64 metal components, 32 head components instead of 33, and an LVS mismatch).
- **Landing window.** The [bus interface](../../layout/selection/README.md) reaches every pin with one Via2 stub from a 1.0 µm trunk on Metal3, and the decks merge dummy metal into drawn metal, so dummy fill over a pin is metal the stub lands on: `DM.n.3` keeps dummy 2.0 µm from drawn metal on its own layer, and one 6 µm fill square can touch two tracks a pitch apart. The pinned fill derives each layer's keep-out from that layer's own drawn metal only, so it kept Metal2 dummy off the pins but covered them with Metal1, Metal3, Metal4 and Metal5 dummy: all 66 generator pin boxes on the three upper layers (65 of the 65 LEF `RECT`s, plus the east `vss` pad that has no second LEF `PIN` block) and 64 on Metal1. `generate.py` now cuts a landing window out of those four layers after the fill runs, with the shared step in [`layout/selection/landing.py`](../../layout/selection/landing.py): every generator pin box (64 columns and both `vss` pads) grown by 2.5 µm, the trunk's half width plus `DM.n.3`, so a trunk centred anywhere on a pin clears the dummy. A cut piece left under MetalTop's `MT.1` or `MT.4` goes whole across all four dummy layers rather than staying as a sliver. The untrimmed build is the control: 66 of 66 generator pin boxes (65 of 65 LEF `RECT`s) under dummy on `42/4`, `46/4` and `81/4` at 62–100 %, 64 on `34/4` at 34–65 %; the committed stream has 0 of 66 on all four, and the whole window is clear. The trim costs Metal1 54.3 → 31.3 % and Metal3–5 89.3 → 51.6 %, all above the 30 % bound; Metal2 is untouched because its own-layer halo already keeps it off the pins.

| Check | Bank | Each of the eight cells |
|---|---|---|
| Native GF180D deck, 763 categories | clean | clean |
| Curated deck | clean (36 rules) | clean (35–36 rules) |
| LVS against the map-row reference | 33 / 16 / 33, match | extracts at the map W × L |
| Kelvin probe | 65 metal components, 32 head pairs | — |
| Dummy metal over the pins, `34/4` `42/4` `46/4` `81/4` | 0 of 66 generator boxes; the LEF declares 65 of them (untrimmed: 66 on Metal3–5, 64 on Metal1) | 0 of 10 |

## Placement

`pres_bank.lef` declares 65 pins on Metal2: the 64 `d<code>_<replica>_<F1\|S1\|F2\|S2>` terminals and `vss`. The east `vss` pad carries the same net and label but is not a second LEF PIN: klt 0.9.2 writes a duplicate `PIN` block for a repeated socket name ([upstream gap](https://github.com/2AMLogic/klayout-tools/issues/8336)), so the descriptor declares only the west pad. The abstract has no `USE POWER` pin; the bank has no supply other than the substrate tie. `klt socket-check` passes against the committed stream. Selection switches, bus routing and pad connections are #90; die-level DRC/LVS and precheck are #91 and #92.

## Replay

Use the gf180mcuD variant of open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, KLayout CLI on PATH and the pinned KLT 0.9.2. Both scripts pin the KLayout 0.30.14 Python binding and the SHA-256 of the shared GF180 fill script. Set `PDK_ROOT` to the directory holding `gf180mcuD`. Run from this directory.

```sh
uv run --script generate.py --pdk "$PDK_ROOT/gf180mcuD" --out /tmp/cryo-resistor-rebuild
uv run --script verify.py --pdk "$PDK_ROOT/gf180mcuD"
```

Pass `--fill-script /path/to/fill_partitions.py` to either script for an offline build. `verify.py` builds the bank twice from the map, requires both builds and the committed streams to be byte-identical, builds a third without the landing trim as the control that must show dummy over every pin, re-derives the abstract and compares it with the committed LEF, then repeats every check above; `--record` rewrites `verification.json`. The pin measurement also runs in CI without the PDK: `python3 -m unittest discover -s verification -p 'test_resistors.py'` replays it on the committed stream.
