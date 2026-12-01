# Proposed placement of the two perimeter MIM specimens

**Status: proposed for independent engineering and market review.** Applies to codes 454 and 455 in the GF180D port. The 175 µm square defines the edge clearance around one plate grid. The separation of repeated grids determines the area reserved for these two specimens. The parent decision, [0001](0001-characterization-targets.md), is ratified and merged; this record only fixes the window pitch.

| Code | Plate width and height | Plate centers per axis | Plate pitch | Plate-edge span | Clearance to each window edge |
|---|---:|---:|---:|---:|---:|
| 454 | 5 µm | 14 | 12.4 µm | 166.2 µm | 4.4 µm |
| 455 | 10 µm | 9 | 20 µm | 170 µm | 2.5 µm |

Repeat each grid in five columns and four rows. With the first plate center at (175i, 175j) µm for i = 0…4 and j = 0…3, the design window starts 6.9 µm below and left of that center for code 454, and 7.5 µm below and left for code 455. It extends 175 µm in each direction, so neighbouring windows abut. The outline is a design coordinate. Its meaning is measurable from the plate mask and grid placements without introducing a new physical mask. Total plate counts are 3,920 and 1,620.

## Derivation of the pitch

An earlier revision chose a 260 µm pitch so that each standalone macro met the density minima. The operator ruled on 2026-11-30 (round 20261130-r22, q8, option 1) that the pitch is derived against the die-level rule instead. The pinned deck (open_pdks f6eeac7, `density.rb`) evaluates DCF.1b (COMP ≥ 25%), PL.8 (Poly2 ≥ 14%), M1.4, M2.4, M3.4, M4.4, M5.4 and MT.3 (each metal ≥ 30%) as one ratio, layer area over the area of the extent of the layout being checked. Decision 0001 T1 checks that on the full 3,932 × 5,122 µm die (20.1397 mm²), so a macro's own coverage is not a gate.

The measurement is [die-density.json](../layout/mim/die-density.json), made by `layout/mim/die_density.py` and tested in `verification/test_mim_density.py`. It takes the template die's ratios from its committed precheck density log (record `20261126-151012-c937349-die`): COMP 46.39%, Poly2 36.18%, Metal1 43.88%, Metal2 41.50%, Metal3 46.98%, Metal4 51.01%, Metal5 and MetalTop 43.79%. It then assumes the worst case: the four macros contribute no coverage and each displaced template region was fully covered, so each ratio falls by the macros' footprint share of the die.

| Window pitch | Footprint of all four macros | Share of die | Worst-case DCF.1b / PL.8 | Worst-case M1.4 / M2.4 / M3.4 / M4.4 / M5.4 and MT.3 | All rules pass |
|---|---:|---:|---:|---|---|
| 175 µm | 1.5451 mm² | 7.67% | 38.72% / 28.51% | 36.21 / 33.83 / 39.31 / 43.33 / 36.12 % | yes, smallest margin 3.83 points (M2.4) |
| 260 µm | 2.7298 mm² | 13.55% | 32.84% / 22.63% | 30.33 / 27.95 / 33.42 / 37.45 / 30.23 % | no, M2.4 fails the bound |

The die-level rule therefore permits the tightest pitch the window allows, 175 µm; the 260 µm pitch is not needed for density and is not even guaranteed by this bound. Any density the macros do contribute only adds margin. The integrated die's own precheck remains the final gate for these rules.

A bare 175 µm pitch leaves 8.8 µm and 5.0 µm between windows. The pinned fill generator keeps 6 µm from the top plate, so it cannot fill the gaps and refuses to write a stream for these two macros (standalone Metal3 coverage is 13.6% to 15.1%). Codes 454 and 455 are therefore delivered unfilled. Run alone, the native deck reports exactly the eight die-level rules above on each of them and nothing else; `verify.py` requires that exact set, and the curated deck is clean.

## Core area

The routed Kelvin outlines for codes 454 and 455 together occupy 1.4705 mm² at 175 µm (937.0 × 781.2 and 940.8 × 785.0 µm), 11.40% of the 12.9020 mm² snapped core. At 260 µm they occupied 2.6553 mm² (20.58%). Choosing 175 µm releases 1.1847 mm², the 9.18% of the core that the 260 µm pitch spent. The candidate floorplan keeps its earlier macro positions, so that space is released but not yet reclaimed. [Placed bounds and core dimensions](../layout/mim/power-grid.json)
