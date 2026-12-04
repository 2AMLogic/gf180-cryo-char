# Sixteen controller signals at the package pads

The ten address bits, clock, measurement enable, ready, oscillator enable, frequency output and reset connect the fixture to the digital controller. OpenROAD routed these sixteen signals with the previous 430 carrier signals frozen. The route archive retains the source DEF's exact fixed wire representation, including the oscillator supply conductor that OpenROAD serialized differently. The replay checks the placed masters, transforms and mask geometry against the populated carrier. [Input and output digests](routing.json)

The endpoint check builds a graph from the actual saved top-level copper and the complete controller and participating I/O-cell masks. All sixteen labelled endpoint pairs connect and occupy distinct components. Removing a 20 nm slice of the long Metal3 frequency-output run opens exactly `ro_out`; all other fifteen connections survive. A trial using the older five-macro route archive leaves all sixteen pairs open because the newer controller moves its pins despite keeping its die origin. [All labelled endpoints and deliberate cut](endpoints.json)

Run with the DEF, GDS and LEFs from the [430-signal carrier](../isofet-routing/README.md), using the KLayout Python 0.30.14 binding and the matching GF180D technology.

```bash
export PYTHONPATH="$PWD:$PWD/flow/shuttle-stream"
flow="$PWD/flow/shuttle-stream"
stage="$flow/controller-pad-routing"
opts=()
while IFS= read -r net; do opts+=(--net "$net"); done < "$stage/nets.txt"
python "$flow/fixture_routes.py" apply "$input/candidate.def" "$input/candidate.gds" \
    "$lefs" "$PDK_ROOT/gf180mcuD/libs.tech/klayout/tech/gf180mcu.lyt" "$stage/routes.def.gz" \
    "$out/candidate.def" "$out/candidate.gds" "$out/routing.json" "${opts[@]}"
python "$flow/check_controller_pads.py" "$out/candidate.gds" "$out/candidate.def" "$lefs"
python "$flow/probe_carrier.py" "$out/candidate.gds" "$out/candidate.def" "$lefs" "$out/package.json" --placement-preview
```
