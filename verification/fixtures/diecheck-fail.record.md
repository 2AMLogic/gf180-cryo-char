# 20261126-093000-ab12cd3-die

**Status**: fail

## Created (UTC)

- "2026-11-26T09:30:00+00:00"

## Repo commit

- "ab12cd3000000000000000000000000000000000"

## Pins

- **gds_sha256**: b29e915aa3a5e93cc7feea0a2418f26af54d0290d533868f9c738e50151b153d
- **abstract_cells**: ["cryo_char_ctrl"]
- **unlabelled**: ["sealring"]
- **terminals**: 74

## Source tarball SHA-256

- "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"

## Job

- **group**: g
- **shard**: s00
- **state**: done
- **ok**: true
- **exit_code**: 0
- **failure_reason**: null
- **wall_seconds**: 6533
- **instance_type**: m6i.4xlarge
- **image_id**: ami-08688417b66e0c74d
- **retry_count**: 0
- **started_at**: 2026-11-26T09:20:01Z
- **outputs**:
  - **found**: ["diecheck/out"]
  - **missing**: []

## Input

- **gds**:
  - **name**: die.gds
  - **sha256**: b29e915aa3a5e93cc7feea0a2418f26af54d0290d533868f9c738e50151b153d
  - **bytes**: 24
- **def**:
  - **name**: die.def
  - **sha256**: d6a59dd3fbbfff3dd8acfdaa65b443e0043af0551cb508fe6718e72543ef75f6
  - **bytes**: 22

## Options

- **drc**:
  - **decks**: all
  - **variant**: gf180mcuD
  - **workers**: 8
- **netlist**:
  - **label_layers**:
    - **well**: null

## Check

- **exit_code**: 0
- **open_exit_code**: 0
- **status**: match
- **layout_scope**: repo

## Lvs

- **status**: match
- **exit_code**: 0
- **mismatch_count**: 0
- **error_count**: 0
- **category_error_counts**: {}
- **counts**:
  - **nets**:
    - **layout**: 300
    - **reference**: 300
    - **matched**: 300
  - **devices**:
    - **layout**: 0
    - **reference**: 0
    - **matched**: 0
  - **pins**:
    - **layout**: 74
    - **reference**: 74
    - **matched**: 1200
- **abstracted_cells**:
  - cell: cryo_char_ctrl, instance_count: 1, pin_count: 114, resolution_source: in_cell_labels, lef_path: None
- **provenance**:
  - **klt_version**: 0.9.2
  - **klayout_version**: 0.30.12
  - **deck**: gf180mcu
  - **deck_content_hash**: sha256:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc
  - **pdk**: null

## Open control

- **break**: ctrl.clk
- **exit_code**: 3
- **status**: mismatch
- **mismatch_count**: 1
- **category_error_counts**:
  - **net.merged**: 1
- **opened_net_entries**:
  - category: net.merged, severity: error, net: {'layout': None, 'reference': 'OPEN_CTRL_CLK'}

## Drc

- **status**: violations
- **exit_code**: 3
- **engine**: klayout
- **violation_count**: 418
- **rule_counts**:
  - **CUP.3**: 318
  - **DM3.3**: 58
  - **DM5.3**: 42
- **provenance**:
  - **klt_version**: 0.9.2
  - **klayout_version**: 0.30.12
  - **deck**: gf180mcu.drc
  - **deck_content_hash**: sha256:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc
  - **pdk**: open_pdks 0000000000000000000000000000000000000000

## Wall seconds

- **klt lvs**: 1800
- **klt drc**: 2700

## Image

- **profile**: heavy
- **schema**: eda-batch-image/1

## Evidence

- [{"path": "chip_top.spice", "sha256": "0d1a378f47af988a3d12097389fa922495321df80ce8be5fb699d7ea0f3b86d4", "bytes": 23}, {"path": "console.log", "sha256": "ca82404bdbfae6d68f0c72c965d3048baa60a6d6d650bf48cfdea87683f58d96", "bytes": 17}, {"path": "diecheck.json", "sha256": "687dfafa995a29b99fd3d92b04e903b62d045d440ff1857071bc137ba913e6a5", "bytes": 2768}, {"path": "drc.json", "sha256": "96fbd994d917b7a943b2c5eddeafad309f56800b62faee4d2ea8b8a6f71bb095", "bytes": 55}, {"path": "harness.log", "sha256": "060ef7ef8ff4aca6f37f6e9628af19e2a9eadc31edb07ff5179ef13651c2627c", "bytes": 17}, {"path": "lvs-open.json", "sha256": "a0f1cbf620350b77196f35dbb1ad953de0fb99dc5020c0a945ec018f844db81e", "bytes": 27}, {"path": "lvs.json", "sha256": "8d0c4f6fd5b3a368d407fb8581e753864fd4abd502920c4ff2ae6a084f89ba87", "bytes": 47}, {"path": "phases.txt", "sha256": "2db0e4dbc9340c9b9848adbb2bd685b59fbbb9210db6f9692f7abda11b3629bf", "bytes": 21}, {"path": "pins.json", "sha256": "8bf2b3da795fc5a2fcf2268911af008214e9ae71e1a740d3649e9f7ff09476c0", "bytes": 51}, {"path": "run.json", "sha256": "aab7623b33274c5e89604f9c9edddb9f38fc8f35f6edc372b14afe6b1288e7ff", "bytes": 259}, {"path": "status.json", "sha256": "c3ffd9b6eca3d7a0b44da0aee4bb9115147f28e38ec73ae5c038fdd1b63480f8", "bytes": 48}, {"path": "tools.json", "sha256": "3aa043589e182ac53901ee643899be6eab3c7f19a93db6ca8806370fad2391f9", "bytes": 32}]
