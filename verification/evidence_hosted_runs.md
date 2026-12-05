# Hosted Evidence runs

Observations of `.github/workflows/evidence.yml` on GitHub Actions, recorded
for issue #304 after PR #303 landed the housekeeping gate and the concurrency
block. `verification/test_evidence_gate.py` runs the gate's shell against
temporary Git histories; the concurrency block only behaves on GitHub, so the
rows below were read from the Actions Jobs API on 2026-12-04, the run tables
at 21:40Z and the cancellation rows at 21:50Z. Times are UTC. Job time is
`started_at` to `completed_at` of the `check` job. Run time is `created_at` to
`updated_at` of the run.

## Housekeeping-only pull request heads

In each run `actions/checkout` and `Check for housekeeping-only changes`
succeeded, and `actions/setup-python`, the `apt-get install`, the `pip install`
and `npm run check:ci` were `skipped`.

| Run | PR | Head | Files in the diff | `check` job | Job time | Run time |
| --- | --- | --- | --- | --- | --- | --- |
| [47334853311](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47334853311) | #305 | `2de7d719` | `WORK_LOG.md` | [145047509425](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47334853311/job/145047509425) | 6 s (12:30:24 to 12:30:30) | 9 s |
| [47343135230](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47343135230) | #306 | `0358523d` | `WORK_LOG.md`, `WORK_PLAN.md` | [145075851481](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47343135230/job/145075851481) | 6 s (13:22:36 to 13:22:42) | 10 s |
| [47379541049](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47379541049) | #310 | `3bbcc552` | `WORK_LOG.md`, `WORK_PLAN.md` | [145203595245](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47379541049/job/145203595245) | 6 s (16:45:36 to 16:45:42) | 9 s |

A full run over the same period, on a pull request head or on `main`, kept
its `check` job for 98 s to 259 s.

## Pushes to `main`

Every push to `main` since `bb038cf0` reached `check` and ran the full chain:
`actions/setup-python`, the `apt-get install`, the `pip install` and
`npm run check:ci` each report `success`. `Check for housekeeping-only changes`
is `skipped` on `push` by its `if:` condition. The gap is from the end of the
previous run to the start of this one.

| Run | Merge commit | Merged PR | `check` job | Job time | Gap |
| --- | --- | --- | --- | --- | --- |
| [47332880386](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47332880386) | `bb038cf0` | #303 | [145040744915](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47332880386/job/145040744915) | 162 s | |
| [47337651682](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47337651682) | `8db3437d` | #305 | [145057033726](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47337651682/job/145057033726) | 140 s | 28.0 min |
| [47341598218](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47341598218) | `2891712b` | #231 | [145070581409](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47341598218/job/145070581409) | 98 s | 22.5 min |
| [47344328150](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47344328150) | `8256887d` | #306 | [145079982146](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47344328150/job/145079982146) | 123 s | 15.1 min |
| [47348939473](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47348939473) | `a703bd1d` | #285 | [145095950691](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47348939473/job/145095950691) | 117 s | 25.8 min |
| [47353628015](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47353628015) | `e9b1f4b6` | #215 | [145112262965](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47353628015/job/145112262965) | 171 s | 24.9 min |
| [47379473739](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47379473739) | `1f163771` | #309 | [145203367125](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47379473739/job/145203367125) | 167 s | 137.7 min |
| [47381135884](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47381135884) | `28255b15` | #310 | [145209256979](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47381135884/job/145209256979) | 259 s | 6.2 min |
| [47387754556](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47387754556) | `75145321` | #311 | [145232572854](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47387754556/job/145232572854) | 140 s | 31.9 min |
| [47407533173](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47407533173) | `ee6dd368` | #256 | [145301974489](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47407533173/job/145301974489) | 175 s | 109.0 min |
| [47430459779](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47430459779) | `3046a929` | #260 | [145382060164](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47430459779/job/145382060164) | 139 s | 132.8 min |

No two of these runs overlapped. The closest pair, 47379473739 and
47381135884, is 6.2 min apart and the longest job is 4.3 min, so this table
does not show two concurrency groups active at once.

## Successive heads of one pull request

The gap is from the end of the earlier run to the start of the later one.

| Branch | Earlier run | Later run | Gap |
| --- | --- | --- | --- |
| `feature/issue-90` | [47352523839](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47352523839) | [47357420969](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47357420969) | 24.8 min |
| `chore/repo-hygiene-2026-12-04` | [47380449970](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47380449970) | [47385811313](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47385811313) | 26.5 min |
| `layout/place-device-banks` | [47397339526](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47397339526) | [47403548825](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47403548825) | 32.5 min |
| `layout/restore-complete-carrier` | [47407679978](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47407679978) | [47425999543](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47425999543) | 105.1 min |
| `layout/staged-carrier-routing` | [47415878485](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47415878485) | [47419588053](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47419588053) | 18.6 min |
| `layout/staged-carrier-routing` | [47419588053](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47419588053) | [47430066982](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47430066982) | 60.0 min |

No later head arrived while its predecessor was still active. At 21:40Z,
before the pull request described under "Cancellation on a second head",
`gh run list --workflow=evidence.yml --status cancelled` returned no runs.

## Concurrency groups

The workflow declares one group expression for both triggers:

```yaml
concurrency:
  group: ${{ github.workflow }}-${{ github.event_name }}-${{ github.event.pull_request.number || github.run_id }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}
```

| Event | `github.event_name` | Last group segment | `cancel-in-progress` |
| --- | --- | --- | --- |
| `pull_request` | `pull_request` | the pull request number | `true` |
| `push` to `main` | `push` | `github.run_id` | `false` |

Successive heads of one pull request share `Evidence-pull_request-<number>`.
With `cancel-in-progress` enabled, a newer run can cancel an active predecessor,
as observed on PR #314 below.

For each of the eleven `main` runs above, the GitHub Actions endpoint
`GET /repos/{owner}/{repo}/actions/runs/{run_id}/concurrency_groups` returned
`"concurrency_groups": []`. The workflow expression gives each push a distinct
`Evidence-push-<run_id>` group. Those groups allow concurrent execution.
The closest pair of recorded runs had a 375 s gap. Issue #304 still needs
timestamps showing three hosted `main` runs active at the same time, with all
three `check` jobs completing the full Evidence chain.

## Cancellation on a second head

Observed on PR #314, the pull request that carries this record. Its second
head was pushed on purpose while the first head's run was active, because no
other pull request had received a second head inside that window.

| Head | Run | Run created | `check` job | Outcome |
| --- | --- | --- | --- | --- |
| `531e00a0` | [47431954388](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47431954388) | 21:47:07 | [145387245788](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47431954388/job/145387245788) | `cancelled`; job 21:47:10 to 21:47:47 |
| `642a958b` | [47432019642](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47432019642) | 21:47:32 | [145387608545](https://github.com/2AMLogic/gf180-cryo-char/actions/runs/47432019642/job/145387608545) | `success`; job 21:47:49 to 21:50:03 |

The first run completed `actions/checkout`, the gate and the three install
steps and started `npm run check:ci` at 21:47:27. The second head's run was
created at 21:47:32, 25 s after the first. The first run's `npm run check:ci`
was cancelled at 21:47:45 and its job ended at 21:47:47. The second run's job
started at 21:47:49 and ran the full chain. The concurrency-groups endpoint
returned `Evidence-pull_request-314` for the replacement run. The cancelled
job's annotation names the same group and says a higher-priority request was
waiting. [Replacement run's groups](https://api.github.com/repos/2AMLogic/gf180-cryo-char/actions/runs/47432019642/concurrency_groups)
· [Cancelled job annotations](https://api.github.com/repos/2AMLogic/gf180-cryo-char/check-runs/145387245788/annotations)
