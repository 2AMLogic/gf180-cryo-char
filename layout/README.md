# layout

The [MIM characterization specimens](mim/README.md) cover selection codes 452–455. Each specimen has a generated GDS, standalone physical checks and device-extracted capacitance measurements.

GDS, the tape-out runners and the precheck evidence. Nothing here runs a heavy
job on the host you type on: `build.sh`, `precheck/run.sh`, `diecheck/run.sh`,
`reroute/run.sh` and `fill.sh` submit the work to the Spot batch fleet and
bring the evidence back. `release.sh` assembles and checks the delivery of
the die, and touches neither the fleet nor the forge.

| Path | What it is |
|---|---|
| `toolchain.json` | The pins: the wafer.space template, precheck and PDK commits, the Nix installer, the slot's die, and the `klt` commands the runners call. Its `_comment` is append-only: a new pin is a new paragraph. |
| `toolchain_pin.py` | The one pin check that every runner and the CI test share. |
| `build.sh` | The pinned template -> `chip_top.gds`, on Spot. |
| `precheck/run.sh` | One GDS -> the wafer.space precheck, on Spot. |
| `diecheck/run.sh` | One GDS and its routed DEF -> die-level LVS and DRC, on Spot. |
| `reroute/run.sh` | The readout macro's route and its verification, replayed, on Spot. |
| `blockcheck/run.sh` | One pad-free block: its dummy fill, then LVS and DRC, on Spot (#405); the same job as the die check with `--top`, no CUP deck. |
| `block/` | The device characterization block for the shared Run 3 die (#405): `contract.json` (top cell, outline, pins), the floorplan, the fit study, the GDS, LEF, DEF and reference netlist of `cryo_char_block` and the manifest binding them. |
| `release.sh` | The tape-out delivery of the die `die.json` names (decision 0001, T5): `check` whether it may be released, `stage` it for a tag, `verify` a staged or published copy against the tagged commit. |
| `fill.sh` | One unfilled stream -> the pinned GF180D dummy fill of it, on Spot; its record is a build record (#93). |
| `netlist.py` | The `chip_top` reference netlist, generated from the DEF and the GDS's pin labels (#91). |
| `cup_census.py` | The die check's CUP census: the CUP deck's markers against the pad hierarchy and the pin (#91). |
| `lef.py` | The one LEF macro parser every caller reads an abstract through (#219): each macro's size, origin, pin ports and obstructions in nanometres, on the standard library alone. |
| `jobs/` | What the Spot instance runs. `nix-env.sh` is the bootstrap every job shares. |
| `spot.py`, `spot_record.py`, `records.py` | The submit / collect / record driver and the record format; a new record replaces the cloud identifiers its shard brings back with placeholders (see Records). |
| `build/records/`, `precheck/records/`, `diecheck/records/`, `reroute/records/` | Evidence records, append-only. |
| `die.json` | The die `main` holds: its GDS by sha256 and the records behind it. |
| `artifacts.json` | Every GDS this repo has stored, by sha256. |
| `stored.py` | The layouts over 5 MB (#488): which revision a record names, custody of a stored one, and the writers' size rule (see The GDS). |
| `selection/` | The analog selection path (#90): `bus-interface.json` names every force/sense pin by selection address and fixes the bus layer, pitch and track order, derived from `spec/` and replayed in CI; `probe.py` checks a selection-path netlist against it; `switch_banks.py` builds the 29 transmission-gate bank macros from the PDK PCells at the spec's switch geometry and records DRC, LVS, the probe and a dummy-free landing window at every pin on them (`switch-banks.json`, `switch_banks.gds`, `banks/*.lef`); `route.py` places the banks under the north edge, routes them to the nine analog pads and the four MIM specimens, and records the hierarchical extraction, the probe, the sense-bus clearance, both DRC decks and the off-branch loading against the readout budget (`routing.json`, `routing.gds`). |
| `_work/` | Scratch, never committed: staged tarballs and collected job outputs. |

## Run a job

```
layout/build.sh check
layout/build.sh submit [--group ID] [--probe] [--timeout SECONDS] [--on-demand] [--dry-run]
layout/build.sh collect GROUP [--wait SECONDS]
layout/build.sh record layout/_work/runs/GROUP/s00 --as-die
```

`precheck/run.sh` takes the same four steps, with
`submit --gds FILE --label NAME [--cob] [--id HEX8] [--threads N] [--workers N]`
and `record ... --is-die`. So does `diecheck/run.sh`, with
`submit --gds FILE --def FILE --label NAME [--break INST.PIN] [--budget ...]`
(below), and so does `reroute/run.sh`, with `submit [--group ID]` and
`record SHARD_DIR` (below). So does `fill.sh`, with
`submit --gds FILE --label NAME` and
`record SHARD_DIR --unfilled FILE [--stored FILE] [--as-die]` (below). The
precheck and the die check also take `is-die RECORD_ID`, which points
`layout/die.json` at a record committed earlier.

- `check` validates `toolchain.json` and looks every pinned `klt` command up in
  `klt --help`. A missing command is exit 1, naming the command and the
  `uv tool install` that fixes it. Every runner runs it before anything else.
- `submit` refuses a tree with uncommitted `layout/` changes, because the job
  runs the committed tree. It archives `layout/` at HEAD, adds the upstream
  repos at their pinned commits under `layout/vendor/` (`git archive` of the
  commit, so git verifies it and the job clones nothing), and for a precheck
  the GDS under test, for a die check the GDS and the DEF it was routed
  from, and for a fill the GDS it fills. `--dry-run` stages the tarball and
  touches no AWS.
- `collect` pulls the shard's outputs into `layout/_work/runs/GROUP/s00/`. The
  group id is the job id's prefix in the fleet's job store
  (`$BATCH_JOBS_PREFIX/<group>-sNN`), so a job submitted from another
  checkout is collected by that id, not submitted again.
- `record` verifies what came back and writes one record, or refuses to. With
  no `GROUP.submit.json` on this host (the group was submitted elsewhere),
  it rebuilds one from the shard's own `run.json`, `status.json` and job
  summary: the commit, source tarball and GDS the job names, and the pins
  as committed at that commit. Nothing is re-staged; the record describes
  the job that ran. It says so, and the rebuilt file carries
  `recovered_from`.

`submit` always passes `--wait-for-capacity 600`, as the worker host rules
require: a full Spot budget is waited out, not failed.

### Reclaims

A shard Spot reclaims is `interrupted`; the fleet captain's reconcile pass,
which runs every two hours, relaunches it from scratch, and `collect` keeps
polling through that. To not wait out the reconcile, run the same `submit`
again with the same `--group`: the job id keeps its launch ledger, so the
record's `retry_count` still counts the lost attempt. The precheck has no
checkpoint to resume from: every reclaim is a whole run paid again. One run
is about 87 minutes of wall time on `m7i.4xlarge` Spot (5,096 s, 5,199 s and
5,238 s in the three passing records; the failing five-macro run took
3,462 s), of which about 90 s is the Nix and PDK bootstrap and the rest the
flow. `run.json` and `status.json` carry the instance type and lifecycle,
not a rate: the Spot price of `m7i.4xlarge` in us-east-1 was $0.3528/h on
2026-11-30 (`aws ec2 describe-spot-price-history`), so a run is about $0.50
at that price; on-demand is billed at AWS's published rate for the type.

**After two reclaims, submit on-demand.** A precheck Spot has reclaimed
twice does not get a third Spot launch: it takes `submit` with the same
`--group` and `--on-demand`, capacity that cannot be reclaimed, under the
same per-job cap. The same `--group` keeps the job id, so the record's
`retry_count` still counts the lost attempts. The north-analog precheck
(record `20261130-212834-e210793-north-analog`) is the cost of not doing
so: three paid launches, `retry_count` 2, the first two reclaimed 1,413 s
and 3,242 s apart in the launch ledger (1,015 s and 2,883 s of guest time,
as the submitting session saw it, #92) before the 5,238 s pass.

**From a loom-worker this is a human-hands step.** `--on-demand` needs a
submit identity allowed `ec2:RunInstances`; the loom-worker role is refused
by IAM (`UnauthorizedOperation`, re-confirmed 2026-11-30 with
`aws ec2 run-instances --dry-run`; 2AMLogic/2am#7963 tracks the unapplied
policy), so from a worker that submit stages the job and launches nothing.
Record the reclaims on the issue and hand the `--on-demand` submit to an
attended session with that identity (`2am-admin`; `repo-script-batch.md`
in 2am).

## What the job does

Every job runs as a `repo-script` shard on the batch fleet's heavy image. Each
one bootstraps the same toolchain wafer.space's own CI and Docker image use:

1. installs Nix at the sha256-pinned release in `toolchain.json`;
2. runs `make clone-pdk` in the upstream tree, so Ciel delivers gf180mcuD at
   the open_pdks commit that tree's Makefile pins;
3. refuses to continue unless `$PDK_ROOT/gf180mcuD/SOURCES` names that commit;
4. records the tool versions of the upstream flake's dev shell (`tools.json`);
5. runs the flow.

The build runs the template's own `librelane-condensed` target with the
Makefile variables pinned in `toolchain.json`. The precheck runs
`precheck.py --top chip_top --slot 1x1` from the pinned precheck tree; its exit
code is the verdict. `--probe` stops a build after step 4, to prove the
environment in minutes before spending the flow's time on it.

The fleet's PDK store is deliberately not used. It carries another open_pdks
revision, and the DRC decks the precheck runs ship inside the PDK.

## Die check: LVS and DRC of the whole die

The precheck has no LVS step, and a probe survey is not a compare. The die
check (`layout/diecheck/run.sh`, issue #91) is the one run that compares the
populated `chip_top` against a netlist and runs the PDK's own GF180D deck on
the same GDS. Its pass verdict is the precheck's deck set, and the one deck
the precheck switches off, CUP, runs as a pinned census (below):

```
layout/diecheck/run.sh check
layout/diecheck/run.sh submit --gds FILE --def FILE --label NAME [--break INST.PIN] \
    [--budget lvs=SECONDS,drc=SECONDS,density=SECONDS,antenna=SECONDS,cup=SECONDS] [--timeout SECONDS]
layout/diecheck/run.sh collect GROUP [--wait SECONDS]
layout/diecheck/run.sh record layout/_work/runs/GROUP/s00 --is-die
```

- `--gds` is the die under check, density-filled: density is judged after
  fill, so the GDS is the one the precheck ran on. `--def` is the routed DEF
  the stream was assembled from (`flow/shuttle-stream/assemble.py` reads its
  `COMPONENTS`). Both are staged under `layout/diecheck/in/<label>.*` and
  pinned in the submit record by sha256; `record` refuses a job that read
  another.
- The reference netlist is generated in the job, never shipped
  (`layout/netlist.py`): every placed cell a black box with the pins klt will
  read from its own labels; every wire from the DEF's `NETS` and
  `SPECIALNETS`; every `DVDD` on `VDD` and `DVSS` on `VSS`, as
  `flow/padframe-power/connect.py` strapped them and `spec/die-plan.md`
  pairs them; every package terminal on the pad pin its label sits on, read
  off the bondpad metal the way klt resolves a pin. The compare anchors the
  terminals by name, so a swapped pad is a mismatch, not a pairing. The
  pad's DEF instance is the one the stream assembler's own check names: a
  pad's DEF position is the lower left of its LEF box, transformed and
  doubled, which a rotation or mirror moves off the cell's GDS origin, so
  the generator recovers that offset per master and orientation from the
  placed instances (the first full-die run, 2026-12-01, found 37 of the 74
  terminals on rotated or mirrored pads that an origin-only rule could not
  place).
- The verdicts come back, each its own `--format json` report: `lvs.json`
  (the compare; `status: match` is the pass) and `lvs-open.json` (the
  negative control: the same netlist with the pin `--break` names opened,
  which must mismatch, with an entry naming the opened net). Then `klt lvs
  --check` replays both LVS reports in place, and a report that drifted is a
  failed check.
- The DRC is four `klt drc --engine klayout` invocations of one deck, the
  Ciel-delivered `gf180mcu.drc` at the pinned open_pdks commit, each with
  the deck selection that `diecheck.decks` in `toolchain.json` pins. Three are
  the precheck's own, and they carry the verdict: `drc.json`
  (`all,-antenna,-density,-cup`), `drc-density.json` (`density`) and
  `drc-antenna.json` (`antenna`), as `precheck.py` runs them at the pinned
  precheck commit. Zero violations in each is the pass. Before each run the
  job lists that selection's rule categories by running the deck on an empty
  layout (`drc*.categories.txt`), and the run must declare exactly that set:
  a native deck is `coverage_unknown` until its categories are asserted, and
  that is not clean. klt calls a selection that found nothing
  `clean_partial`, because the selection leaves decks out (15 for the first,
  176 and 164 for the other two of the registry's 177). The die check counts
  a selection as `clean` when it found nothing, its categories were asserted
  over a selection klt fully measured (every selected deck started), and
  nothing was skipped but the decks the selection itself leaves out. The
  three together are the precheck's whole deck set, so their combined
  verdict, 762 categories, is the die check's `clean`; each stage keeps the
  status klt gave it.
- The fourth is `drc-cup.json` (`cup`), the deck the precheck switches off.
  It never counts for the verdict; `cup-census.json` reads it (below).
- The record's `pass` needs the compare, the control, the three selections
  clean, the census and the replay; `record` writes it only after reading
  each verdict back from its report and finding it agree with the job's
  summary, and the census agree with the CUP deck's report and the staged
  pin.
- `--break` is required in practice: without it no control runs and the
  record is a fail. Pick a pin that is connected on the die, e.g. the
  controller's `ctrl.clk`.
- `--budget` sets the wall time for each call: each LVS compare (`lvs`) and
  each deck invocation (`drc`, `density`, `antenna`, `cup`). Submit counts
  one LVS call, a second for `--break`, and four deck calls. For each call
  with a budget it reserves the requested time plus 60 s for forced
  termination. The sum must fit within 7,200 s on the heavy profile, or
  within `--timeout` if smaller. An omitted budget leaves that call unbounded
  within the job cap. Omitting `--budget` leaves every verdict unbounded.
  The submit record stores the supplied limits in `input.budget`.
- Leave time for bootstrap, netlist generation, deck preparation, report
  replays and summary writing. These steps have no individual budget. If the
  outer cap interrupts the job before the summary, it can leave the job
  without `diecheck.json`.
- A bounded call that exits 124 or 137 without a report is recorded in
  `diecheck.json` with `status: timeout`, its exit code and its `budget_s`.
  If a forced kill (137) interrupts the JSON write, the unfinished report
  also counts as a timeout. The open control needs a complete primary LVS
  report, and each replay needs its own complete report. A skipped step has
  `exit_code: -2`. Independent verdicts still run.
  Collection records a `fail` and preserves the completed verdicts.

Prove the Spot path in minutes before spending the hour: `submit` the
committed fixture with `--gds verification/fixtures/diecheck/chip_top.gds
--def verification/fixtures/diecheck/routed.def --label probe --break
tie_pad1016_A.ZN`. The job runs end to end on it; the compare reports the
cut's supply mismatches (its README says which) and the control adds its one
entry. Do not `record` a probe.

The probe ran live on 2026-12-01 (group `cryo4-diecheck-probe-20261201b`,
`m7i.4xlarge` Spot, 145 s of wall): nix and the PDK bootstrap 88 s, the
pinned klt install 10 s, each compare 16 s, the native deck 14 s over all
772 of its rule categories, both replays `match`. It reported what the local
run reports (22 and 23 entries, the control's one added) and 174 violations
on the cut, every one at its clipped edge (`CUP.3` 116, `DM5.3` 24, `DM3.3`
16, the rest one each): a cut is not DRC-clean and the probe is not a
record. The same probe found the heavy image's own `klt` is 0.9.0 and its
`klayout` only on the flake's dev shell, which is why the job installs the
pin and runs the deck in that shell. klt 0.9.2 notes that its curated deck
was cut against open_pdks `f6eeac7` while the PDK is the pinned `792ef67`
(`provenance.pdk.compatibility` in every report); the native deck itself is
the pinned PDK's own file.

The first full-die run (2026-12-01, group `cryo4-diecheck-five-macro-20261201a`,
the filled five-macro die, `m7i.4xlarge` Spot) was killed at the 7200 s cap
inside its first `klt lvs`. The job never reached its summary, and the shard
lacked the `run.json` that `record` uses to recover a submit record. Where the compare's time goes, measured
on the same inputs under klt 0.9.2 on one core (a local probe, not a
record): `read_layout` 1.5 s, layer preparation 129 s, the label walks about
3 min, `LayoutToNetlist.extract_netlist()` between 6 and 18 min (two samples, 362 s and 1,074 s), the probing of
5,891 abstract pins 25 s, and then `_detect_dead_metal`, klt's dead-metal
report, which the compare never reads and which is quadratic in the nets and
in the dead components: it had not finished 10 min later, and on Spot the
compare did not finish in 7,180 s. The layout pin now includes the upstream
fix, which skips this analysis during inline LVS and speeds up the abstract
label walk. [klayout-tools#8460](https://github.com/2AMLogic/klayout-tools/pull/8460)

With the open control enabled,
`--break ctrl.clk --budget lvs=900,drc=2400,density=800,antenna=900,cup=400`
reserves `2 × (900 + 60) + 2400 + 800 + 900 + 400 + 4 × 60 = 6660 s`. That
leaves 540 s of the 7200 s cap for the bootstrap (116 s in the December 5
record), the four category listings, the replays, the census and the
summary. The `drc` allocation allows for the critical path of the 162-deck
selection, which with eight parallel deck workers is its slowest deck. On
the repaired five-macro die the four invocations took 1,504 s, 359 s, 38 s
and 18 s (the precheck's own density and antenna stages took 6:07 and 8:41
there), and each compare about 570 s.

### The CUP census

The pinned precheck runs the deck's KLayout DRC stage with
`decks=all,-antenna,-density,-cup`, commented `disable CUP for now`
(`precheck.py` at `wafer_space.precheck.commit`, `9b4e7dab`). The foundry's
own `gf180mcu_fd_io` pad cells draw Metal5 slots inside the bond pad that
`CUP.3` flags (minimum space of a Metal5 line used for bond pads), on every
die built on that pad ring. The operator ruling of 2026-12-05 settles how the
die check treats it:

- **The pass verdict is the precheck's deck set.** The three selections
  above must be clean, density and antenna included; nothing else is
  relaxed.
- **The CUP deck keeps running, as a pinned census.** `layout/cup_census.py`
  reads `drc-cup.json` and the die, and the check fails if any CUP marker
  lies outside the unmodified pad cells, or if the pinned count or digest
  moves. Metal this repository draws under a pad is still caught: it adds a
  marker.
- **No other rule is waived.** The exception is this one deck on these
  cells, and the same census covers the carrier chain (#260).

The pin is `diecheck.cup_census` in `toolchain.json`, measured on the
repaired five-macro die (GDS `b7d9956a…`, the `decks=all` report of record
`20261205-005333-cabbf47-five-macro-repaired`) and cross-checked against the
operator's flat comparison of December 4:

| What is pinned | Value |
|---|---|
| Rule | `CUP.3` |
| Items the deep report lists | 696: 58 in `Bondpad_5LM`, 522 in `chip_top`, 29 in each of the four signal pad masters |
| Flat markers | 6,438 (4,292 distinct geometries): every item through every placement of its cell, 74 pads |
| Flat digest | SHA-256 `803c831b32bf0bc1ceb02767f942ec900f17f42022569f286c55a5ba02de5417` of the sorted flat records |
| Precheck it mirrors | `wafer-space/gf180mcu-precheck` at `9b4e7dab6af073d02b81ecc368069540d2f67db9`, `KLAYOUT_DRC_OPTIONS.decks` |
| Deck and PDK | `gf180mcu.drc` content hash `sha256:e7c7d2597890cfcb4cf0e5312f5652051a119fb3e1cc1772a6e5c04594bc65d8`, open_pdks `792ef670…` |

A KLayout deep-mode report lists a marker once, in the frame of the cell
that holds it, however many times that cell is placed; the census flattens
it the way a flat run reports, so the verdict does not depend on where in
the hierarchy a run chose to report a marker. The census holds when:

1. the deck reports nothing but `CUP.3`;
2. every marker is reported inside the pad hierarchy, and every marker in
   the top cell is placed by klt inside one pad instance;
3. every cell under a `gf180mcu_fd_io__*` instance draws the same pad,
   guard-ring-mark and Metal1–5 shapes and places the same sub-cells as the
   library's cell of that name (`libs.ref/gf180mcu_fd_io/gds/
   gf180mcu_fd_io.gds` of the Ciel-delivered PDK);
4. every flat marker lies inside a pad instance; and
5. the item count, the flat count and the flat digest are the pinned ones.

`cup-census.json` is committed with the record and lists what failed; a
census that could not run is written as a failed one, never a missing
verdict. A passing record's census is checked again by `record` (against
the staged pin and the CUP deck's report) and by the CI gate (against the
pin file as committed), so a moved census pin or deck selection needs a new
die-check record, as a moved precheck pin needs a new precheck record.
Re-pinning is a reviewed change to `toolchain.json` for a pad ring that
deliberately differs, not something a run does by itself: the stock ring's
markers are what the pin holds, and any other marker set fails until an
operator rules on it.

## Fill: the dummy fill of a streamed die (issue #93)

The template build fills inside LibreLane. A die streamed from the routed
DEF and the configured frame (`flow/shuttle-stream/`) is filled on its own,
and that fill is its build: the step that produces the bytes the precheck
and the die check then judge. `layout/fill.sh` runs it on the Spot fleet,
like the other runners:

```
layout/fill.sh check
layout/fill.sh submit --gds FILE --label NAME [--group ID] [--timeout SECONDS]
layout/fill.sh collect GROUP [--wait SECONDS]
layout/fill.sh record SHARD_DIR --unfilled FILE [--stored FILE] [--as-die]
```

- `--gds` is the unfilled stream. It is staged under
  `layout/fill/in/<label>.gds` and pinned in the submit record by sha256.
- The job (`layout/jobs/fill.sh`) bootstraps the pinned toolchain as every
  job does, then runs the pinned open_pdks `fill_all.rb` through the locked
  KLayout of the template's flake, with the template's own
  `KLAYOUT_FILLER_OPTIONS` (`Metal2_ignore_active: true`) and eight worker
  threads. It brings back the filled `chip_top.gds`, the sha256 of both
  streams and the digests of the deck scripts it ran. The fill of the
  five-macro die took 11 s, in a job of 90 s of wall on `m7i.4xlarge` Spot.
- `record` writes a build record under `layout/build/records/` (schema
  `build-record/2`) after the job's own digests name the stream it was given
  (`--unfilled`, which must also be the staged one) and the one it wrote, and
  the stream's fill readback passes (`flow/shuttle-stream/check_fill.py`, on
  the collector): the filled GDS is the unfilled one plus the seven GF180D
  fill cells and nothing else. The readback report is the record's evidence
  and its polygon counts the record's metrics. The template build's die
  checks apply (`klt cells`, `klt stats --geometry-digest`), and a pass
  stores the GDS in `layout/artifacts.json`.
- A fresh fill reproduces a stream's geometry, never its bytes. A GDS carries
  the time it was written, and the fill threads write their polygons in an
  order that changes from run to run. So a stream that was prechecked and
  die-checked before this stage existed cannot be filled back into its own
  sha256. `--stored FILE` names such a stream: the record takes it as the
  die's GDS once it passes the same fill readback against the same unfilled
  stream and carries the job output's geometry digest, and it keeps the job's
  own output beside it as `job_gds`. Without `--stored` the job's output is
  the die, and its precheck and die check run after it, as for the template
  build.
- `--as-die` points `layout/die.json` at the record's GDS, as the template
  build's `--as-die` does, and drops the pointer's precheck and die-check
  records. For a `--stored` die those were committed earlier, so name them
  again:

```
layout/precheck/run.sh is-die RECORD_ID
layout/diecheck/run.sh is-die RECORD_ID
```

  Each refuses a record that is missing, not intact, not `pass`, or for
  another GDS than the one `die.json` names.

## Re-route: the readout macro and its verification (issue #123)

The routed `cryo_char_ctrl` under `flow/readout/` is evidence, and it is
stale the moment `rtl/cryo_char_ctrl.gl.v` changes: `route.json` binds the
netlist by sha256, and every record beside it binds the GDS. The re-route
(`layout/jobs/reroute.sh`) is the one run that re-derives all of it from the
committed netlist, as one `repo-script` job:

```
layout/reroute/run.sh check
layout/reroute/run.sh submit [--group ID] [--timeout SECONDS]
layout/reroute/run.sh collect GROUP [--wait SECONDS]
layout/reroute/run.sh record layout/_work/runs/GROUP/s00
```

- `submit` archives `flow/`, `layout/`, `rtl/` and `signoff/` at HEAD, and
  refuses a tree with uncommitted changes under any of them. It also stages
  the Kelvin MIM abstract the five-macro floorplan reads, read from this
  repository's own history at the commit `flow/controller-integration/
  README.md` names, so it is the bytes that record's `MIM_LEF_SHA` pins. The
  submit record pins it, the netlist and the P&R request by sha256.
- The job bootstraps the shuttle PDK as every job does, then has Ciel
  deliver the route pin beside it (`reroute.route_pdk_open_pdks_commit`): the
  route, DRC, LVS, ERC, extraction and STA read the route pin, and the
  five-macro floorplan reads both. It installs the two pinned klt revisions
  the records name (`klt_route_commit`, `klt_extract_commit`) and the
  released klt beside them, then runs `flow/reproduce.py --record`, the
  abstract LEF, both DRC decks, LVS with its two fault controls, ERC with its
  open-contact control, extraction, both timing cases and
  `controller-integration/verify.py`, and finally `flow/reproduce.py
  --reroute`: a second, independent route compared with the bytes `--record`
  just wrote, which is the replay the acceptance names and CI cannot run.
  OpenROAD is the image's own
  `/usr/local/bin/openroad`, never the dev shell's: the route's toolchain of
  record is the heavy image, so `reroute.openroad_version` is read from the
  image's record and the 2026-11-26 route's worker Docker pin is history.
- The regenerated files come back under `reroute/out/artifacts/` at their
  repository paths, and `reroute.json` reads every verdict back from the
  report beside it. The job's exit code is the route's; a verification that
  fails is a verdict in the summary, never a lost artifact.
- `record` writes one re-route record only after the shipped `route.json`
  binds the netlist this checkout staged, every artifact still hashes to what
  the summary says, the OpenROAD that routed is the pin, and the floorplan ran
  the binary and not Docker. The artifacts then replace the committed ones
  under `flow/readout/` and `flow/controller-integration/` by hand, unchanged;
  the record is the evidence that those bytes are a replay, not an edit.

The re-route has launched eight times as of 2026-12-01. Three runs were
stopped by the job script's own bugs (a relative flake path, a report path,
a shell builtin where `nix develop` execs a binary), each within two
minutes of the bootstrap; two completed and let the verdicts surface bugs
in the flow scripts (a `sys.path` root one level high, an `-o` that `klt
extract` refuses with `--no-netlist`, a rail that now reaches the edge with
three rectangles, a PDK directory one level short); two passed. A passing
run takes about 400 s of wall on `m7i.4xlarge` Spot, of which about 80 s is
the Nix and shuttle PDK bootstrap, 15 s Ciel for the route pin, 60 s the
three klt installs, 95 s the route itself, and the rest verification (LVS
with its controls 40 s, extraction 31 s, native DRC 29 s). The route is
single-threaded OpenROAD on a 650-cell macro and the verification is
KLayout. The passing runs produced byte-identical DEF, GDS, LEF, SPEF,
as-built netlist and `route.json`; only the reports that embed the job's
path or an OpenROAD invocation id differ between runs. Three records are
kept: `20261201-160534-d2f2f6d-readout` ran the recipe before the
extraction record was slimmed by `flow/extract_readout.py`,
`20261201-162337-a6b98ab-readout` is the recipe before the final
`--reroute` phase was added, and `20261202-190812-cff1024-readout` is
that phase's own run and the replay's evidence: group
`cryo123-reroute-20261201T162815Z`, the recipe as committed at
`cff1024`, reclaimed by Spot once and relaunched by the captain's
reconcile (`retry_count` 1, 536 s of wall on `m7i.4xlarge`, 101 s of
it the replay against the 98 s route it checked), with
`exit_codes.replay` 0: a second, independent route reproduced the bytes
`--record` had just written. Its 11 deterministic artifacts are
byte-identical to the ones committed under `flow/readout/` and
`flow/controller-integration/` from `20261201-162337-a6b98ab-readout`;
only the four reports that embed the job's path or an OpenROAD
invocation id differ, so nothing under `flow/` was replaced for it and
no signoff record was re-attested.

### Checking a committed report

`klt lvs --check` re-hashes the inputs a report names. The job tree is a
`git archive`, so the job gives itself an empty git root and klt records its
inputs relative to it: the GDS at `layout/diecheck/in/<label>.gds` and the
netlist at `diecheck/out/chip_top.spice`. Before LVS starts, the worker checks
that klt reports the pinned Git commit and `dirty: false`, then logs the commit
in `phases.txt`. This check also applies to an install supplied through
`WS_KLT_HOME`. For a completed compare, use the
install spec in the raw report and the GDS whose hash the record names.
For the five-macro die, unpack `filled/chip_top.gds` from the archive in
`flow/shuttle-stream/filled.artifacts.json`.

```bash
record=$(realpath "layout/diecheck/records/<record>")
gds=/path/to/filled/chip_top.gds
work=$(mktemp -d)
git init -q "$work"
layout_path=$(jq -er '.layout.path' "$record/lvs.json")
mkdir -p "$work/$(dirname "$layout_path")" "$work/diecheck/out"
cp "$gds" "$work/$layout_path"
cp "$record"/{chip_top.spice,lvs.json} "$work/diecheck/out/"
klt_install=$(jq -er '.provenance.klt_reinstall_spec' "$record/lvs.json")
cd "$work" && uvx --from "$klt_install" klt lvs --check diecheck/out/lvs.json
```

Exit 0 is `match`; 3 is `drifted` and names the input that moved.

### What the compare can and cannot see

With the pad cells black boxes, a package terminal reaches the core through
the pad's own pin and the strap, and the compare checks that path. It does
not check the foundry cell's internals: that is the foundry's and the pad
library's own LVS. A well label is not a pin here (`label_layers.well` is
off): with the cells abstracted a tie's body pin has no net on either side.
The sealring and the shuttle marks draw no device under the curated deck
(measured 2026-12-01 on a cut that held them) and are left unabstracted;
the first full-die report is the evidence that holds for the whole die.

## Records

A record is a directory `layout/<stage>/records/<UTC stamp>-<commit>-<label>/`
holding `record.json`, the same record rendered as `record.md`, and the
evidence files it names, each by sha256. Three rules:

- **Written once.** The directory is created exclusively and cannot be
  rewritten. A later run is a new record; nothing edits or deletes an old one.
- **Three statuses.** `pass`, `fail` (the job ran and the check did not pass)
  and `error` (the job did not get far enough to say). A `fail` is recorded
  too: it is evidence.
- **Checked.** `verification/test_layout_toolchain.py` re-hashes every
  committed record's evidence and fails on a changed, missing or unlisted file.

`*.log` is ignored repo-wide; the `.gitignore` lets the logs beside a record
through, as `sim/` does for its corner logs.

**New records carry placeholders, not cloud identifiers** (#321, option (a),
decided 2026-12-05). A record written after that date names the account
number `AWS_ACCOUNT_<n>`, an EC2 instance id `EC2_INSTANCE_<n>` and an AMI id
`EC2_IMAGE_<n>`, numbered by first appearance: the shard's own `run.json`,
`status.json` and `harness.log`, then the stage's evidence as `STAGES` lists
it, then the record's fields. One value is one placeholder in `record.json`,
`record.md` and every copied file, and the manifest hashes the redacted bytes.
An instance or AMI id is known by its shape. The account number is learned
where a file names it as one (the account field of an ARN, an S3 bucket name,
or after the word `account`) and then replaced wherever it stands as a whole
number; no other twelve-digit number is touched and no run of 32 or more
hexadecimal characters is altered, so a cell name's timestamp suffix and
every digest stay as they are. Records committed before that date keep the
original values: a record is append-only evidence, and the decision was to
redact new records, not to rewrite existing ones. The repository does not say
which value a placeholder stood for.

## The GDS

A full-slot GDS is about 178 MB, past git's hard limit, and this repo uses no
LFS. The bytes go to the fleet artifact store and git keeps the name:

```
klt artifact get layout/artifacts.json#<entry name> -o chip_top.gds
klt artifact verify layout/artifacts.json
```

`get` writes only bytes that re-hash to the entry's sha256, and does not
create parent directories. `verify` asks the store for every entry's size and
sha256. `--local` re-hashes files at their entry names under the repo root
instead, so it needs them fetched there first: in a clean checkout no entry
resolves to a file and it exits 1.

`layout/die.json` names the die `main` currently holds, by sha256, with the
build record that produced it and the precheck record that cleared it.

### Layouts over 5 MB (issue #488)

A layout whose raw GDS is larger than 5 MB (5,000,000 bytes) is not committed,
however well it compresses. `layout/stored.py` applies the rule for the five
layouts delivered as gzip streams before it: the three block bundles
(`layout/block/{,v1/,v2/}cryo_char_block.gds.gz`), the populated selection
(`flow/shuttle-stream/populated-selection.gds.gz`) and the core mesh
(`flow/shuttle-stream/selection-power/core-mesh.gds.gz`). Those files stay as
they are. A writer's next revision goes through `stored.deliver`:

- **Up to the limit** the tracked gzip is rewritten, and the record names it
  by its raw and gzip digests, as before.
- **One byte over**, the raw stream goes to the artifact store whole. Git
  gains `<layout>.gds.revisions/<sha256>.artifacts.json`, a one-entry `klt
  artifact` manifest whose `name` is the repository path the raw GDS would
  have had, and `<sha256>.summary.json` beside it: the design revision, the
  tool and PDK pins, the producing command, its checks and the public
  release asset. Both are named by the digest and written once; a tracked
  stream is neither added nor replaced, and nothing is split or put in LFS.

A record names the revision it was made on by digest, and every reader asks
for that digest:

```sh
python3 -m layout.stored path KEY            # a verified copy of the file holding it: the gzip or the fetched GDS
python3 -m layout.stored get KEY OUT.gds     # its raw GDS
python3 -m layout.stored reproduce KEY GDS   # are regenerated bytes that revision (offline)
python3 -m layout.stored check               # the committed revisions and records (offline)
```

`KEY` is one of `block`, `block-v1`, `block-v2`, `selection`,
`power-selection` and `power-mesh`, each a committed record and the field
naming its layout (`RECORDS` in the module). `path` writes to a private
directory and atomically replaces the file named by the full digest only after
verification. A failed fetch prints no path and leaves other replays' inputs
intact. For a Git-held layout it prints a copy with the gzip's own bytes, and
`get` decompresses the bytes it verified, so a tracked file replaced during a
replay cannot reach it.

Each reader requires a revision matching every field its record specifies.

- A **block manifest** says where its GDS is held. An entry with `stored` is
  only ever that stored revision, even beside a tracked gzip of the same
  bytes. An entry naming the gzip needs both its raw and its gzip digest to
  match.
- The **power record** cites the files its replay was given. Its digest is
  the tracked gzip's own, or a stored raw stream's. A gzip that decompresses
  to a stored stream is a different file and does not answer for it.
- The **selection readback** cites the raw GDS and no holder. The stored
  revision answers once one is committed for that digest, and otherwise the
  gzip that decompresses to it.

So a newer stored revision never redirects an older record, and a stale gzip
left beside one is never read in its place.

**Custody.** Where the bytes are needed, a stored revision is accepted only
when a broker-backed `klt artifact verify MANIFEST` exits zero and reports
`ok` for exactly that name, digest and size. `klt artifact get` then fetches
it and the result is hashed again. A report for another entry, a missing or
mismatched object, a broker refusal and a failed or mismatched fetch each
stop the reader. The manifest's shape, `klt artifact verify --local`, the
summary, a regenerated stream and a public download do not establish
custody. A host without `KLT_ARTIFACT_BROKER` (hosted CI) therefore cannot
read a stored revision: the assertions that need its bytes are skipped there,
the checks of every other committed file still run, and `check` and
`reproduce` are what it can run on the layout. `reproduce` compares a
regenerated GDS with the recorded revision by SHA-256 and says so without
claiming custody.

**Public copy.** The change that delivers a stored revision also uploads the
GDS, gzipped, to the `stored-layouts` release under the name the summary
records (`<stem>-<sha256[:12]>.gds.gz`) and links that asset from the
top-level README. `check` fails until the summary states the asset with the
entry's uncompressed SHA-256 and the README links it. The selection preview
workflow renders a stored revision from that asset and fails before
rendering when its uncompressed bytes do not hash to the entry.

```sh
python3 -m layout.stored deliver flow/shuttle-stream/populated-selection.gds.gz /tmp/selection-populated.gds \
    --sha256 <populated_gds_sha256 of the builder's report> \
    --command 'python flow/shuttle-stream/populate_selection.py ...' --check 'the builder read back all 16 plate contacts'
gzip -9n -c /tmp/selection-populated.gds > populated-selection-<sha256[:12]>.gds.gz
gh release upload stored-layouts populated-selection-<sha256[:12]>.gds.gz   # `gh release create stored-layouts` on the first delivery
```

`deliver` reads the produced GDS once for its size, its digest and, up to the
limit, the bytes it compresses. A file replaced after that read cannot bypass
the limit: the tracked gzip holds the bytes measured, and a `put` of other
bytes is refused with the checkout unchanged.

`--sha256` is the digest of the stream the checks were run on. `deliver`
refuses any other stream, and a gzip stream, before it writes anything. The
block builders take the digest from the layout they checked, and refuse pins
read from another GDS. `check` compares each bundle's `pins.json` with the GDS
its manifest names.

`deliver` accepts only the five repository paths above. It normalizes a
leading `./` and rejects parent traversal and symlink redirects. For a
stored revision, use a store-connected worker with all tracked changes
committed. The summary records that commit as the design revision. After
`klt artifact put`, the writer verifies the temporary manifest against the
broker before publishing either file, even when the key already existed.

Delivering the same bytes again preserves the first delivery's provenance.
It succeeds only when the committed pair is complete and the store still
verifies the object. If two deliveries race to publish the same digest,
one publishes both files and the other can retry. All five layouts still
use the Git-held gzip streams. No `stored-layouts` release exists yet.

## Keeping `main` precheck-clean

Every integration repeats four steps and commits what they produce:

```
layout/build.sh submit && layout/build.sh collect GROUP
layout/build.sh record layout/_work/runs/GROUP/s00 --as-die
layout/precheck/run.sh submit --gds layout/_work/runs/GROUP/s00/files/build/out/chip_top.gds --label die
layout/precheck/run.sh collect GROUP && layout/precheck/run.sh record .../s00 --is-die
```

`record --as-die` moves `die.json` to the new GDS and drops its precheck
and die-check records, so between a build and its precheck `main` names a die
that is not cleared. CI fails on exactly that: `npm test` requires the GDS in
`die.json` to have a passing precheck record with the same sha256, and to be
in `artifacts.json`. Do both in one PR.

The die check is the fifth step, and it is required the same way, keyed
like the precheck gate on what `die.json` names and never on whether a
record exists:

```
layout/diecheck/run.sh submit --gds layout/_work/runs/GROUP/files/build/out/chip_top.gds \
    --def routed.def --label die --break ctrl.clk
layout/diecheck/run.sh collect GROUP && layout/diecheck/run.sh record .../s00 --is-die
```

`npm test` requires the GDS in `die.json` to have a passing die-check record
of the same sha256, with a matched compare, a control that mismatched on the
opened pin, the precheck's three deck selections clean, a CUP census that
held under the pin file's deck selections and census pin, and a replayed
report. The gate turns on once
`die.json` names a die-check record or a committed record names the die's
own sha256, and from then on there is no way back to a skipped gate, since
records are append-only. Before the first populated die it skipped and said
so: `main`'s die was the empty template, whose example core has no netlist
source in this repo. The first integration that moved `die.json` to a
populated die landed its record in the same PR.

A populated die that fails its precheck is recorded, not pointed at: its
record is committed with `status: fail` and the findings in its `metrics`
and `flow/` reports, and `die.json` stays on the last clean die until the
findings are fixed and a new precheck passes. That is the state as of
2026-11-30: the five-macro filled die (`cf71b5a8…`, the GDS
`flow/shuttle-stream/README.md` names) is `20261130-212834-3474200-five-macro-integration`,
fail, 418 KLayout DRC errors (V2.3b 216, M2.3 94, M3.3 94, V4.2b 8, M4.2a 6)
and 12 antenna (`ANT.16_ii_ANT.4`), so `die.json` still names the empty
template. The nine-analog-pad frame around it passed on its own
(`20261130-212834-e210793-north-analog`), on the third launch.

On December 3, the full-slot five-macro GDS `aed69119…` passed the pinned wafer.space precheck. All five reported counts were zero, including KLayout DRC, antenna, density, zero-area polygons and Magic DRC. Reading back the submitted GDS gives a 3,932 × 5,122 µm `chip_top` with one 244.42 µm-square controller and one capacitor at each address 452–455. The north-edge switch banks and remaining characterization structures still need integration. Die-level LVS and its broken-net control must also be verified against this exact stream before promotion. PR #250 publishes another candidate (`b7d9956a…`) with its own routing and verification history. [December 3 precheck record](precheck/records/20261204-054224-9da807a-five-macro-integration/record.md) · [December 3 precheck figure](precheck/figures/five-macro-aed69119.png) · [PR #250](https://github.com/2AMLogic/gf180-cryo-char/pull/250)

On December 4, the repaired full-slot five-macro GDS from PR #250 (`b7d9956a6028427a4d05a774179bfd4df812e250bf9fabf51ecbcfc21eeae125`, 169,841,162 bytes, retrievable via the KLT artifact broker from `flow/shuttle-stream/repaired.artifacts.json` in PR #250) passed the official wafer.space precheck at the baseline pins (`precheck 9b4e7dab`, `open_pdks 792ef670`, `id=FFFFFFFF`, `slot=1x1`, `threads=2`, `workers=8`, `cob=false`, Spot group `cryo240-five-macro-precheck-20261204T091039Z`). All five metrics were zero (`klayout__drc_error__count = 0` down from 418 across all 737 KLayout DRC categories, `klayout__antenna_error__count = 0` down from 12, `klayout__density_error__count = 0`, `klayout__zero_area_polygons__count = 0`, and `magic__drc_error__count = 0`), with overall status `pass`. Replaying the build chain from the broker-fetched routed DEF (`06d5ea023e2332a811821b3289b63107fbebbe0284090d91609cf6bc45aa4928`, 2,451,751 bytes; 108 power fingers and 904 via cuts) and configured frame (`eae682f00f45abff127fb1c2fafa6141a230b74d5e0eb133efb1b53ddd904bcc`) reproduced the unfilled stream (`4ed40ed07629f190ba20d074a55e6ed705542640a98634695c5f7bb7967f66fc`, 96,798,482 bytes) and matched the seven-layer GF180D dummy fill readback to the exact prechecked bytes (`b7d9956a…`, 169,841,162 bytes). `layout/die.json` stays on the empty template until #93 completes promotion with die-level LVS on the same bytes. [December 4 precheck record](precheck/records/20261204-101055-8eace96-five-macro-integration/record.md)

On December 5, the full-die check ran on that same repaired five-macro pair (`b7d9956a…` GDS, `06d5ea02…` DEF) under pinned `klt` commit `7ccd868` (Spot group `cryo91-diecheck-five-macro-repaired-20261205T0003Z`, `m7i.4xlarge`, 2,861 s wall, 0 retries, `--break ctrl.clk`, `--budget lvs=900,drc=4500`). Nominal LVS matched with zero errors (545 s, 1,449 instances, 74 terminals, supplies paired); opening `ctrl.clk` produced the expected mismatch (550 s, 3 topology errors, naming `OPEN_CTRL_CLK` vs `vsubs`); and `klt lvs --check` replayed both reports with `status: match`. Native `gf180mcu.drc` (`decks=all`, `open_pdks 792ef670`, KLayout 0.30.12, 1,646 s) cleared all 763 non-`CUP.3` categories — including density, antenna, metal and via checks (418 metal/via and 12 antenna findings down to 0) — leaving only the 696 `CUP.3` Metal5 bond-pad slot-spacing markers in the unmodified foundry `gf180mcu_fd_io` pad cells (which the official wafer.space precheck excludes via `decks=all,-antenna,-density,-cup`). Because no rule is waived here, the record is committed with `status: fail`, and `layout/die.json` and `README.md` Status remain unchanged pending an operator ruling on `CUP.3`. [December 5 die-check record](diecheck/records/20261205-005333-cabbf47-five-macro-repaired/record.md)

On December 5, after the ruling, the die check ran on that same pair as four
deck invocations. The first run (Spot group
`cryo91-diecheck-five-macro-repaired-20261205T0540Z`, `m7i.4xlarge`, 3,185 s
wall, 0 retries) matched, mismatched on the opened `ctrl.clk`, replayed both
reports, found nothing in the three selections with 762 categories asserted
and held the census at the pinned 696 items, 6,438 flat markers and digest;
its summary at `62eaddb` still read klt's `clean_partial` as not clean, so
its record is a `fail` as it ran
([record](diecheck/records/20261205-073810-62eaddb-five-macro-repaired/record.md)).
The run on the commit that fixed the summary is the signoff record
([record](diecheck/records/20261205-073811-f5aba51-five-macro-repaired/record.md),
`status: pass`): Spot group
`cryo91-diecheck-five-macro-repaired-20261205T0631Z`, `m7i.4xlarge`, 3,673 s
wall, 0 retries, `--break ctrl.clk`, `--budget
lvs=900,drc=2400,density=800,antenna=900,cup=400`. The compare matched with
zero errors (647 s; 1,449 instances, 74 terminals, supplies paired); opening
`ctrl.clk` gave three topology errors naming `OPEN_CTRL_CLK` against
`vsubs` (645 s); both replays returned `match`; the selections `drc`,
`density` and `antenna` found nothing with 737, 1 and 24 categories asserted
(1,845 s, 368 s and 38 s); and the CUP deck's 696 `CUP.3` markers passed the
census unchanged against the foundry `gf180mcu_fd_io` GDS of the pinned PDK
(all 932 cells of the pad hierarchy identical on the CUP layers and in their
sub-cells). `layout/die.json` and the README Status stayed as they were
until #93 promoted this die, below.

A die check that fails is recorded the same way, and the gate does not
count it against the die: it keys on `die.json` and on the die's own
sha256, so a `status: fail` die-check record for a GDS that is not the die
is evidence beside the die, not a verdict on it. `record --is-die` refuses
a record that did not pass, so `die.json` cannot name failing evidence.

A pin bump needs a new precheck record in the same PR. `npm test` also
requires the die's precheck record to name the `wafer_space.precheck.commit`
and `wafer_space.pdk.open_pdks_commit` that `toolchain.json` pins: a verdict
belongs to the precheck tree and the PDK it ran, and a moved pin leaves the
GDS, so its sha256, unchanged. Commit the bump first (`submit` runs the
committed tree), fetch the die's GDS, and run the precheck's `submit` and
`record --is-die` on it. The template and `klt` pins are not held to this;
neither can change a verdict already recorded. The same holds for the
`diecheck` block: a die-check record names the census pin and deck
selections it ran under, so a moved one needs a new die-check record. A
bump of the template or precheck commit also needs the two sha literals in
`PinFileTests.test_committed_pins_validate`
(`verification/test_layout_toolchain.py`) updated in the same PR, or that
test fails even when the record is current. This holds for a template-only
bump too, whatever the precheck record says. The literals are deliberate: a
pin moving has to show up as a reviewed change in the test, not only in
`toolchain.json`.

On December 5 the repaired five-macro die was promoted (#93). Its build
record is the fill of the replayed stream `4ed40ed0…`, run on the Spot fleet
as group `cryo93-fill-20261205T090400Z` (`m7i.4xlarge`, 90 s of wall, KLayout
0.30.12, the pinned open_pdks fill deck)
([record](build/records/20261205-092228-18dca38-five-macro-repaired/record.md),
`status: pass`). The job's output, `3ef34468…` (169,841,162 bytes), is not
the prechecked stream's bytes: it carries the same geometry digest
(`sha256:7ba9cde2b6f6790ce2c3a0f841a9add00c07e30d74e55eadbf3567940b1891a0`)
and the same seven fill-cell polygon counts, and differs in the GDS
timestamps and the order the fill polygons are written in. The record names
the stored stream `b7d9956a…` (169,841,162 bytes) as the die and keeps the
job's output beside it. `layout/die.json` names that GDS, the build record,
the December 4 precheck record
(`20261204-101055-8eace96-five-macro-integration`) and the December 5
die-check record (`20261205-073811-f5aba51-five-macro-repaired`);
`layout/artifacts.json` stores it under the build record's name, beside the
template and the nine-pad frame. `npm test` also requires the die to be one
GDS wherever it is named: `die.json`, the build record, its artifact entry,
the precheck record and the die-check record agree on the sha256 and the byte
count. No structure was cut for this die: the controller and the four MIM
specimens all cleared DRC and matched LVS on December 5, before the December
9 freeze.
## The tape-out delivery

Decision 0001's T5 row delivers "precheck-clean GDS, SHA-256 and log by
December 16 to the slot holder" and is verified against "the final tagged
commit". `release.sh` does both from what `die.json` names, and publishes
nothing itself:

```
layout/release.sh check
layout/release.sh stage --tag TAG -o DIR [--gds FILE] [--allow-empty-template]
layout/release.sh verify --at REV DIR
```

- `check` says whether the die `die.json` names may be released. It holds the
  die to what `npm test` holds it, and to what a publication adds: the build
  and precheck records must be intact, of their record schema, and name the
  die's own sha256 and size; the artifact entry must hold those bytes; a
  passing precheck must report zero error counts; and a populated die must
  name a passing die check whose three deck selections are clean and asserted
  and whose CUP census held under the deck selections and census pin
  `toolchain.json` holds now. It refuses the empty template unless
  `--allow-empty-template` is given: releasing the template would publish
  wafer.space's example core as the characterization die, as `die.json`
  named until the five-macro die was promoted on December 5. The die's build
  record is the template build's or a filled stream's
  ([Fill](#fill-the-dummy-fill-of-a-streamed-die-issue-93)).
- `stage` writes the delivery for `HEAD` into a new or empty directory: the
  GDS (from `--gds`, or `klt artifact get` on the entry `die.json` names),
  `chip_top.gds.sha256` in `sha256sum -c` form, one tarball per record
  `die.json` names holding the committed bundle as it stands, and
  `release.json` and `release.md`. It refuses uncommitted `layout/` changes, a
  tag that exists or is `layout-latest` (the rolling preview's), and bytes
  that do not hash to the die. Everything but the GDS is derived from the
  commit and the tag alone, so two stagings of one commit are identical, and
  `stage` ends by running `verify` on what it wrote. It prints the
  `gh release create` that publishes the directory, and the `gh release
  download` and `verify` that read it back. `--draft` on the first is
  prudent, but a draft has no git tag until it is published, so verify a
  draft with `--at <commit>`.
- `verify` takes a staged or downloaded directory and the commit, tag or
  branch it was staged for, re-derives every file from that commit, and
  refuses any file that differs, is missing or is extra. A record tarball is
  compared by its members, so it may be recompressed. If the tag exists, it
  must point at that commit. Run it from a checkout of that commit once
  `release.py` has changed since: the tool re-derives the delivery, so a
  later one refuses what an earlier one wrote.

The tarballs are the tagged commit's bytes, unmodified: a record written
after #321's decision already carries placeholders, and one written before
keeps its values, as [Records](#records) says. `release.json` and
`release.md` are new text. They carry each record's verdicts, options, pins
and tool versions, never its job or image, and a test holds them to that.

## Nine-pad characterization frame

`layout/build.sh submit --north-analog` builds the proposed cryo bond interface on the pinned 1×1 template. Seven north bidirectional pads become analog pads 2–8 in order of original bidirectional indices 39 down to 33. The existing analog pads retain indices 0 and 1. The separate patch changes the 1×1 port counts and north-side placement. The other slots retain their upstream definitions. The smoke design still contains the template core and SRAMs. Specimen integration needs a new populated-die build.

Collect and record this candidate using its own group. Compare the resulting stream with the recorded prechecked template using the physical pad openings. The checker requires the same die outline, all 74 bond openings at identical coordinates and orientations, and exactly seven digital-to-analog substitutions. Precheck the resulting GDS separately.

```sh
uv run --script layout/padframe/check.py /path/to/template/chip_top.gds /path/to/candidate/chip_top.gds
```

The first complete nine-analog-pad diagnostic shell (`chip_top.gds`, 175,351,346 bytes, SHA-256 `eae682f00f45abff127fb1c2fafa6141a230b74d5e0eb133efb1b53ddd904bcc`) has committed evidence across all three stages:

- **Build**: [`layout/build/records/20261129-013754-fea37fc-north-analog/`](build/records/20261129-013754-fea37fc-north-analog/record.md) (`record.json` SHA-256 `a23652c6a67ac1166b51a221b35083eefa3256395ae1cd494ad8ff52d16c5687`, status `pass`).
- **Physical comparison (template vs. configured nine-analog-pad frame)**: [`layout/padframe/records/20261129-fea37fc-north-analog/README.md`](padframe/records/20261129-fea37fc-north-analog/README.md) — verifies all 74 bond openings (`comparison.json`), a 1 nm single-pad displacement fault control (`displaced.json`), and a complete template-to-frame hierarchy check of all 1,140 I/O and filler placements and all 11 cell masters (`io-masters.json`, reference `6a97d4cbd25f4feccf44ed9ac0887d6254208b83050c3e8934672e35d3e8a8a8` vs. configured `eae682f00f45abff127fb1c2fafa6141a230b74d5e0eb133efb1b53ddd904bcc`).
- **Official wafer.space precheck**: [`layout/precheck/records/20261130-212834-e210793-north-analog/`](precheck/records/20261130-212834-e210793-north-analog/record.md) (`record.json` SHA-256 `d83e5dbad6abdc23ae22bd5b8d1ff935b527ffa993875a259c4ec9034a2ad01a`, input `north-analog.gds` SHA-256 `eae682f00f45abff127fb1c2fafa6141a230b74d5e0eb133efb1b53ddd904bcc`, status `pass`, zero KLayout DRC, Magic DRC, antenna, density, and zero-area polygon errors).

`layout/die.json` stayed on the prechecked template until the populated-die integration of December 5 (see Keeping `main` precheck-clean).
