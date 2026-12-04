# GF180D MIM characterization specimens

The two area specimens and two perimeter specimens implement selection codes 452–455 from the [characterization map](../../spec/structure-map.md). Each uses the GF180D option-B 2 fF/µm² M4/M5 stack. Code 453 (AreaMIMC2) is an independently selectable placement replicate of 452 on the same stack. The `same_stack_replicate_of` column in the AC table identifies 452 as its reference. Their identical geometries support a repeatability measurement. The two NIST source specimens use different stacks.

| Code | NIST structure | Unit count × square side | Plate area (µm²) | Plate perimeter (µm) | Macro width × height (µm) | Simulated min / typical / max (pF) |
|---|---|---:|---:|---:|---:|---:|
| 452 | AreaMIMC1 | 5 × 40 µm | 8,000 | 800 | 286.8 × 130 | 14.482 / 16.111 / 17.738 |
| 453 | AreaMIMC2 | 5 × 40 µm | 8,000 | 800 | 286.8 × 130 | 14.482 / 16.111 / 17.738 |
| 454 | PeriMIMC1 | 3,920 × 5 µm | 98,000 | 78,400 | 937.0 × 781.2 | 192.105 / 213.703 / 235.286 |
| 455 | PeriMIMC2 | 1,620 × 10 µm | 162,000 | 64,800 | 940.8 × 785.0 | 303.680 / 337.822 / 371.940 |

The [placement decision](../../spec/mim-perimeter-placement.md) gives both plate dimensions and repetition counts, the 175 µm window origin and pitch, the fivefold `P/A` sensitivity trade, the die-level density derivation and budget, and its core-area effect. Verify the plate masks with `uv run --script layout/mim/check_windows.py 454 layout/mim/mim_454.gds` and repeat for code 455.

Each perimeter specimen places twenty 14 × 14 (166.2 × 166.2 µm) or 9 × 9 (170.0 × 170.0 µm) plate arrays—the spec's 175 µm windows with 4.4 µm or 2.5 µm edge clearance—on a 175 µm pitch, so neighbouring windows abut. The deck's density rules (`DCF.1b` ≥ 25% COMP, `PL.8` ≥ 14% Poly2, `M1.4`–`M5.4` and `MT.3` ≥ 30% metal) are one ratio over the extent of the checked layout, so the die-level bound and M2.4 budget in [die-density.json](die-density.json) (`die_density.py`, tested by `verification/test_mim_density.py`) estimate placement margin. The populated-die precheck gates all eight rules. `DM.8` requires 6 µm from dummy metal to `FuseTop` (`75/0`, the option-B top plate) and the pinned `fill_partitions.py` conservatively applies that same 6 µm halo to FEOL fill (`DM.8` itself does not govern `COMP` or `Poly2` dummy). Adjacent `FuseTop` plates inside each window sit 7.4 µm (code 454) and 10.0 µm (code 455) apart (< 12 µm), and the inter-window gaps are 8.8 µm and 5.0 µm, so none of the pinned generator's axis-aligned 2.0 µm dummy-metal tiles fit inside the plate arrays (a 45° rotation clears `DM.8` at 455's 10 µm four-plate junctions) and the pinned generator refuses to write these two streams (also leaving the outer `DM.8`-legal annulus unfilled). `build.py` therefore delivers codes 454 and 455 unfilled (and restricts that fallback strictly to codes 454/455, failing the build on fill exit 5 for area codes 452/453): direct GDS measurement (`verification/test_mim_windows.py`) shows `0.00%` coverage on `COMP`, `Poly2`, `Metal1`, and `Metal2` (zero datatype-4 fill shapes), `5.61%` (454) / `3.62%` (455) on `Metal3`, `20.89%` / `27.64%` on `Metal4`, and `14.25%` / `21.50%` on `Metal5`/`MetalTop` (contrast locally filled 452/453 at `50.24%`–`81.57%` across all layers). Under the explicit carve-out in `spec/structure-map.md`, native DRC on 454 and 455 reports exactly the eight die-level density rules and nothing else (771 declared categories, exit 3); `verify.py` restricts that exception to codes 454 and 455 (rejecting any unfilled 452/453 stream), requires that exact set and records `"drc_violations": 0` for non-density rules alongside `"die_level_density_reported"` enumerating all eight. For silicon measurements, record the metal and COMP fill and any NDMY exclusion at each placement in the final fabrication stream. Use the 2:1 `P/A` contrast of 454/455 to report an effective slope for these two arrays. Propagate the per-path open and loaded series-correction uncertainties, including their covariance. An intrinsic perimeter coefficient also requires independent bounds on differences in area capacitance density, coupling between populated electrodes and square-corner fringing. Anchoring each grid at `(175 · ix, 175 · iy)` without an unmarked 175 µm frame is a uniform 4.4 / 2.5 µm translation absorbed by the outer bus margins, leaving every inter-plate and inter-window spacing unchanged. One Metal5 bus contacts the top plates. Each Metal4 bottom plate has its own Via3 contact to a common Metal3 bus. The gLayout unit omits its optional Metal5 bottom-plate extension because the bottom terminal already has a separate route. Each specimen has two electrically distinct terminals, top and bot. The four bounding boxes sum to 1.55 mm² before pad, mux and die routing. The tile floorplan must accommodate these macros and independently route their four readout leads.

[Verification results](verification.json) identify each delivered stream by SHA-256. The pinned native GF180D run covers 763 declared categories for filled 452/453 (0 violations) and 771 for unfilled 454/455 (0 non-density violations plus exactly the 8 die-level density rules in `die_level_density_reported`), and the curated run covers 25 (0 violations on all four). The per-stream records retain the named checks, deck scope, skipped and inapplicable rules, and drawn layers without rules. Native coverage comes from matching the declared category inventory for this deck and its switches. The curated result covers the applicable subset of its rules. Dimensional LVS anchors both terminals by name and compares each capacitor's plate area and perimeter individually. The negative control cuts the first Metal3 row outside the individual plate contacts. This produces a third extracted net and an LVS mismatch in every specimen.

The [108 AC results](measurements.csv), recorded in an append-only [`klt sim` batch envelope](records/20261201-210847-9a732e2-ac/sim.envelope.json) and [NIST-ID manifest](records/20261201-210847-9a732e2-ac/manifest.json), verify each stream's SHA-256 against `verification.json`, run a fresh GF180D device extraction for each stream, and submit one 27-corner × 4-specimen `klt sim` request (`--wait-for-capacity 600`) across three MIM model corners, −40/25/125 °C, and 0/1.65/3.3 V DC bias (`measure.py` invokes `klt sim` directly rather than `sim/harness/runner.py`'s local `ngspice -b` pool). In the pinned `sm141064_mim.spice` (`cap_mim_2f0_m4m5_noshield`), the voltage-dependent capacitor instance is commented out upstream (`c_vcr1`/`c_vcr2` are defined but inactive), so all 36 `(code, corner, T)` cells are bit-identical across 0, 1.65 and 3.3 V: the 108-row table carries 9 independent `(corner, T)` cells per specimen, and the three DC-bias points exercise harness plumbing rather than simulating a C–V slope (which awaits silicon measurement). Code 454's `5.000 µm` square plate also sits on the `<= 5 µm` branch discontinuity of `c_vcr1` (`−81 ppm/V` vs. `+8.742 ppm/V` for `> 5 µm`, selected by code 455), latent while the voltage term is commented out; keeping plates square avoids that expression's `||` branch bug. Codes 452 and 453 return bit-identical deterministic values (no Monte Carlo matching sweep is claimed here). The earlier record `20261127-043435-f6bf3eb-ac` is kept; it covers the 260 µm streams. The later record (`20261201-210847-9a732e2-ac`, tagged to the commit carrying the 175 µm streams) supersedes it because the 454 and 455 stream digests changed with the window pitch. Both pitches have the same plate areas and perimeters, so the extracted device model gives the same capacitance at every corresponding operating point. The extracted-SPICE SHA-256 prefixes changed from `737b2732` to `41d2fa4d` for 454 and from `50adeadd` to `1e6e1d31` for 455. This comparison covers the device-model response at the recorded operating points. Parasitic coupling across unequal window gaps remains unquantified. Measurements are keyed by NIST structure ID (`AreaMIMC1`, `AreaMIMC2`, `PeriMIMC1`, `PeriMIMC2`). The stimulus is 10 mV at 10 kHz. The typical column uses the typical capacitor model at 25 °C and 1.65 V. The reported capacitance comes from the imaginary part of the AC source current. The min/typ/max envelope is a **−40 / 25 / 125 °C** model envelope only and does not extrapolate to cryogenic temperatures (with `c_tc1 = 1.46×10⁻⁵` and `c_tc2 = −5.55×10⁻⁸`, `dC/dT = 0` sits on the hot side at `T ≈ 156.5 °C`, while the curve falls monotonically below `25 °C` with no fitted cryogenic support). Wire RC, pad and instrument loading, guard switches, and cryogenic behavior remain outside this calculation. Measurements on the assembled tile require those contributions to be characterized separately.

For new batch records, `measure.py` verifies both entry files (`design.ngspice` and `sm141064.ngspice`) and both included files (`sm141064.spice` and `sm141064_mim.spice`). The manifest’s `models_sha256` maps each staged filename to its verified source digest before KLT rewrites include paths.

The archived batch envelope uses earlier limits. Applying the current bench's ±11% band around `c_cox·A + c_capsw·P` to its 108 saved capacitances gives the following minimum distance to either bound across the 27 corners per code. These distances quantify slack in the model regression band. The pinned corner values vary by about ±10.1% over the modeled temperatures. Silicon precision requires a calibrated measurement. A fresh batch envelope recording these limits is pending. Run `uv run --script layout/mim/measure.py --pdk "$PDK_ROOT/gf180mcuD" --backend batch --record` on the configured fleet client to append it.

| Code | Current limits (pF) | Minimum distance to a bench limit (pF) |
|---|---:|---:|
| 452, 453 | 14.338470–17.882810 | 0.143946 |
| 454 | 190.195421–237.210019 | 1.909404 |
| 455 | 300.661438–374.982242 | 3.018391 |

To replay the fill-aware Metal2 comparison with KLayout 0.30.14, export the archived streams and check them against both AC manifests and the committed density record.

```sh
archive=$(mktemp -d)
git archive 12a75c79e0d542a823ad57d435c3defa6b7ac224 layout/mim | tar -x -C "$archive"
python3 layout/mim/die_density.py --archive-260 "$archive/layout/mim"
```

## Four-wire access

For codes 452–455, the GF180 port assigns terminal 1 (`C1`, F1/S1) to the physical top plate and terminal 2 (`A1`, F2/S2) to the Metal4 bottom plate. The [source workbook mapping](../../spec/structure-map.md) and NIST module-description slides 15–18 identify C1/A1 but give no MIM plate cross-section tying those names to a metal level. This is the GF180 port's convention. The [AC bench](measure.py) applies its recorded bias as V(top) − V(bottom). The NIST MDM files name their swept voltage `vbc` across instrument terminals B and C. A signed cross-process C–V comparison requires a source-backed mapping of those terminals to physical electrodes.

The routing abstract places F1 and S1 on the Metal5 top-plate spine at the east edge and F2 and S2 on the Metal3 bottom-plate spine at the west edge. Force approaches at the south end of each spine and sense at the north. Each horizontal approach has a 0.8 × 4 µm landing. Bank 28 currently shares a conductor between force and sense on each electrode. At integration, route four independently switched leads to the macro and verify that opening each sense lead at its landing disconnects the bank-side sense terminal while preserving force continuity to the bus. The Kelvin voltage is the difference between the two north bus taps. The spines and row wires carry current between those taps and the individual electrodes. A plate-voltage claim requires a bound on their distributed RC error at 10 kHz and calibration of the routed pad and fixture. [Integration and measurement procedure](../../spec/mim-perimeter-placement.md#core-area-and-selection-routing-status) · [OpenROAD LEF](mim_kelvin.lef)

Use the generated `mim_<code>_kelvin.gds` top with this LEF. Its lower-left outline is at (0, 0). A single translated instance preserves the source capacitor and fill geometry and the two original electrode labels. Metal1 through Metal5 and all intervening via layers are obstructed outside the specified metal access corridors. Each exported top passed the GF180D native and curated DRC runs (763 and 25 categories; 771 native for the unfilled 454 and 455, which also report the eight die-level density rules). [Wrapped-stream DRC](kelvin-drc.json)

OpenROAD reads the checked-in LEF using the GF180D technology file. The probe connects four separate traces to the parsed pin rectangles. KLayout checks the opposite ends of those traces against both electrodes of every physical capacitor. Cutting each of the 16 spines individually isolates its external trace. A separate inserted via-stack bridge shorts the two plates in each specimen. [Physical probe results](kelvin-access.json)

## Placement on the prechecked template

The template’s 114 rectangular Metal5 conductors span the full width of the snapped core. The largest clear vertical interval, including the two core edges, is 64 µm. OpenROAD reads a Metal5 routing obstruction at every horizontal slice of all four proposed macros. The same holds after a quarter turn. A complete macro therefore conflicts with the existing grid everywhere inside the core. The counts below use the full-width Metal5 conductors alone. Metal4, local supply rails, vias, standard cells and pads would impose further constraints. [Template build record](https://github.com/2AMLogic/gf180-cryo-char/blob/aca3e92a65428a1fe2f7a3189ee50a0271a6b9bc/layout/build/records/20261126-130323-f191663-template/record.json) · [Exact intervals and lower bounds](template-grid.json)

| Select code | Minimum Metal5 bands crossing the LEF obstruction | After a quarter turn |
|---|---:|---:|
| 452, 453 | 2 each | 6 each |
| 454 | 20 | 24 |
| 455 | 20 | 24 |

For the December 9 freeze, place the macros before generating the power grid. Route the supply grid outside their obstructions, then check supply continuity and current capacity, four-wire signal routing, and the populated die’s full precheck. The existing template’s passing precheck covers its recorded GDS.

Replay against the GDS and matching record from the [template checkout](https://github.com/2AMLogic/gf180-cryo-char/tree/aca3e92a65428a1fe2f7a3189ee50a0271a6b9bc). Set `template` to that checkout and use the same OpenROAD and PDK as the Kelvin check below.

```sh
record=20261126-130323-f191663-template
klt artifact get "$template/layout/artifacts.json#build/$record/chip_top.gds" -o /tmp/cryo-template.gds
uv run --script layout/mim/template_grid.py --die /tmp/cryo-template.gds \
    --build-record "$template/layout/build/records/$record/record.json" \
    --pdk "$PDK_ROOT/gf180mcuD" > /tmp/cryo-template-grid.json
cmp layout/mim/template-grid.json /tmp/cryo-template-grid.json
```

## Power grid with all four specimens placed

A candidate floorplan keeps the template’s 3,932 × 5,122 µm die and snapped core. It places all four LEF macros before OpenROAD generates the Metal4/Metal5 ring and stripes. The 5 µm stripes use a 75 µm pitch. The 25 µm ring leaves a continuous route around the perimeter. The positions below are the lower-left coordinates, in µm, with orientation R0.

| Code | X | Y |
|---|---:|---:|
| 452 | 860 | 4,310 |
| 453 | 2,475 | 4,300 |
| 454 | 625 | 3,100 |
| 455 | 2,090 | 3,100 |

OpenROAD reports connected VDD and VSS meshes. KLayout independently reads the generated wire, via-cut and enclosure rectangles and extracts two isolated nets. All supply geometry clears the full outlines of all four macros. A deliberate via between unlike rails joins them into one extracted net. Removing all VSS vias increases the count to 159. [Mesh extraction and source digests](power-grid.json)

The model contains the four specimens and the two upper supplies. Freeze integration still needs pad connections, lower-layer cell rails, the 16 Kelvin leads and their switches, current and voltage-drop analysis, and precheck on a populated die. Note that `layout/selection/mim-abstract.json` and `layout/selection/routing.json` on `main` still carry the superseded 260 µm outlines (`1277.0 × 1036.2` and `1280.8 × 1040.0 µm`, placing east-side `F1` and `S1` 340.0 µm east and both north-side sense pins `S1` and `S2` 255.0 µm north on both specimens — `1030.2–1034.2` vs. `775.2–779.2 µm` on 454 and `1034.0–1038.0` vs. `779.0–783.0 µm` on 455 — while south-side `F1` and `F2` stay at `y = 2.0–6.0 µm` and `F2` is unchanged; integration must check `F1` in x, `S1` in x and y, and `S2` in y against `layout/mim/mim_kelvin.lef`) and must be regenerated from `layout/mim/mim_kelvin.lef` after updating the expected MIM sizes in `layout/selection/route.py`, as part of the #90/#91 die-routing integration pass. To replay with the pinned OpenROAD and GF180D, run the following commands.

```sh
uv run --script layout/mim/power_grid.py --pdk "$PDK_ROOT/gf180mcuD" > /tmp/cryo-mesh.json
cmp layout/mim/power-grid.json /tmp/cryo-mesh.json
```

## Replay

Install the GF180D open_pdks revision and put native KLayout 0.30.14 and OpenROAD on PATH (`measure.py` submits its AC corner matrix to the `klt sim` batch fleet with `--wait-for-capacity 600`; pass `--backend local` with ngspice 47 only on an offline dedicated host). The routing abstract was checked with OpenROAD 26Q3-1510-g6cb3f2b704. Set PDK_ROOT to the directory containing gf180mcuD. The scripts pin the Python KLayout package, KLT and gLayout versions. The density fill generator is pinned by both commit and SHA-256. An offline copy can be supplied with the --fill-script option. For 452 and 453, the writer restores the published order of the generated COMP and Poly2 dummy boxes so the rebuilt streams can be checked against the original measurement hashes.

```sh
uv run --script layout/mim/build.py --output /tmp/cryo-mim-rebuild
for code in 452 453 454 455; do
    cmp "layout/mim/mim_$code.gds" "/tmp/cryo-mim-rebuild/mim_$code.gds" || exit 1
done
uv run --script layout/mim/verify.py --pdk "$PDK_ROOT/gf180mcuD"
uv run --script layout/mim/measure.py --pdk "$PDK_ROOT/gf180mcuD"
uv run --script layout/mim/kelvin.py --output /tmp/cryo-mim-kelvin
uv run --script layout/mim/verify_kelvin.py --pdk "$PDK_ROOT/gf180mcuD"
```

To repeat the wrapped-stream DRC, use the generated streams above and the exact native category inventory. Filled codes 452 and 453 must exit 0 with zero violations across all 763 native categories. Under the `spec/structure-map.md` die-level density carve-out, unfilled codes 454 and 455 exit 3 across 771 native categories reporting only the eight die-level density rules (`DCF.1b`, `PL.8`, `M1.4`–`M5.4`, `MT.3`) and zero other native violations. All four streams must exit 0 with zero curated violations.

```bash
cd /tmp/cryo-mim-kelvin
klt=(uv run --no-project --with klayout-tools==0.9.2 --with klayout==0.30.14 klt)
native=(--engine klayout --pdk gf180mcuD --pdk-root "$PDK_ROOT" --deck-var variant=D --deck-var decks=all --deck-var threads=1)
"${klt[@]}" drc "${native[@]}" --list-rule-categories > rules.txt
{ cat rules.txt; printf '%s\n' DCF.1b M1.4 M2.4 M3.4 M4.4 M5.4 MT.3 PL.8; } | sort -u > rules-unfilled.txt
for code in 452 453; do
    top="mim_${code}_kelvin"
    "${klt[@]}" drc "$top.gds" --top "$top" "${native[@]}" --expect-rule-categories-file rules.txt --format json > "$code.native.json" || exit 1
    "${klt[@]}" drc "$top.gds" --top "$top" --deck gf180mcu --format json > "$code.curated.json" || exit 1
done
for code in 454 455; do
    top="mim_${code}_kelvin"
    rc=0
    "${klt[@]}" drc "$top.gds" --top "$top" "${native[@]}" --expect-rule-categories-file rules-unfilled.txt --format json > "$code.native.json" || rc=$?
    [ "$rc" -eq 3 ] || exit 1
    jq -e '(.rule_counts | keys | sort) == ["DCF.1b","M1.4","M2.4","M3.4","M4.4","M5.4","MT.3","PL.8"]' "$code.native.json" >/dev/null || exit 1
    "${klt[@]}" drc "$top.gds" --top "$top" --deck gf180mcu --format json > "$code.curated.json" || exit 1
done
```
