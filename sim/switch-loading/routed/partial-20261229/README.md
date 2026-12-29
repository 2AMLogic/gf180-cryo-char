# Partial routed campaign, 2026-12-29 (issue #307)

Not a campaign record. Five of the 23 deterministic shards ran (95 of 420
units): 76 passed and 19 errored on the 180 s per-unit timeout. No mismatch
shard ran (0 of 2,816 units).

- Producing commit of the submitted inputs: `2584aeb` (bench and requests are
  unchanged from `8df18f8`).
- Client: klayout-tools 0.10.0. Runner image: `ami-001472b34c8e75632`.
- `shardNN-<job id>.report.json.gz`: the fleet's report for that deterministic
  shard, as returned.
- `tree-*.batch-shards.json`: the client's shard maps when it was stopped. To
  continue, copy each to `../.klt/sim/tree-<kind>/batch-shards.json` and pass
  `--resume`. Shards 2 to 4 finished as failed jobs, so resuming may submit
  them again.
- The other shards were not running: the fleet refused them
  `batch_no_capacity` (shared vCPU budget) or they were never reached.
