# Isolated oscillator bank on the full CryoChar carrier

The layout uses the populated 45-macro carrier and its repaired pad-supply landings. All eight oscillators retain their original 21 interface positions. The new `vsub` terminal connects the common-substrate guards to a carrier Metal4 VSS stripe. The local return remains on the selected pair-2 force and sense paths. The receiver uses south `bidir[2]` with a pull-down for current measurements and an externally driven high for frequency readout. [Bank GDS and verification](../../../design/ro-isolation/return-trial/bank)

The assembly script clips the ordinary Metal5 supply stripes and Via4 arrays that cross the new bank. It preserves Metal4, joins the VRO access leads on Metal2 and Metal3, and trims the bank's dummy metal within 2 µm of the carrier wiring. The output includes a 22-port LEF with the revised footprint and obstructions. The generator checks the source DEF against the parent GDS and confines the top-level mask edits to the oscillator socket. [Build digests](assembly.json)

A crop of the saved carrier containing its wiring, wells and taps separates all 1,188 local pickups from all 4,208 common-substrate guard pickups. Removing the isolation wells joins all 5,396. The two selector masters extracted from the same die match their schematics. Each of the eight selected addresses connects F1/S1 to VRO and F2/S2 to the local return through two transmission gates per path. Opening one of the four branches leaves its Kelvin partner connected in all 32 cases. The selector controls in this check are ideal complementary levels. The carrier is a partial route. [Electrical readback](return-paths.json)

The full saved-mask probe traces 428 of 1,638 regular signals end to end through both the complete metal and the independent meander-port view. It checks all 1,287 specimen contacts, 87 selector supply contacts, 184 bus contacts, nine analog buses, 16 MIM contacts, and all 48 independently routed meander ports. South pad 802 has its input receiver and pull-down enabled. The remaining 1,210 signal nets need routing. The full die passes all 24 native antenna categories. Global fill and top-metal cleanup are tracked in [PR 293](https://github.com/2AMLogic/gf180-cryo-char/pull/293) and [PR 292](https://github.com/2AMLogic/gf180-cryo-char/pull/292). [Package readback](package.json)

## Current-mode startup

The nominal ngspice-46 bench uses the full extracted oscillator bank and both physical selector masters. It holds RO_EN and READ low, keeps the eight oscillator outputs unloaded, and applies 0, +1 and −1 µA of test current across the local rails for 6 µs each. The model uses ideal complementary control levels, 1 TΩ sense inputs, 50 fF at each local supply terminal, typical room-temperature transistors and no package parasitics.

When 3.3 V logic and 1.4 V fixture bias ramp up together with the address already selected, bank 30 settles near 1.39995 V. All four bank 62 replicas settle near 0.81505 V at zero test current. The fixture return carries 61.35 µA, supplied almost entirely by the logic rail. This makes a high-side current reading alone insufficient to validate the DUT bias.

With logic up at 0.2 µs, address selection at 1.0–1.05 µs and fixture bias applied at 2.0–2.2 µs, all eight addresses settle near 1.39995 V at zero test current. Both force leads follow the ±1 µA increments within 0.106 nA and both sense inputs track their terminals within 0.152 µV. With fixed fixture force voltages, the actual DUT bias ranges from 1.37167 to 1.42869 V during injection. The observed startup dependence calls for a sequenced fixture and a check of both sense voltages and force currents. These results cover disabled rings in the model. Package accuracy, active-oscillator loading, physical settling and cryogenic operation remain open. [All 18 runs](kelvin-injection.json)

## Packing

The placed footprint union measures 4.000445 mm² in the 2.8868 × 2.7600 mm carrier bounding rectangle. A geometry-only search using MaxRects and CP-SAT placed the same 45 intact, unrotated macros into 1.5918 × 2.58952 mm. The resulting enclosure is 48.27% smaller, has 2.95% open area, and maintains at least 4 µm clearance across all 990 pairs. Refining the positions at this area reduces the sum of the bounding-box half-perimeters of the 1,363 core-only signal nets from 2.380 m in the carrier to 1.873 m. These are geometric estimates. Routing, pad access and full-die verification use the original carrier placement. [Placement CSV](packed-footprints.csv) · [Measurements](packing.json)

The 4 µm clearance also bounds further gains. Growing each footprint by 2 µm on every side produces rectangles with disjoint interiors. Their total area and the widest and tallest macros imply a minimum enclosure of 4.065192 mm² for any fixed-orientation packing. The candidate occupies 4.121998 mm², leaving at most 1.38% further enclosure-area reduction under these constraints. The bound allows any aspect ratio. [Bound calculation](../check_packing.py)

![Carrier placement and compact placement at the same scale](../figures/isolated-ring-packing.png)

## Replay

Begin with the two `candidate` files from the populated carrier power repair, its full LEF directory, and the specimen-bank `contacts.json` used to build it. Use KLayout's Python 0.30.14 binding. Run from the repository root.

```sh
export PYTHONPATH="$PWD:$PWD/flow/shuttle-stream"
flow="$PWD/flow/shuttle-stream"
tech="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
python "$flow/integrate_ring_return.py" "$parent/candidate.def" "$parent/candidate.gds" \
    "$lefs" "$tech" "$contacts" "$out"
mkdir -p "$out/lef"
cp "$lefs"/*.lef "$out/lef/"
cp "$out/dut_ro_bank.lef" "$out/lef/"
python "$flow/probe_carrier.py" "$out/isolated.gds" "$out/isolated.def" \
    "$out/lef" "$out/package.json" --placement-preview
python "$flow/check_ring_return.py" "$out/isolated.gds" "$PDK_ROOT/gf180mcuD"
python "$flow/measure_ring_kelvin.py" "$out/isolated.gds" "$PDK_ROOT/gf180mcuD" \
    --ngspice ngspice --workers 2
python "$flow/check_packing.py" "$out/isolated.gds" \
    "$flow/isolated-ring/packed-footprints.csv"
```

The selector extraction uses KLayout Tools with the GF180 mixed-oxide body extraction fix at `bf6a337c59b674a192977a218853bed5d01715f2`. The complete standalone bank DRC and LVS replay is documented with its GDS.
