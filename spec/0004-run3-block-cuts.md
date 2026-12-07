# 0004 — The device characterization block of the shared Run 3 die, and the specimens it sheds

Status: proposed

This decision changes no row or bound of Decision 0001. It records, under their select codes, the specimens the block the shared die places does not carry, as T2 asks ("Publish any additional freeze cuts by ID") and as the die plan asks ("Record each cut under its original select code"). It takes effect when the independently reviewed revision merges after operator ratification.

## Decision

The device characterization structures go to the wafer.space Run 3 die as one pad-free block, `cryo_char_block`, in the region the shared die's floorplan gives `cryo-char`: 3,048 × 1,000 µm, provisional ([2AMLogic/gf180-ws-run3](https://github.com/2AMLogic/gf180-ws-run3), `floorplan/regions.csv` at `c23f4003`). The block carries the readout controller, the 29 selection switch banks, MIM specimens 452 and 453 and the eleven specimen banks: 43 macros, 1.376 mm² of footprint in 3.048 mm².

Two specimens do not fit that region and are cut from this tape-out's block:

| Code | NIST module | Specimen | Footprint | Reason |
|---|---|---|---|---|
| 454 | PeriMIMC1 | 20 arrays of 14 × 14 MIM plates | 937.0 × 781.2 µm | Area: the shared die's `cryo-char` region is 3,048 × 1,000 µm; the full set needs about 3,048 × 1,850 µm |
| 455 | PeriMIMC2 | 20 arrays of 9 × 9 MIM plates | 940.8 × 785.0 µm | Area, as 454 |

Both codes stay reserved. Selecting either leaves the buses disconnected and READY low, as every cut code does ([selection and readout](selection-readout.md)).

The specimens themselves stand as built: their cells, their standalone DRC and LVS records and their extracted capacitances under [layout/mim](../layout/mim/README.md) are unchanged, and the selection switch bank that addresses them (bank 28) is unchanged. If the shared die grows the region to the outline the full set needs, the block plan takes both back without moving another macro ([layout/block/README.md](../layout/block/README.md)).

## Evidence

The fit study ([layout/block/fit-study.json](../layout/block/fit-study.json)) measures every master at its LEF abstract's size and places them by one fixed plan ([layout/block/floorplan.py](../layout/block/floorplan.py)):

| Scenario | Macros | Footprint | Outline | Share |
|---|---:|---:|---|---:|
| The delivered block, 454 and 455 cut | 43 | 1.376 mm² | 3,048 × 1,000 µm | 45% |
| The full set | 45 | 2.847 mm² | 3,048 × 1,830 µm | 51% |

The two perimeter MIM specimens are 52% of the full footprint. Side by side they are 1.89 mm wide and 0.79 mm tall, and neither fits beside the other macros, so the full set needs a band of its own and the region to grow from 1,000 to about 1,850 µm. At the occupancy of the 45-macro carrier the array routes were trial-routed on (50.2%, [the carrier](../flow/shuttle-stream/README.md#carrier-with-the-eleven-specimen-banks)) the same footprint asks for 1,860 µm, which agrees with the plan's 1,830 µm. The macro footprints alone are 93% of the region before any wire, strap or keepout.

Both outlines are placement estimates. The 45% the delivered block leaves open is for routing, power and keepouts; the transistor-array routing of #330 is the open risk.

## Scope

Decision 0001's T1 names the full-slot die this repository was to tape out on its own. By the operator direction of 2026-12-06 (2AMLogic/gf180-ws-run3#2, step 3) the structures move into a region of the shared die, and its top level and pad ring are not this repository's. This decision follows that direction; it changes no T-row and no bound.

The block's pins are the shared die's pad table and floorplan at the pinned commit: the nine measurement buses on the north edge, under their pads; `RO_OUT` and `READY` on the south edge, to `bidir[0]` and `bidir[1]`; `CLK` and `RST_N` from the shared clock and reset pads; `ADDR[0:9]`, `MEAS_EN` and `RO_EN` from the select register, on die; VDD and VSS from the template's supply pads. VDD and VSS are the only supplies; DVDD and DVSS are pad-ring rails the shared die ties to them.

The oscillator bank's receiver controls, `read` and `read_b`, were driven from the standalone package's `bidir[2]`. On the shared die that pad is SPI_SCLK. The retained oscillator measurement is the one the selection and readout decision already states: pair 1 forces and senses VRO, pair 2 returns the local ground, `RO_EN` enables the selected ring and `RO_OUT` carries the divided output. The receiver-mode readout has no on-die binding; this decision does not choose one. It is recorded as open in the block's contract for an operator ruling.

## Verification

- The cut codes stay reserved: the structure map keeps rows 454 and 455 as built, and the block's manifest and fit study list both under `cut_codes`.
- A cut code leaves the buses disconnected and READY low through the selector's `CUT_PATHS` parameter ([rtl/README.md](../rtl/README.md)), whose bit-level testbench visits every address with every path cut. The controller in the delivered block was synthesized before this decision with no path cut, so bits 454 and 455 are set at its next synthesis, which the block's routing already needs; until then bank 28's switches for 454 and 455 close on no specimen and READY rises for them. This is the one verification the block does not yet carry.
- The delivered block's own record: GDS, LEF abstract, DEF and reference netlist bound by digest in [layout/block/manifest.json](../layout/block/manifest.json), checked against each other in CI ([verification/test_block.py](../verification/test_block.py)), and on the Spot pool against the wafer.space precheck's deck set: compare matched with every boundary pin anchored, the open control mismatched, the three deck selections clean ([record](../layout/block/records/20261207-104052-7cfb2b4-cryo-char-block/record.md)).
