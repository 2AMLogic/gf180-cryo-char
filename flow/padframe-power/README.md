# Connect the GF180D pad ring to the cryo controller mesh

The five-macro floorplan supplies the controller and the digital pad-control cells. This routing experiment connects that mesh to the eight power and ten ground bond pads on the proposed nine-analog-pad shuttle frame. Each bonded supply pad exposes six inward-facing Metal2 fingers. Each finger receives a 4 µm strap to its nearest core ring and a stack of 2 × 2 via arrays. The foundry shuttle ties DVDD to VDD and DVSS to VSS. The two polarities stay separate.

The wafer.space precheck on the original five-macro die failed on 418 KLayout findings and 12 antenna findings (record `20261130-212834-3474200-five-macro-integration`, issue #93). All 418 are located in `flow/shuttle-stream/findings-93-five-macro-precheck.json` and come from the special-net geometry this directory writes or inherits: the straps stopped at their landing via's centre (V2.3b, 216), the static tie-bank stacks land 0.1344 µm² crosses on Metal2 and Metal3 (M2.3, M3.3, 94 each), and two Metal5-ring landings sit in the one-micron gap of a Metal4 stripe pair (M4.2a, V4.2b). `connect.py` now carries every strap to its via's far pad edge, completes the 94 stacks with a 0.28 µm wire on each of Metal2 and Metal3, slides a 2 × 2 landing clear of the stripes, and lands the 0.28 µm wide `Via3_2CUT_V`/`Via4_2CUT_V` pair where a stripe pair leaves no room (two fingers, so the straps hold 904 cuts). Seven antenna markers trace to `addr[0]` and five to `addr[5]`. The versioned `route.tcl` replaces the global guides for those two signals with `antenna.guide` before detailed routing. Each guide introduces a Metal4 jog near the controller pin, so only a short Metal3 segment can charge the thick gates before Metal4 is formed.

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
| Pad fingers | All 108 straps cover their assigned pad drawing metal and continue to the target ring. The via stacks contain 904 physical cuts. |
| Metal connectivity | All 91,036 probes resolve. The 16 active digital paths, 257 static controls, 608 cell supply tabs and 235 body contacts retain their connections. |
| Detailed routing | OpenROAD reports zero final violations. The digital signal routes use 87,803 µm of wire and 849 vias. |

This candidate places the seven proposed analog-pad substitutions at the reference-template coordinates. The configured frame and official precheck are tracked in #43. Analog switching, routed specimens and final chip signoff remain open on #4. Current-carrying capacity and voltage drop need separate electrical measurements.

The 96 KB baseline review archive contains an independent five-metal connectivity check, its no-strap baseline, a deliberate short between the power rings, and the full reports. Its README describes the complete replay against the static input archive. The shipped script pins that survey's archive instead of re-running it.

## Deck-rule replay (#93)

`check_deck.py` ports the precheck deck's rules behind the #93 findings (gf180mcu_fd_pv `via.rb`,
`metal.rb`: V2-4.1/2a/2b/3b/4a, M2-4.1/2a/3) to the klayout Python module. `replay_deck.sh`
regenerates the static inputs from the pinned archive (byte-identical to the recorded `trial.def`),
runs `connect.py` as it was at `9dc0788` (the last commit that writes the failing geometry) and
this tree's on them, and checks each result. It refuses to run when the two are the same file.
`deck-replay.json` (`deck-replay/2`) records the broker-backed run with the checker at the commit it names:
V2.3b 216 -> 0, M2.3 94 -> 0, M3.3 94 -> 0, M4.2a 2 -> 0, V4.2b 8 -> 0, V2.2b and V3.2b 0 -> 0, and
every other rule 0 -> 0. These counts compare the pre-fix and repaired DEF files. The historical
filled-GDS precheck also recorded 8 V4.2b findings. For M4.2a, the DEF replay reproduces one of
the three edge pairs at each of the two historical sites. The source of the other four edge pairs
remains undetermined. The December 3 fleet precheck passed on GDS `aed69119…`. Issue #240
tracks matching a rebuilt, refilled GDS from the repaired geometry to its precheck by SHA-256
and byte count. [December 3 precheck record](../../layout/precheck/records/20261204-054224-9da807a-five-macro-integration/record.md)
`verification/test_padframe_power.py` (`DeckRulePortTests`) pins the port on small violating and
repaired shapes.
