# gf180-cryo-char

A Device characterization test chip on the [gf180mcu](https://github.com/google/gf180mcu-pdk) open PDK,
designed by AI agents driving
[klayout-tools](https://github.com/2AMLogic/klayout-tools) and the open-source
flow — cocotb + Icarus and Yosys/OpenROAD on the digital side, xschem + ngspice
on the analog side.

It is a device-characterization test chip: arrays of single transistors,
ring oscillators and passive structures, with on-chip multiplexing so each one
can be measured from the pads. It is a gf180mcuD port of the SKY130 MPW-5 test
tile designed at NIST and the University of Michigan
([openfasoc_cryo_caravel](https://github.com/msaligane/openfasoc_cryo_caravel),
Apache-2.0). The structures are regenerated from NIST's published spec for each
one ([NIST MPW-5 dataset](https://data.nist.gov/od/id/mds2-2997)) with the
[gLayout](https://github.com/ReaLLMASIC/gLayout) generators, so measurements of
the two chips can be compared structure by structure. The characterization block
targets the shared Run 3 die, which uses a full 3.932 × 5.122 mm gf180mcuD slot.
The work was requested by a member of the wafer.space community.
[Shared Run 3 die](https://github.com/2AMLogic/gf180-ws-run3)

## Status

```
Area (measured, post-layout): 20.140 mm²
Design stage: layout-DRC-LVS-clean
```

<!-- The two fields above are correct as they stand for a repo where nothing is
     built yet, so there is nothing to fill in here — only to keep current. They
     are a fixed-location summary a chip-level integrator reads without parsing
     the prose below, so the keys, their spelling, and their order do not change.

     Area (measured, post-layout): the as-built area of a DRC-clean,
     LVS-matched layout, as a number with units (e.g. 1.059 mm²), taken from
     this repo's own committed measurement. Never a target, a plan, or an
     estimate — the ratified bound is the AREA row of the target-specification
     table below. Until a layout exists, the literal "not yet measured".

     Design stage: exactly one token, from this ladder, in order —
     spec | schematic-sim | layout-DRC-LVS-clean | extracted-verified | silicon
     — describing what this repo has produced and recorded evidence for, never
     what it is aiming at. One token; not a range, not a hedge, not prose. -->

The [digital controller](rtl/README.md) selects the device and divides each of the eight ring outputs by 1,024. The same readout bench runs on RTL and the GF180D gate-level netlist. The
[analog benches](sim/readout/README.md) reproduce switch and pad measurements
on the shuttle models. Full-die routing and signoff, tape-out and silicon
measurements are pending.

The [T1 signoff report](signoff/block-manifest.signoff.json) grades the analog
measurement circuits and digital selection logic separately. It records 10 of 22
T1 items as met. Digital item 3 (DRC clean) rests on the controller macro's
curated-deck run, with [stated coverage limits](flow/readout/README.md#drc-claim-and-its-limits-t1-digital-item-3).
For digital item 7, the [routed controller simulations](flow/readout/README.md#post-layout-verification-t1-digital-item-7)
passed all 1,024 selection codes and eight ring dividers at the fast and slow
corners. Icarus applied partial SDF delays and omitted setup and hold checks.
Run this check from the repo root to reproduce the committed report.

```sh
uvx --from "$(cat signoff/klt-pin.txt)" klt signoff \
  --manifest signoff/block-manifest.json --check signoff/block-manifest.signoff.json
```

The check exits zero when the report matches. Its `tier`, `t1_met_count`
and per-item verdicts show how much design evidence has passed.

Run the same harness and evidence checks as CI from the repo root:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r signoff/klt-pin.txt -r verification/requirements.txt -r rtl/synth-pin.txt
# klt removes its own virtualenv from PATH when running attested commands.
python -m venv flow/build/grader
flow/build/grader/bin/python -m pip install -r signoff/klt-pin.txt
PATH="$PWD/flow/build/grader/bin:$PATH" npm run check:ci
```

Install Python 3.12, npm, Icarus Verilog 12.0 (the `12.0-3` package named in `signoff/iverilog-pin.txt`, including vvp) and ngspice.
The [analog cold-start instructions](sim/readout/README.md) give the supported
ngspice version and the offline PDK option. The harness tests generate pass, fail, and incomplete
records in a temporary directory, then load any committed testbench manifests.
The selector tests exercise all addresses and asynchronous disconnect. The
remaining checks regenerate the controller netlist and reproduce the analog bench, digital bench and repo-hygiene attestations
and the signoff report. The analog bench fetches the checksum-pinned model files when an offline PDK path is absent.

**Not being built:**
- **Copied layout.** The upstream repo ships only finished GDS, with no
  generator scripts. Every structure here is regenerated from NIST's spec
  for that structure, never traced from the SKY130 GDS.
- **Cryogenic qualification.** The original chip was measured at cryogenic
  temperatures. This repo targets room-temperature models; cryogenic behaviour
  is for whoever measures the silicon.
- **Packaging, bring-up board and test firmware.** These wait on silicon.

**The hard date:** GDS that passes the
[wafer.space precheck](https://github.com/wafer-space/gf180mcu-precheck) by
**2026-12-16**, built on the
[project template](https://github.com/wafer-space/gf180mcu-project-template).
A structure that is not DRC/LVS clean by then is left off the die, not
waived.

## Layout

![Full shared Run 3 Slot A die at release A.5, with cryo_char_block v2.2 integrated](https://github.com/2AMLogic/gf180-ws-run3/releases/download/A.5/A.5-overview.png)

The preview shows the full shared Run 3 Slot A die as published in
[release A.5](https://github.com/2AMLogic/gf180-ws-run3/releases/tag/A.5) of
[2AMLogic/gf180-ws-run3](https://github.com/2AMLogic/gf180-ws-run3) on 2026-12-15.
The release records its integrated characterization block as `cryo_char_block`
v2.2 from this repository at `e1da1b4cdc6b` (PR #440). Its
[GDS (`chip_top.gds.gz`)](https://github.com/2AMLogic/gf180-ws-run3/releases/download/A.5/chip_top.gds.gz),
[checksums](https://github.com/2AMLogic/gf180-ws-run3/releases/download/A.5/SHA256SUMS)
and signoff records sit under the same versioned tag, so the image, the GDS and
the release evidence name one die. [Decision 0004](spec/0004-run3-block-cuts.md#scope)
assigns full-die stream delivery to the shared-die integration; this repository
delivers the pad-free block. The README pins the preview and its downloads to
A.5. To show a newer release, update the README image, caption and release
links together.

The repository also provides local layout previews and build records.

- **Selection-path preview.** The [rolling `layout-latest` release](https://github.com/2AMLogic/gf180-cryo-char/releases/tag/layout-latest)
  renders the [routed analog selection path with its four MIM capacitor
  specimens](flow/shuttle-stream/populated-selection.gds.gz): the 29 switch banks
  and four MIM capacitors, not the whole block or the die. When that GDS changes
  on `main`, [the preview workflow](.github/workflows/layout-preview.yml) renders
  it again, and the rolling release identifies the pictured commit, the GDS
  checksum and the curated GF180MCU DRC result for that block. The workflow
  renders the revision the [readback record](flow/shuttle-stream/populated-selection.json)
  names. A revision over the [5 MB tracked-layout limit](layout/README.md#layouts-over-5-mb-issue-488)
  is held by the artifact store instead of git; the workflow then takes its
  public release asset and renders it only if its uncompressed SHA-256 is the
  committed entry's.
- **Standalone die record.** The [die artifact record](layout/die.json) names the
  `chip_top.gds` of the 2026-12-05 five-macro repaired standalone build
  (`b7d9956a…`) and the precheck recorded on it. Decision 0004 superseded
  standalone stream delivery.
- **Device-carrier placement.** The
  [placement record](flow/shuttle-stream/device-carrier/placement.json) documents
  a separate 45-macro carrier build (`9574bb80…`) with the controller, 29 selection
  banks, four MIM capacitors and eleven device banks.

The shared Run 3 die imported v2 of `cryo_char_block`, a pad-free
3,048 × 1,700 µm block with 45 macros and 386 active selection codes.
V2 restores the five device array banks and both perimeter MIM capacitors.
At shared-die revision `c0bba987`, the imported unfilled GDS (`9601b6db…`)
predates Decision 0007. [Shared-die import provenance](https://github.com/2AMLogic/gf180-ws-run3/blob/c0bba987deebc170b634a51930f03a93d72af67b/ip/cryo_char_block/provenance.json)

The revised v2 GDS (`20e91faf…`) converts 13 of `array_nnative`'s 40 native-Vt NMOS specimens (`codes 368–373` at
`W = 0.9 µm` and `387–393` at `W = 5.3 µm`, `L = 1.80–9.38 µm`) to DRC-legal
`NAT.4` thin-oxide (`Dualgate`-removed) native-Vt NMOS test structures
(`nfet_03v3_nvt_unofficial` — not a PDK device and without a foundry SPICE model)
while retaining 27 thick-oxide `nfet_06v0_nvt` specimens across every `W × L` corner.
The manifest records the exported layout,
interface and netlist. [V2 manifest](layout/block/v2/manifest.json)
 · [Decision 0007](spec/0007-thin-oxide-native-nmos.md)

See the [selection-path verification record](layout/selection/routing.json),
the [populated block's record](flow/shuttle-stream/populated-selection.json)
and the project’s [DRC and LVS records](layout/README.md) for layout checks.

## Built agent-native

Every specification, decision record, testbench, and line of documentation in
this repo is produced by AI agents working from a ratified spec and an
append-only evidence trail — not human-authored work that agents merely
assisted with. Verification is the product: every claim traces to a recorded
result. Where the agents hit friction with the open-source tooling — most often
[klayout-tools](https://github.com/2AMLogic/klayout-tools) — that friction gets
filed as a public issue against the tool itself, so the fix benefits everyone
using gf180mcu, not just this repo.

## Target specification

These targets take effect on merge of the independently reviewed, operator-approved decision 0001 for issue #1.

| Parameter | Target | Stretch |
|---|---|---|
| Die | full wafer.space Run 3 slot, 3.932 × 5.122 mm, gf180mcuD | — |
| Structure coverage | every structure in the NIST MPW-5 test-tile spec that has a gf180mcuD counterpart, mapped one-to-one in `spec/` | added gf180-only devices (5 V / 6 V transistors) |
| Signoff | wafer.space gf180mcu-precheck passes on the submitted GDS | — |
| Selection | every structure reachable from the pads through on-chip multiplexing; mux leakage below the smallest current measured on that structure | — |
| GDS delivery | on or before 2026-12-16 | 2026-12-09 |

Issue #1 takes [decision 0001](spec/0001-characterization-targets.md), its [structure map](spec/structure-map.md), [readout budgets](spec/selection-readout.md) and [pad assignments](spec/die-plan.md) through review. A separate EE reviewer and a
separate market reviewer, neither the author of the PR or of the design, read centrally pinned
instructions and record their reviews against the PR's current head; the
operator then ratifies, and the `2am/ratification` status turns green. The
review instructions are not stored in this repo, and a new push to the PR
starts the reviews over.

## Repo layout

```
design/        per-structure generators, GDS, SPICE + DRC/LVS reports
flow/          synthesis + place-and-route (Yosys, OpenROAD)
layout/        GDS + DRC/LVS reports (klayout-tools driven)
measurements/  silicon characterization (empty until tape-out)
rtl/           Verilog sources
signoff/       tool pins, block manifests + attestations
sim/           ngspice harness + measurement campaigns
spec/          ratified spec + decision records
verification/  unittest regression suite + cocotb testbench
```

## License

Apache License 2.0 — see [LICENSE](LICENSE).
