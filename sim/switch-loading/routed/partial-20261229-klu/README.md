# Routed campaign with the KLU settings, 2026-12-29 (issue #307)

Not a campaign record: the deterministic grid is complete, the mismatch
campaign is not, and `--record` writes nothing while any unit is errored.

- Producing commit of the submitted inputs: `84c0dd9`.
- Client: klayout-tools 0.10.0.
- `<kind>-shardNN-<job id>.report.json.gz`: the fleet's report for that shard,
  as returned. `NN` is the shard index in the original submission order.
- `../partial-20261229/` holds results of the earlier inputs. Do not mix them
  with these.

## Coverage at 14:29 UTC

| Kind | Shards | Units with a fleet result | Passed | Errored | Total units |
|---|---|---|---|---|---|
| deterministic | 6 of 6 | 420 | 418 | 2 | 420 |
| mismatch | 6 of 38 | 448 | 447 | 1 | 2,816 |

Errored units (all `ac` step, killed at the 45 s limit, typical instrument
voltages 0 V, `Vfar=3.3 V`):

| Kind | Corner | Temperature | Bank / member | Sample |
|---|---|---|---|---|
| deterministic | `ff` | -40 C | 27 / 4 | |
| deterministic | `ss` | 125 C | 28 / 8 | |
| mismatch | `ff` | 125 C | 6 / 0 | `mc92` |

`abstol` is 1e-14 in these requests, above the 5 fA DC design target, so DC
readings near that target are not resolved by this run.

## Collecting the rest

32 mismatch shards remain. No submitter was left running.
`tree-montecarlo.batch-shards.json` is the live map at the time of stopping.

The deterministic grid needs no further jobs. In the `issue-307` worktree on
`loom-crew-9`, the member state under `../.klt/sim/` should let
`measure_tree.py --routed --record --resume` reuse it (not tested). A fresh worktree has no
such state: there, resume `tree-montecarlo.request.json` alone with `klt sim`,
because the two-request script would submit the deterministic grid again. That
single-request route has not been run.
