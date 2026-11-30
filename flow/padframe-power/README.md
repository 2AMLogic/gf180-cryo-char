# Connect the GF180D pad ring to the cryo controller mesh

The five-macro floorplan supplies the controller and the digital pad-control cells. This routing experiment connects that mesh to the eight power and ten ground bond pads on the proposed nine-analog-pad shuttle frame. Each bonded supply pad exposes six inward-facing Metal2 fingers. Each finger receives a 4 µm strap to its nearest core ring and a stack of 2 × 2 via arrays. The foundry shuttle ties DVDD to VDD and DVSS to VSS. The two polarities stay separate.

## Rebuild

From the repo root, run the following with uv, Docker and access to the fleet artifact broker. Provide its address in `KLT_ARTIFACT_BROKER`. To use previously downloaded archives, put `cryo-static-pad-routes.tar.zst` and `cryo-pad-power-replay.tar.zst` in the work directory. The script verifies both SHA-256 digests and writes each run into a new subdirectory.

```sh
bash flow/padframe-power/replay.sh /tmp/cryo-pad-power
```

The input archive contains the pinned template GDS, I/O and standard-cell libraries, controller, four MIM layouts and the 257 static pad controls. The replay reconstructs that floorplan, runs OpenROAD and checks each strap directly against its pad metal and landing vias. Its routed DEF, pad mapping and geometry report must match `evidence.json`. A negative control removes one routed strap and requires the checker to identify that finger alone. The corresponding candidate retains all 16 active pad-to-controller paths. [Input floorplan and static-control evidence](https://github.com/2AMLogic/gf180-cryo-char/issues/4#issuecomment-7248771958)

`evidence.json` names the entry point that re-derives each recorded field and runs each negative control. `replay.sh` covers every field except the 91,036-probe metal connectivity survey, and every control except the Metal4 bridge between the power rings. Those two stay in the review supplement. The replay pins that supplement's archive digest, verifies it, unpacks the archive into `review/` in the run directory and requires its records to report the `named_probes` count, two separate supply components and a rail short under the bridge control.

## Physical checks

| Measurement | Result |
| --- | --- |
| Supply contacts | All 18 bond openings reach the correct core mesh. Each polarity reaches both Metal4 and Metal5. |
| Pad fingers | All 108 straps cover their assigned pad drawing metal and continue to the target ring. The via stacks contain 912 physical cuts. |
| Metal connectivity | All 91,036 probes resolve. The 16 active digital paths, 257 static controls, 608 cell supply tabs and 235 body contacts retain their connections. |
| Detailed routing | OpenROAD reports zero final violations. The digital signal routes use 87,804 µm of wire and 845 vias. |

This candidate places the seven proposed analog-pad substitutions at the reference-template coordinates. The configured frame and official precheck are tracked in #43. Analog switching, routed specimens and final chip signoff remain open on #4. Current-carrying capacity and voltage drop need separate electrical measurements.

The 96 KB review archive contains an independent five-metal connectivity check, its no-strap baseline, a deliberate short between the power rings, and the full reports. Its README describes the complete replay against the static input archive. The shipped script pins that survey's archive instead of re-running it.
