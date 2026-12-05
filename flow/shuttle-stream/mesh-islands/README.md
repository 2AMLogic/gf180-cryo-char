# Clipped power-grid fragments

Clipping the Metal5 power grid between neighboring macro keepouts left six islands, each 0.04 × 5 µm. Three DEF entries carry VDD and three carry VSS. The populated-die builder now checks the actual metal before routing bias connections to its remaining grid. The same cleanup can be applied to an existing populated DEF and GDS.

The replay identifies each island independently in the DEF and GDS. It checks the full instance hierarchy for touching Metal5, dummy metal, Via4 or a label. It restores the six shapes and their properties in a copy of the saved result and compares the entire chip to the input. Independent DEF stream-in and mask comparison give zero symmetric-difference area on every carrier routing layer. The full-die native GF180D 11K top-metal deck reports zero findings across its four categories. Before the repair the same deck reported six MT.1 and six MT.4 findings. [File digests and exact coordinates](repair.json) · [DEF versus saved GDS](def-mask-xor-nm2.json)

The independent package trace on the repaired die reproduces every connectivity result from the input. Both metal views trace 428 of 1,638 regular nets, including all 48 meander ports. The trace also checks 1,287 specimen contacts and the package mode receiver. [Saved GDS readback](package.json)

Run from the repository root with the 1 nm GF180D GDS and corresponding DEF. The carrier for this replay comes from the [isolated oscillator integration](../isolated-ring).

```sh
export PYTHONPATH="$PWD:$PWD/flow/shuttle-stream"
python flow/shuttle-stream/mesh_islands.py "$input/isolated.def" "$input/isolated.gds" "$out"
klayout -b -r "$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc" \
    -rd input="$out/candidate.gds" -rd report="$out/top.lyrdb" -rd variant=D \
    -rd run_mode=deep -rd decks=metaltop -rd threads=2
```
