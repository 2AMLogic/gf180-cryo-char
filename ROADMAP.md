# Roadmap

gf180-cryo-char is a device-characterization test chip on the open gf180mcuD
PDK: a port of the SKY130 MPW-5 NIST/Michigan test tile, with every structure
regenerated from NIST's published spec so the two chips can be compared
structure by structure ([README](README.md)). Its deliverable is
`cryo_char_block`, a pad-free block of single transistors, ring oscillators and
passive structures with on-chip selection, integrated into the shared
wafer.space Run 3 die ([Decision 0004](spec/0004-run3-block-cuts.md#scope)).
With the block delivered, the work it is driving toward is evidence: closing
the remaining T1 signoff items in the
[signoff report](signoff/block-manifest.signoff.json) and, once silicon
exists, measurements that can be set against the NIST dataset.

Status as of 2026-12-21, `main` @ `ba49ef6`. This file orders the work. It is
not the evidence: the record lives in [`spec/`](spec/README.md) (decisions and
the structure map), [`signoff/`](signoff/block-manifest.signoff.json),
[`layout/`](layout/README.md) and [`design/evidence-index.md`](design/evidence-index.md).
`WORK_PLAN.md` is a generated snapshot of the tracker, not direction.

## Where it stands

Done and recorded on `main`:

- **The block is delivered.** `cryo_char_block` v2 is 3,048 × 1,700 µm with 45
  macros, 386 active selection codes and no cut codes
  ([v2 manifest](layout/block/v2/manifest.json)). Its block check records zero
  DRC, density and antenna violations and an LVS match on all 28 boundary pins
  ([layout/block/README.md](layout/block/README.md)).
- **Slot A GDS was uploaded before the December 16 deadline.** The local
  tape-out issue #4 closed on December 13. Release A.5 (December 15)
  contains block v2.2, the final shared-die GDS, its checksum and the precheck log.
  The operator confirmed the upload and closed the release tracker as completed.
  [Release contents](https://github.com/2AMLogic/gf180-ws-run3/releases/tag/A.5) ·
  [Block revision](README.md#layout) ·
  [Upload confirmation](https://github.com/2AMLogic/gf180-ws-run3/issues/72#issuecomment-7900627991)
- **The shared die drives `RO_READ`.** In A.5 the select register's
  `ro_read_o` drives `i_cryo_char.RO_READ` through a buffer. The integration
  issue closed as completed on December 8.
  [A.5 register output](https://github.com/2AMLogic/gf180-ws-run3/blob/A.5/src/chip_core.sv#L124) ·
  [Buffer and block input](https://github.com/2AMLogic/gf180-ws-run3/blob/A.5/src/chip_core.sv#L195-L235) ·
  [Integration issue](https://github.com/2AMLogic/gf180-ws-run3/issues/8#issuecomment-7527171610)
- **Design stage is `layout-DRC-LVS-clean`** ([README §Status](README.md#status)).
- **Decisions 0001–0004, 0007 and the perimeter-MIM placement are ratified**
  ([spec/README.md](spec/README.md)).

Not done:

- **T1 signoff is 10 of 22.** Digital items 1, 2, 3, 4, 7, 9, 10, 11 and
  analog items 9, 10 are met. Both partitions still need corner verification
  (5), Monte Carlo (6) and a characterization report (8). Analog also needs
  design sources (1), layout (2), DRC clean (3), LVS (4), post-layout
  verification (7) and power delivery (11). Digital item 7 covers the
  [routed controller at two corners](flow/readout/README.md#post-layout-verification-t1-digital-item-7)
  with partial SDF annotation. Digital DRC clean is a curated-deck verdict on the
  controller macro, with
  [stated limits](flow/readout/README.md#drc-claim-and-its-limits-t1-digital-item-3).
  Every unmet item is graded `no_evidence`
  ([signoff report](signoff/block-manifest.signoff.json)).
- **Decisions 0005 and 0006 are still `Status: proposed`.**
- **Decision 0001's T3 selection and T4 measurement-error rows are open**
  ([Decision 0004](spec/0004-run3-block-cuts.md)): the routed-block
  disconnection check and the qualified measurement ranges of
  [selection-readout.md](spec/selection-readout.md).
- **No silicon.** [`measurements/`](measurements/README.md) is empty until
  tape-out.

## Now

- **#90** (`loom:important`): the analog selection path and its loading
  evidence. Its open PR #223 records the whole-tree selection loading against
  the readout budget and is held on #307.
- **#388**, PR #393 (approved): remove the private klt DRC, extract and
  rule-category copies in `layout/selection`.
- **#228**, PR #386: consolidate the LVS match and pin-correspondence checks
  into `layout/klt.py`.

## Next

- **#173**: consolidate the pinned fill constants across the generators.
- **Oscillator receiver mode.** The delivered v2 contract marks `RO_READ`
  as `bound`. The DEF connects all eight ring clocks to the controller,
  the ring supply and return to the switch banks, and the controller output
  to `RO_OUT`. [v2 contract](layout/block/v2/contract.json#L21) ·
  [Ring nets](layout/block/v2/cryo_char_block.def#L1566-L1575) ·
  [Output pin](layout/block/v2/cryo_char_block.def#L1404)

  Decision 0005 is still proposed. Ratification and end-to-end verification
  of the selected ring's divided frequency at `RO_OUT` remain open. The
  receiver-mode issue closed as not planned. [Decision 0005](spec/0005-oscillator-receiver-mode.md) ·
  [Issue #257](https://github.com/2AMLogic/gf180-cryo-char/issues/257)

## Later

- **Silicon measurements**, recorded under `measurements/` and keyed by NIST
  structure ID so they compare one-to-one with the NIST dataset
  ([design/evidence-index.md](design/evidence-index.md)).
- **Packaging, bring-up board and test firmware.** These wait on silicon
  ([README](README.md)).
- **The tier award request** on the gap-to-T1 tracker #3.

## Blocked and waiting

- **#307**, and PR #223 behind it: the full routed loading sweep (420
  deterministic and 2,816 mismatch cases) needs a worker that can submit and
  collect the batch runs.
- **PR #386** carries `loom:changes-requested` and `loom:blocked`.
- **#401**: the two carrier Kelvin replay drivers cannot run end to end; half
  of the fix waits on PR #386.
- **#322**: enabling Dependabot security updates is an operator action.
- **#225**: a test-module split, held as a proposal.
- **#3**: stays `loom:blocked` until the tier award is requested there.

## Not planned

From the [README](README.md) and [CLAUDE.md](CLAUDE.md):

- **Copied layout.** Structures are regenerated from NIST's spec, never traced,
  flattened or converted from the SKY130 GDS.
- **Cryogenic qualification.** The repo targets room-temperature models;
  cryogenic behaviour is for whoever measures the silicon.
- **A second padring or a standalone stream.** The shared die owns the pads,
  the full precheck and stream delivery (Decision 0004).
- **Redesign beyond the port.** Port what the structure map lists; a structure
  with no gf180 counterpart is recorded as dropped, never invented (#90).
- **Relaxing the ratified spec or waiving a rule** to make a result pass.
- **Widening the oscillator VRO window or reintroducing V2B** (#81).

## Open direction questions

1. The README's hard date (GDS by 2026-12-16) has passed and #4 is closed. Should we close the twelve unmet T1 items before silicon or hold at `layout-DRC-LVS-clean` until measurements exist?
2. Decision 0006 (mask the five array banks in v1) is still `Status: proposed`, while the delivered v2 block restores those banks with no cut codes. Should 0006 be ratified as a record of v1, withdrawn, or superseded?
3. Decision 0004 ratifies cutting MIM specimens 454 and 455, and the README says v2 restores both perimeter MIM capacitors. Does 0004 need a superseding record, and are its two T3 cut-code tests still required?
4. With the oscillator wiring delivered in v2, should we ratify Decision 0005 and verify divided-frequency readout at `RO_OUT` end to end for Run 3? If so, which issue should track that work now that #257 is closed?
5. Is the full routed loading sweep of #307 still wanted now that the block is delivered, and if so which worker runs it?
