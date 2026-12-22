# Work Plan

Backlog snapshot from current GitHub label state, maintained by the Guide role.

The body below is a snapshot of GitHub label state as of the last merged docs-maintenance PR — it may lag live labels until the next one merges. The `_Generated:` stamp at the top of the generated region dates the snapshot; `git log -1 -- WORK_PLAN.md` finds the merge that wrote it.

<!-- Maintained automatically by the Guide triage agent. Manual edits are fine but may be overwritten. -->

<!-- guide:plan-body:start -->
_Generated: 2026-12-22T13:21:05Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#466**: Bump Repo Skills 0.29.20 -> 0.29.29 *(held: champion merge-risk hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

_None._

## Important

`loom:important`; taken before unlabelled work.

- **#90**: Lay out the analog selection switches and route the force/sense buses to the nine analog pads
- **#307**: Route the full metal RC loading sweep for PR #223 to a Spot-enabled worker *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

- **#90**: Lay out the analog selection switches and route the force/sense buses to the nine analog pads — open PR #223 (held)

## In Progress

Issues currently being built (`loom:building`).

- **#457**: spec/0005 still calls the shared-die ro_read_o route open after A.5 wired it
- **#460**: Deduplicate four near-identical routing helpers shared by block build_v1.py and build_v2.py

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#461**: refactor(block): share four routing helpers between block builders *(held)*

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#466**: Bump Repo Skills 0.29.20 -> 0.29.29 *(held: champion merge-risk hold)*

## Proposed

Issues carrying `loom:curated`.

- **#90**: Lay out the analog selection switches and route the force/sense buses to the nine analog pads *(curated)*
- **#173**: Consolidate FILL_SHA256 / FILL_SOURCE / pinned_fill across the generators *(curated)*
- **#457**: spec/0005 still calls the shared-die ro_read_o route open after A.5 wired it *(curated)*

## Proposed (Architect / Hermit)

- **#225**: Split layout.spot shard-recording tests out of verification/test_layout_toolchain.py *(hermit)* *(held)*
- **#468**: Share the archived carrier route replay setup across three verification modules *(hermit)*

## Epics

_None._

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 1 |
| Very important | 0 |
| Important | 2 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 2 |
| Held, no other bucket | 3 |
| PRs awaiting review | 1 |
| Approved PRs awaiting merge | 1 |
| Curated | 3 |
| Architect / Hermit proposals | 2 |
| Active epics | 0 |
<!-- guide:plan-body:end -->
