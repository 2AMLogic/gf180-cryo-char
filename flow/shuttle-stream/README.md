# Cryo controller and four MIM specimens in the configured shuttle frame

This integration replaces the diagnostic core and its two SRAMs with the routed cryo controller, four GF180D MIM specimens (addresses 452–455), 257 pad-control tie cells and 47 well taps. It uses the nine-analog-pad frame from PR #43 and the pad-to-core power routes from PR #48 with the #93 padframe and antenna repairs. It preserves the 1,140 I/O and filler placements, seal, five identification marks and all 74 package terminals in the 3,932 × 5,122 µm outline.

## Rebuild and inspect the unfilled GDS

Run `flow/padframe-power/replay.sh /path/to/power`. Supply the printed `run.*` directory to the stream builder. The optional third argument is a local copy of the configured frame GDS. Without it, the builder fetches the pinned frame from the KLT artifact broker.

```sh
flow/shuttle-stream/replay.sh /path/to/power/run.XXXXXXXX /path/to/output
```

The builder checks the source digests, places the GDS masters, and maps the routed DEF to physical metal and cut layers. A round-trip polygon comparison rejects geometry that changes on the 1 nm stream grid. A GDS master is placed only when its outline spans exactly the LEF `SIZE` the router reserved for its DEF master, so the `mim_45N_kelvin` to `mim_45N` substitution cannot hide a resized macro, and any carrier instance that is an array or carries magnification is rejected. A fresh read of the saved file compares the 25 complete master hierarchies, including geometry and instance properties, to the respective source GDS files. It also rejects a carrier top cell that draws on anything but the copied `0/0` and `81/10` and the routing layers the DEF replaces: the configured frame's top cell carries the replaced core's rails, straps and 74 terminal pin boxes on `34/0`, `36/0`, `42/0`, `46/0` and `81/0`, which the stream drops because the routed DEF supplies that metal instead. The replay checks the final stream SHA-256 and the per-layer route measurements against `reference.json`.

The baseline evidence archive contains the original unfilled GDS, both net-probe reports, the probe script and instructions for repeating the rail-bridge fault. Its baseline positive run resolved 91,036 named probes, all 16 digital connections and all 18 supply bonds. A 0.6 µm-wide Metal4 bridge joined the two supply components and the same verifier rejected that stream.

The four MIM cells are placed. Switched Kelvin wiring, the remaining characterization structures and oscillators, pad/ESD qualification, full-die LVS and official shuttle acceptance remain open under issue #4. The stream serves as an integration candidate for those checks.

Fetch the review archive with the project KLT pin and verify its digest on retrieval.

```sh
uvx --from klayout-tools==0.9.2 klt artifact get \
    flow/shuttle-stream/evidence.artifacts.json --repo 2AMLogic/gf180-cryo-char -o five-macro-stream.tar.gz
```

The archived `probe.sh` accepts the same power-run directory, a physical GDS and the output JSON path. The archive README gives both positive and fault-control commands.

## Repaired five-macro candidate

The original filled stream, SHA-256 `cf71b5a8…`, failed the official precheck with 418 DRC and 12 antenna markers. Replaying the GF180D antenna deck on those bytes identified seven markers on `addr[0]` and five on `addr[5]`. The deck reports polygons on Metal3 and Poly2. One polygon spans both layers. The locations in `findings-93-five-macro-precheck.json` are bounding boxes in chip-top nanometres. The original marker outlines and electrical ratios are in the regenerated `baseline-93-antenna.lyrdb`.

To reproduce the attribution, fetch and unpack the original `filled.artifacts.json` archive. Use the `run.*` directory from the power replay for the technology, LEFs and the baseline routed DEF in its review supplement. `map_antenna.py` checks both input digests, probes named DEF wires in the GDS and requires every marker polygon to be covered by exactly one traced net.

```sh
cp "$power/review/records/routed.def" "$power/static/baseline.def"
uv run --no-project --with klayout==0.30.14 python flow/shuttle-stream/map_antenna.py \
  "$baseline/filled/chip_top.gds" "$power/static/baseline.def" \
  "$power/reference/inputs/technology/gf180mcu.lyt" flow/shuttle-stream/baseline-93-antenna.lyrdb
```

The router places a Metal4 jog near the controller on each of the two affected routes. The unfilled stream readback matches all 1,449 DEF placements and the 25 source hierarchies. The original 1,140 I/O placements, 257 ties, 47 taps and five macros account for every component.

The fill used KLayout 0.30.12, open_pdks `792ef67037d74c8c51811eab3ce23cf793491296` and the baseline archive's `invoke-fill.rb` with eight threads and `Metal2_ignore_active=true`. To repeat the fill, set `pdk` to that release's `gf180mcuD` directory and `unfilled` to the rebuilt stream. To check the exact saved candidate, retrieve the GDS and DEF from `repaired.artifacts.json`.

```sh
klayout -b -r "$baseline/invoke-fill.rb" -rd deck="$pdk/libs.tech/klayout/tech/scripts/fill_all.rb" \
  -rd input="$unfilled" -rd output="$PWD/refilled.gds"

klt artifact get flow/shuttle-stream/repaired.artifacts.json#five-macro-repaired.gds -o repaired.gds
klt artifact get flow/shuttle-stream/repaired.artifacts.json#five-macro-repaired.def -o repaired.def
uv run --no-project --with klayout==0.30.14 python flow/shuttle-stream/check_fill.py \
  "$unfilled" repaired.gds readback.json --reference flow/shuttle-stream/fill-reference.json
klayout -b -r "$pdk/libs.tech/klayout/tech/drc/gf180mcu.drc" -rd input=repaired.gds \
  -rd report=antenna.klayout.lyrdb -rd topcell=chip_top -rd variant=gf180mcuD \
  -rd decks=antenna -rd workers=2 -rd threads=1
```

The filled candidate is 169,841,162 bytes, SHA-256 `b7d9956a6028427a4d05a774179bfd4df812e250bf9fabf51ecbcfc21eeae125`. Its seven dummy layers passed the fill readback and its standalone pinned antenna deck reported zero violations. The selected metal and via checks also returned zero markers across 18 rules, including all five that failed in the original record. All 91,036 named connectivity probes resolved on the filled GDS. The artifact `five-macro-repaired-reports.tar.gz` contains the input identities, both antenna reports, the selected DRC report, OpenROAD log, placement and fill readbacks, and connectivity results.

Promotion requires the official wafer.space precheck and the #91 die-level DRC/LVS record for these bytes.
