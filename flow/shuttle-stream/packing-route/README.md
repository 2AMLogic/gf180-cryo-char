# Global routing of the placed CryoChar core

This comparison uses the same 45 fixed-orientation macros, 1,363 core-only regular nets, 3,472 connected pin occurrences, macro obstructions and GF180D routing tracks in each case. The test removes the 275 regular nets with perimeter or other external terminals, previously installed wires, carrier power grid and seal ring. Each global router gets the rectangle enclosing its placement, five signal layers, one thread and ten congestion iterations. The test measures competition for tracks within each enclosure. Full-carrier routing uses the original placement.

The carrier case preserves the original relative coordinates. The packed case uses the measured 4 µm clearance floorplan. The spread case scales the packed macro centers by 1.07 along each axis and snaps their lower-left corners to the 5 nm mask grid. All macro dimensions stay fixed. [Original and compact floorplans](../isolated-ring/README.md)

KLayout Tools' standalone verifier independently accepts the compact layout at 2.9488848% open area. The case manifest uses the dimensions read from the populated chip GDS. The enclosing box has 4.121998 mm² of area, of which 0.121553 mm² is open. [45-macro case](gf180-45-case.json) · [Verifier result](verifier.json) · [Upstream verifier](https://github.com/2AMLogic/klayout-tools/blob/41a50b91c9645d13f1139ea373bbf6c3588453c3/scripts/verify_macro_packing.py)

Run from the repository root using the full carrier DEF and its matching LEF directory, including the 22-pin oscillator abstract.

```sh
export PYTHONPATH="$PWD:$PWD/flow/shuttle-stream"
flow="$PWD/flow/shuttle-stream"
benchmark="$flow/packing-route"
python "$benchmark/prepare.py" "$input/isolated.def" "$flow/isolated-ring/packed-footprints.csv" "$out"
export CARRIER_LEFS="$input/lef"
for case in carrier packed spread; do
    export CARRIER_OUTPUT="$out/$case"
    openroad -no_init -exit "$benchmark/global.tcl" > "$CARRIER_OUTPUT/global.log" || exit 1
    python "$benchmark/measure.py" "$CARRIER_OUTPUT" > "$CARRIER_OUTPUT/measurements.json" || exit 1
done
```

A guide assigns a corridor to a signal. Multiple guides can claim the same track, so guide coverage alone cannot establish routability. The report reader checks every guide name against the source DEF. Congestion counts describe the entries that OpenROAD emitted. Wire length is the sum of its per-layer global estimates.
