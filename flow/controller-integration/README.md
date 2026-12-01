# Controller power in the cryo die floorplan

The routed controller occupies 244.42 × 244.42 µm at (1600, 1900) µm on the 3932 × 5122 µm die. The four Kelvin MIM macros occupy the positions used by the [MIM floorplan](https://github.com/2AMLogic/gf180-cryo-char/blob/1275dfcb3f0a96c07dca6ea689ccc814293e0424/layout/mim/README.md). OpenROAD links every controller terminal to its named integration net. The [controller abstract](../readout/cryo_char_ctrl.lef) exposes 112 Metal2 signals and four Metal5 rectangles on its two supplies. Every pin rectangle matches the actual routed pin mask. Its label lies on the corresponding named port, and drawing metal covers the rectangle.

The upper grid uses a 25 µm ring and 5 µm Metal4 and Metal5 stripes on 75 µm pitch. A macro-specific grid connects the Metal5 supply access to the parent Metal4 stripes. OpenROAD checks both supplies. A separate KLayout extraction joins the generated Metal4, Via4 and Metal5 shapes to those masks in the controller GDS and probes both Metal5 rectangles of each supply against the die rails. Both VDD pins reach the VDD rail and both VSS pins reach the separate VSS rail. The parent supply metal and cuts clear all four MIM outlines.

Omitting the macro-specific grid disconnects both controller supplies. Both OpenROAD checks detect it, and physical extraction finds that neither pair of macro stripes reaches either parent rail. The remaining chip signal routes, pad bindings and functional measurements still require integration. [Recorded inputs and physical results](evidence.json)

## Replay

Provide the two GF180D PDK directories used for the original route and the shuttle. The nominal seven-track technology and standard-cell LEFs from both revisions reproduce the same controller abstract byte for byte with the pinned OpenROAD Docker image. The run compares the result with the committed LEF and uses the shuttle revision to build and check both five-macro floorplans.

```bash
work=$(mktemp -d)
git show 1275dfcb3f0a96c07dca6ea689ccc814293e0424:layout/mim/mim_kelvin.lef > "$work/mim.lef"
uv run --script flow/controller-integration/verify.py \
  --route-pdk "$ROUTE_PDK" --shuttle-pdk "$SHUTTLE_PDK" \
  --mim-lef "$work/mim.lef" --output "$work/evidence.json"
cmp "$work/evidence.json" flow/controller-integration/evidence.json
```

The MIM revision is available from PR #29. `ROUTE_PDK` uses open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`. `SHUTTLE_PDK` uses `792ef67037d74c8c51811eab3ce23cf793491296`.

The [padframe power replay](../padframe-power/README.md) extends this mesh to the 18 shuttle power and ground bond openings.
