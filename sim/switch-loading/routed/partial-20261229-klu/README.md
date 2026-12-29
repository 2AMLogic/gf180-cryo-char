# Partial routed campaign with the KLU settings, 2026-12-29 (issue #307)

Not a campaign record. It is a snapshot taken while the submitter was still
running; the last comment on issue #307 gives the counts.

- Producing commit of the submitted inputs: `84c0dd9`.
- Client: klayout-tools 0.10.0. 6 deterministic shards (420 units) and 38
  mismatch shards (2,816 units).
- `<kind>-shardNN-<job id>.report.json.gz`: the fleet's report for that shard,
  as returned.
- `tree-*.batch-shards.json`: the client's shard maps at the snapshot.
- `../partial-20261229/` holds results of the earlier inputs. Do not mix them
  with these.

## Collecting

The submitter ran detached on `loom-crew-10`
(`measure_tree.py --routed --record --jobs 2`), in the `issue-307` worktree,
with its log and live shard maps under `sim/switch-loading/routed/.klt/`.
While it is alive, do not start a second one. Afterwards, use the live maps
there, or copy these to `../.klt/sim/tree-<kind>/batch-shards.json`, and pass
`--record --resume`. Resume through the script has not been run.

`--record` writes no record while any unit is errored, so keep the raw member
reports.
