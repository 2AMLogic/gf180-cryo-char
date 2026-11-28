# Proposed placement of the two perimeter MIM specimens

**Status: proposed for independent engineering and market review.** Applies to codes 454 and 455 in the GF180D port. The 175 µm square defines the edge clearance around one plate grid. The separation of repeated grids determines the available fill area and the core area reserved for these two specimens.

| Code | Plate width and height | Plate centers per axis | Plate pitch | Plate-edge span | Clearance to each window edge |
|---|---:|---:|---:|---:|---:|
| 454 | 5 µm | 14 | 12.4 µm | 166.2 µm | 4.4 µm |
| 455 | 10 µm | 9 | 20 µm | 170 µm | 2.5 µm |

Repeat each grid in five columns and four rows. With the first plate center at (260i, 260j) µm for i = 0…4 and j = 0…3, the design window starts 6.9 µm below and left of that center for code 454, and 7.5 µm below and left for code 455. It extends 175 µm in each direction. The outline is a design coordinate. Its meaning is measurable from the plate mask and grid placements without introducing a new physical mask. Total plate counts are 3,920 and 1,620.

At a 175 µm inter-window pitch, Metal3 coverage measured 15.13% and 13.64% on the two standalone macros, below the 30% minimum. At 260 µm pitch the measured values reach 32.24% and 32.33%. The selected pitch leaves 93.8 µm and 90 µm of clear distance between the outer edges of adjacent plate grids. [Density experiment and generator](../layout/mim/README.md)

The routed Kelvin macro outlines for codes 454 and 455 together occupy 2.6553 mm². Keeping the same outer bus margins and reducing the five-by-four placement pitch to 175 µm would give approximately 1.4705 mm². The 1.1847 mm² difference consumes 9.18% of the 12.9020 mm² snapped core. The smaller outline is a geometric estimate for the density-failing arrangement. These numbers cover only the two perimeter macros. [Placed bounds and core dimensions](../layout/mim/power-grid.json)
