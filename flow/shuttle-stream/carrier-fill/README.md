# Whole-die fill on the populated CryoChar carrier

The [45-macro oscillator carrier](../isolated-ring) has 1,185 native GF180D dummy-metal spacing findings. The trim measures the actual Metal1–5 conductors at every placement and reserves 2 µm of clearance in the relevant macro fill masters. Across 25 edited masters, every dummy polygon retained by the trim is a subset of the original. The saved layouts have 1,495 cells, 25,237 instance records and 1,469,716 protected shape records in common. The 15 native dummy-metal checks pass after the trim. The 76 generic metal, via and antenna checks also pass. [Per-cell removal and digests](trim.json) · [Native measurements](measurements.json)

The global fill uses the GF180 deck with the wafer.space template's Metal2 option. It protects the outer 400 µm pad frame and the bounds of every placed instance except the enclosing seal ring, plus a 4 µm margin. The protected region covers 53.49% of the die. The saved output introduces only COMP, poly2 and Metal1–5 dummy fill. The generator checks its geometry against the protected region, compares the rest of the die hierarchically, and writes the fill arrays in deterministic order. [Fill masks, deck digests and polygon counts](fill.json)

| Whole-die density | Before trim | After global fill |
| --- | ---: | ---: |
| COMP | 22.66% | 42.10% |
| Poly2 | 16.39% | 37.88% |
| Metal1 | 26.21% | 44.47% |
| Metal2 | 24.53% | 42.94% |
| Metal3 | 30.50% | 43.86% |
| Metal4 | 42.86% | 53.05% |
| Metal5 | 40.96% | 47.53% |

The native deck measured those ratios on the full shuttle outline. All seven meet their thresholds. The post-fill dummy COMP, poly2 and Metal1–5 checks returned zero markers across 39 reported categories. The 45-macro carrier is still a partial route. Further routing requires a fresh trim, fill and die-level verification. The six narrow drawn Metal5 mesh fragments have a separate repair in [PR 292](https://github.com/2AMLogic/gf180-cryo-char/pull/292).

Run from the repository root using the KLayout Python 0.30.14 binding and KLayout CLI 0.30.12. Use the seven-mask GF180 fill script identified in the fill record.

```sh
export PYTHONPATH="$PWD:$PWD/flow/shuttle-stream"
flow="$PWD/flow/shuttle-stream"
tech="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech"
python "$flow/trim_carrier_dummy.py" "$input/isolated.gds" "$out/trimmed.gds" > "$out/trim.json"
python "$flow/fill_populated_carrier.py" "$out/trimmed.gds" "$out/filled.gds" \
    "$tech/scripts/fill_all.rb" --report "$out/fill.json"
klayout -b -r "$tech/drc/gf180mcu.drc" -rd input="$out/filled.gds" \
    -rd report="$out/fill.lyrdb" -rd variant=D -rd threads=2 -rd run_mode=deep \
    -rd decks=density,dummy_comp,dummy_poly2,dummy_metal1,dummy_metal2,dummy_metal3,dummy_metal4,dummy_metal5
```
