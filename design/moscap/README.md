# MOS and overlap capacitors

Codes 417–444 of the [structure map](../../spec/structure-map.md): seven MOS-capacitor
variants and twenty-one overlap variants. Sixteen codes are built as GF180D cells and
assembled into one placeable bank; four are cut pending a source review and eight were
already dropped. Every structure is one foundry FET PCell at the width, length and
finger count of the map's target column. The MOS capacitors are five parallel 40 × 40 µm
plates (nf = 1 each); the overlap capacitors are one ten-finger device. [Generator](generate.py)

## Per-code table

Bank pin coordinates are the Metal3 landing centres in µm from the bank origin, on the
left edge for the MOS capacitors and the right edge for the overlap cells. A terminal
marked `→ sub` lands on the p-substrate node, which the bank exposes once (see
[Body and substrate](#body-and-substrate)). [Drawn geometry](geometry.json)

| Code | NIST module | Status | GF180 device | Map W × L (µm) | Extracted W × L (µm) | Fingers × devices | Body tie | Bank pin (µm) | Reason |
|---|---|---|---|---|---|---|---|---|---|
| 417 | MOSCAP1 | **built** | nfet_03v3 | 40 × 40 | 40 × 40 | 1 × 5 | Bulk Tie | `s417_g` (−9.75, 42.12), `s417_sdb` → `sub` (−9.75, 0.25) | |
| 418 | MOSCAP2 | cut | — | — | — | — | — | — | npfet_01v8 reading unconfirmed; the map forbids generating it before the source review |
| 419 | MOSCAP3 | dropped | — | — | — | — | — | — | no matching threshold-implant option in GF180D (map) |
| 420 | MOSCAP4 | dropped | — | — | — | — | — | — | no matching threshold-implant option in GF180D (map) |
| 421 | MOSCAP5 | **built** | nfet_06v0 | 40 × 40 | 40 × 40 | 1 × 5 | Bulk Tie | `s421_g` (−9.75, 88.49), `s421_sdb` → `sub` (−9.75, 46.62) | |
| 422 | MOSCAP6 | **built** | pfet_06v0 | 40 × 40 | 40 × 40 | 1 × 5 | Bulk Tie | `s422_g` (−9.75, 135.67), `s422_sd` (−9.75, 93.79), `s422_b` (−9.75, 92.99) | |
| 423 | MOSCAP7 | **built** | nfet_06v0_nvt | 40 × 40 | 40 × 40 | 1 × 5 | Bulk Tie | `s423_g` (−9.75, 183.81), `s423_sdb` → `sub` (−9.75, 142.07) | |
| 424 | MOSCAPOVL1/R3 | **built** | nfet_03v3 | 0.36 × 0.38 | 0.36 × 0.38 | 10 × 1 | Guard Ring | `s424_g` (295.99, 2.68), `s424_sd` (295.99, 0.25), `s424_b` → `sub` (295.99, 1.04) | |
| 425 | MOSCAPOVL1/R2 | **built** | nfet_03v3 | 30 × 0.38 | 30 × 0.38 | 10 × 1 | Bulk Tie | `s425_g` (295.99, 40.65), `s425_sd` (295.99, 8.78), `s425_b` → `sub` (295.99, 7.98) | |
| 426 | MOSCAPOVL1/R1 | **built** | nfet_03v3 | 30 × 0.28 | 30 × 0.28 | 10 × 1 | Bulk Tie | `s426_g` (295.99, 77.82), `s426_sd` (295.99, 45.95), `s426_b` → `sub` (295.99, 45.15) | |
| 427 | MOSCAPOVL2/R3 | cut | — | — | — | — | — | — | npfet_01v8 reading unconfirmed; the map forbids generating it before the source review |
| 428 | MOSCAPOVL2/R2 | cut | — | — | — | — | — | — | npfet_01v8 reading unconfirmed; the map forbids generating it before the source review |
| 429 | MOSCAPOVL2/R1 | cut | — | — | — | — | — | — | npfet_01v8 reading unconfirmed; the map forbids generating it before the source review |
| 430 | MOSCAPOVL3/R3 | dropped | — | — | — | — | — | — | no matching threshold-implant option in GF180D (map) |
| 431 | MOSCAPOVL3/R2 | dropped | — | — | — | — | — | — | no matching threshold-implant option in GF180D (map) |
| 432 | MOSCAPOVL3/R1 | dropped | — | — | — | — | — | — | no matching threshold-implant option in GF180D (map) |
| 433 | MOSCAPOVL4/R3 | dropped | — | — | — | — | — | — | no matching threshold-implant option in GF180D (map) |
| 434 | MOSCAPOVL4/R2 | dropped | — | — | — | — | — | — | no matching threshold-implant option in GF180D (map) |
| 435 | MOSCAPOVL4/R1 | dropped | — | — | — | — | — | — | no matching threshold-implant option in GF180D (map) |
| 436 | MOSCAPOVL5/R3 | **built** | nfet_06v0 | 0.42 × 1.08 | 0.42 × 1.08 | 10 × 1 | Bulk Tie | `s436_g` (295.99, 85.41), `s436_sd` (295.99, 83.12), `s436_b` → `sub` (295.99, 82.32) | |
| 437 | MOSCAPOVL5/R2 | **built** | nfet_06v0 | 30 × 1.08 | 30 × 1.08 | 10 × 1 | Bulk Tie | `s437_g` (295.99, 122.58), `s437_sd` (295.99, 90.71), `s437_b` → `sub` (295.99, 89.91) | |
| 438 | MOSCAPOVL5/R1 | **built** | nfet_06v0 | 30 × 0.78 | 30 × 0.78 | 10 × 1 | Bulk Tie | `s438_g` (295.99, 159.75), `s438_sd` (295.99, 127.88), `s438_b` → `sub` (295.99, 127.08) | |
| 439 | MOSCAPOVL6/R3 | **built** | pfet_06v0 | 0.42 × 0.93 | 0.42 × 0.93 | 10 × 1 | Bulk Tie | `s439_g` (295.99, 167.35), `s439_sd` (295.99, 165.05), `s439_b` (295.99, 164.25) | |
| 440 | MOSCAPOVL6/R2 | **built** | pfet_06v0 | 30 × 0.93 | 30 × 0.93 | 10 × 1 | Bulk Tie | `s440_g` (295.99, 204.98), `s440_sd` (295.99, 173.10), `s440_b` (295.99, 172.30) | |
| 441 | MOSCAPOVL6/R1 | **built** | pfet_06v0 | 30 × 0.63 | 30 × 0.63 | 10 × 1 | Bulk Tie | `s441_g` (295.99, 242.60), `s441_sd` (295.99, 210.72), `s441_b` (295.99, 209.92) | |
| 442 | MOSCAPOVL7/R3 | **built** | nfet_06v0_nvt | 0.80 × 2.18 | 0.80 × 2.18 | 10 × 1 | Bulk Tie | `s442_g` (295.99, 251.54), `s442_sd` (295.99, 249.00), `s442_b` → `sub` (295.99, 248.20) | |
| 443 | MOSCAPOVL7/R2 | **built** | nfet_06v0_nvt | 30 × 2.18 | 30 × 2.18 | 10 × 1 | Bulk Tie | `s443_g` (295.99, 290.59), `s443_sd` (295.99, 258.85), `s443_b` → `sub` (295.99, 258.05) | |
| 444 | MOSCAPOVL7/R1 | **built** | nfet_06v0_nvt | 30 × 1.88 | 30 × 1.88 | 10 × 1 | Bulk Tie | `s444_g` (295.99, 329.64), `s444_sd` (295.99, 297.90), `s444_b` → `sub` (295.99, 297.10) | |

Codes stay reserved for every cut and dropped row. The four cut codes (418, 427–429)
use the map's unconfirmed `npfet_01v8` reading; the generator cuts them automatically
as long as the map keeps its "an independent source review must confirm this before
generation" sentence, and builds them as `pfet_03v3` the moment that sentence is
removed. Cut at the 2026-12-09 freeze if the review is still unrecorded.

Per plate or finger the drawn area is W × L: 1,600 µm² per MOS-capacitor plate (8,000 µm²
per cell over five plates) and 0.137–65.4 µm² per overlap finger (1.4–654 µm² per cell
over ten fingers). The module-3 overlap codes (424, 436, 439, 442) spread their ten
fingers over the map's 30 µm comb by setting the PCell's inter-finger diffusion length
to 2.87, 2.06, 2.23 and 0.84 µm, which puts the diffusion under the fingers at exactly
30.00 µm (the gate contacts of the ten fingers span 29.62, 29.19, 28.83 and 29.11 µm).
The other overlap codes and all plates keep the PCell's 0.52 µm default.

## The bank

`moscap_bank` places the four MOS capacitors in a left column with their pins on the
left edge and the twelve overlap cells in a right column with their pins on the right
edge, 4 µm apart, inside a 306.24 × 351.24 µm outline (layer 63/0) that measures
**107,564 µm²**. Every terminal leaves its cell as a via2 and a Metal3 pad and runs as a
0.4 µm Metal3 stub to a landing at the bank edge; no stub crosses another cell. The
34 bank pins follow the [selection readout](../../spec/selection-readout.md) and the
[selection bus interface](../../layout/selection/README.md): pair 1 is every `*_g`,
pair 2 every `*_sd`, pair 3 the four p-channel `*_b` (422, 439–441). The twelve
p-substrate landings are never on a bus: the bank exposes them once as `sub`
(see [Body and substrate](#body-and-substrate)), which the interface ties to VSS. The
stream carries the pinned density fill so the full deck is clean; drop the
`moscap_bank__density_fill` cell before die-level fill. [Placements and landings](geometry.json)

[moscap_bank.socket.json](moscap_bank.socket.json) is the bank's `klt.socket/1`
descriptor for the die integrator: the 34 landings under their contract names
(`F1_417` … `F3_441` from the interface's `naming.dut_pin`, and `VSS` for `sub`) on
Metal3 with their labels on 42/10, at the positions `geometry.json` records. The
stream keeps its `s<code>_<role>` and `sub` labels — relabelling the pads would
re-record every DRC and LVS run below — so only the socket translates. That is why
`klt socket-check` reports the committed socket's 34 pins `missing` against the
committed stream; the same descriptor under the stream's own labels passes every
check (measured, KLT 0.9.3.dev), and `verification/test_bus_interface.py` checks the
socket's names against the contract and its positions against `geometry.json`.
The bank is the one family whose pins land on Metal3, the interface's trunk layer,
one layer above its Metal2 pin layer. [Upstream gap](https://github.com/2AMLogic/klayout-tools/issues/8370)

## Body and substrate

Each cell exposes its body as its own code-named terminal, so a standalone compare shows
the three terminals of every overlap cell and of 422 separately and the two terminals of
the other MOS capacitors. Inside the bank the p-substrate is one node: it carries the
nine NMOS overlap bodies and the strapped S/D/B of 417, 421 and 423. The bank therefore
labels that node once as `sub` and lists the twelve code-named landings on it in
`geometry.json`. The four p-channel cells keep separate N-well bodies (`s422_b`,
`s439_b`, `s440_b`, `s441_b`). The selection network must not treat two `sub` landings
as isolated terminals: the [bus interface](../../layout/selection/README.md) ties the
node to VSS (`vss_roles` on its n-channel classes), so a built n-channel code carries
bus pins for its `*_g` and, for an overlap cell, its `*_sd` only.

## Physical verification

The PDK's own LVS runset (`gf180mcu.lvs`, KLayout 0.30.12) is the LVS of record. It
recognises every device flavour from the drawn markers, so the native-Vt cells compare
as `nfet_06v0_nvt`, not as a collapsed `nfet`. Each of the sixteen cells matches its
netlist — 5 or 10 devices, 2 or 3 nets and the same pins, W and L compared — and the
bank matches at 140 devices, 34 nets and 34 pins with every pin paired with its own name.
The extracted netlist is also read back: every NFET body sits on its cell's body pin
(or on `sub` in the bank) and every PFET body on its N-well pin, never on the runset's
global `SUB`. [LVS, DRC and controls](verification.json) · [Cell netlists](moscap_cells.spice) · [Bank netlist](moscap_bank.spice)

All sixteen cells and the bank pass the native GF180D deck with zero markers across the
763 categories of the complete variant-D run. Cells are checked with the density deck
excluded (`decks=all,-density`) because its ten rules are die-level coverage checks
that need the fill; the bank is checked with every deck after the pinned fill.
On klt's curated deck the only findings are the PCell bulk tie's butted P+/N+ implant:
four markers per `Bulk Tie` instance, none on the guard-ring cell. Running the same deck
on the sixteen bare PCell variants reproduces exactly four per instance, and the bank's
124 equal that control; the native deck has explicit butted-implant rules (CO.5a, CO.5b)
and is clean.

Four negative controls fail as they must: writing the native-Vt model as the 6 V model,
writing code 424's 0.36 µm width as 0.42 µm, and opening all five body vias of 417 each
turn the compare into a mismatch. Opening the single guard-ring via of 424 still
compares equal — the runset reconciles a body left on the global substrate with the
reference's named body net — but the read-back sees every body on `SUB`, which is why
the body assertion is part of the record. A single opened body via on 417 also compares
equal, because the substrate is one node and the other four taps still tie the SD bus.

## Port decisions

- **PDK PCells, not gLayout.** gLayout 0.2.0 does not install on the pinned interpreter
  (its `numpy==1.24.0` pin needs `distutils`) and 0.1.1 ships no gf180 module; the
  native-Vt device the map names exists only as the foundry PCell, and one generator
  covers all sixteen codes.
- **Code 424 uses the guard ring.** The bulk tie beside contacted fingers clamps W to
  0.42 µm, so the 0.36 µm width of the map needs `bulk=Guard Ring`, which keeps W and
  ties the body through the ring. Inside a ring no stub fits, so its via1s sit in the
  PCell's own 0.38 µm contact squares.
- **Plate pitch follows the dual gate.** The 6 V p-channel dual gate is 44.99 µm wide, so
  plates are placed at the PCell width plus 1 µm (45.0–48.5 µm) to meet DV.2's 0.44 µm.
- **No metal over the gate between the G and SD buses.** The SD bus runs below the poly
  end-caps and the gate bus above the gate contacts, so the only G-to-SD capacitance is
  the device itself.
- **Native-Vt LVS gap filed upstream.** klt's curated engine has no `nfet_06v0_nvt` class
  and its `subckt-call` map collapses the model to `nfet`: [klayout-tools#8334](https://github.com/2AMLogic/klayout-tools/issues/8334).
  Nothing is worked around locally; the foundry runset is used instead.

## Replay

Use the gf180mcuD variant of open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, the
KLayout CLI on PATH (0.30.12 recorded), released KLT 0.9.2 and the KLayout 0.30.14 Python
binding. Run from this directory.

```sh
uv run --script generate.py --pdk "$PDK_ROOT/gf180mcuD" --fill-script /path/to/fill_partitions.py
uv run --script verify.py --pdk "$PDK_ROOT/gf180mcuD" --fill-script /path/to/fill_partitions.py
```

The generator checks the SHA-256 of the shared GF180 fill script before using it and
downloads it when `--fill-script` is omitted. `verify.py` regenerates every output into
a scratch directory and compares the six recorded files and the socket descriptor byte
for byte before running LVS, both DRC decks, the bare-PCell control and the negative
controls; without `--record` it then
compares the results with `verification.json`. [Pinned fill generator](https://github.com/2AMLogic/gf180-efuse-otp/blob/5ff12fe481ca9c52c653896f298aea3241184c51/layout/fill_partitions.py)
