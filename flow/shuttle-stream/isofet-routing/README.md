# First isolated-FET routes

The candidate adds Metal1–5 paths between switch bank 25 and the F4 terminals of isolated transistors 405 and 413. The GDS package probe traces both paths and preserves the 428 previously connected signals, including all four contacts on each of twelve metal meanders. The result is 430 of 1,638 regular signals connected on the 45-macro carrier. The other terminals of both isolated transistors still need routes. The full-chip generic metal, via and antenna checks returned zero findings in 76 categories. Global fill and the dedicated top-metal deck are covered by separate updates. [Route geometry and added area](routing.json) · [Saved-mask connectivity](package.json)

The route archive contains the two new paths and the frozen geometry against which they were routed. Use the DEF, GDS and matching LEF directory from the [isolated oscillator carrier](../isolated-ring). The stage verifies the retained routes, DEF to GDS agreement, existing macro masks and all placements.

```sh
export PYTHONPATH="$PWD:$PWD/flow/shuttle-stream"
flow="$PWD/flow/shuttle-stream"
tech="$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt"
python "$flow/fixture_routes.py" apply "$in/isolated.def" "$in/isolated.gds" \
    "$lefs" "$tech" "$flow/isofet-routing/routes.def.gz" \
    "$out/candidate.def" "$out/candidate.gds" "$out/routing.json" --net F4_405 --net F4_413
python "$flow/probe_carrier.py" "$out/candidate.gds" "$out/candidate.def" \
    "$lefs" "$out/package.json" --placement-preview
```
