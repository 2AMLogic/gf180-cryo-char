# verification/fixtures

Golden output of `layout.spot <stage> record`, compared byte for byte by
`ShardRecordTests` in `../test_layout_toolchain.py`.

`build-pass.record.{json,md}` and `precheck-pass.record.{json,md}` are what the
writer produced for a synthetic collected shard with `spot.now()` frozen at
`2026-11-26T09:30:00Z`, before issue #38 deduplicated `cmd_record_build` and
`cmd_record_precheck` into `cmd_record` (writer at `aca3e92`). They exist to
prove the refactor changed no record: `record.json` is the sorted dump, and
`record.md` follows the record's key insertion order, so both files pin the
structure, not just the content.

Do not edit these by hand. A record format change is a new schema version and
regenerates them from a writer that is known good, in the same commit. Every
value is deterministic: the shard files are fixed bytes written by the test,
and `klt` is stubbed.

`diecheck-pass.record.{json,md}` and `diecheck-fail.record.{json,md}` are
the same kind of writer output for a die check: schema
`gf180-cryo-char.layout.diecheck-record/2`, whose `drc` block carries the
verdict over the precheck's three deck selections, every deck invocation's
own verdict and the CUP census (issue #91). The failing one is for a
selection that found violations (`status: fail`, 418) with the census
intact: the committed shape of a die check that is recorded, not pointed
at. `CommittedLayoutTests` lays it into a copy of `layout/` to prove the
die-check gate keys on the die, not on record existence (issue #159); its
GDS is the stub, never the die. The census in both is a stub too: its
counts and digest mirror the committed pin's shape and are not the pin.
The four files were regenerated when the record gained the deck stages and
the census; the records committed under `layout/diecheck/records/` before
that date keep schema `/1`.
