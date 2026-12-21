# 20261208-044844-61248c9-cryo-char-block-v2

**Status**: pass

## Created (UTC)

- "2026-12-08T04:48:44+00:00"

## Repo commit

- "61248c923a30a2c763c41f5ff762d8119f606aa4"

## Pins

- **abstract_cells**: ["cryo_char_ctrl", "dut_area_diode_bank", "dut_array_nnative", "dut_array_nthick", "dut_array_nthin", "dut_array_pthick", "dut_array_pthin", "dut_isofet_bank", "dut_meander_via_bank", "dut_moscap_bank", "dut_pres_bank", "dut_ro_bank", "mim_452", "mim_453", "mim_454", "mim_455", "sw_bank_00", "sw_bank_01", "sw_bank_02", "sw_bank_03", "sw_bank_04", "sw_bank_05", "sw_bank_06", "sw_bank_07", "sw_bank_08", "sw_bank_09", "sw_bank_15", "sw_bank_16", "sw_bank_17", "sw_bank_18", "sw_bank_19", "sw_bank_20", "sw_bank_21", "sw_bank_22", "sw_bank_23", "sw_bank_24", "sw_bank_25", "sw_bank_26", "sw_bank_27", "sw_bank_28", "sw_bank_29", "sw_bank_30", "sw_bank_31", "sw_bank_60", "sw_bank_62"]
- **boundary**: 28
- **gds_sha256**: 70d17752657bea61b32c6af3cc4f86d02393a25109c4d9876e38fd1de93ae453
- **joined**:
  - **dut_area_diode_bank**: [["F1_445", "F1_450", "VSS"]]
  - **dut_meander_via_bank**: [["F1_465", "F2_465", "S1_465", "S2_465"], ["F1_466", "F2_466", "S1_466", "S2_466"], ["F1_467", "F2_467", "S1_467", "S2_467"], ["F1_468", "F2_468", "S1_468", "S2_468"], ["F1_471", "F2_471", "S1_471", "S2_471"], ["F1_472", "F2_472", "S1_472", "S2_472"], ["F1_473", "F2_473", "S1_473", "S2_473"], ["F1_474", "F2_474", "S1_474", "S2_474"], ["F1_478", "F2_478", "S1_478", "S2_478"], ["F1_479", "F2_479", "S1_479", "S2_479"], ["F1_480", "F2_480", "S1_480", "S2_480"], ["F1_481", "F2_481", "S1_481", "S2_481"]]
  - **sw_bank_31**: [["F1_511", "S1_511"], ["F2_511", "S2_511"]]
- **terminals**: 0
- **top**: cryo_char_block
- **unlabelled**: ["COMP_FILL", "METAL1_FILL", "METAL2_FILL", "METAL3_FILL", "METAL4_FILL", "METAL5_FILL", "POLY2_FILL"]

## Source tarball SHA-256

- "2b0cde8e8227b2144fb025da4d591383293c6e2d6802f25cc36ceefeea65fff6"

## Job

- **group**: cryo4-blockcheck-20261208T041903Z
- **shard**: s00
- **state**: done
- **ok**: true
- **exit_code**: 0
- **failure_reason**: null
- **wall_seconds**: 1672
- **instance_type**: m6i.4xlarge
- **image_id**: EC2_IMAGE_1
- **retry_count**: 0
- **started_at**: 2026-12-08T04:19:57Z
- **outputs**:
  - **found**: ["diecheck/out"]
  - **missing**: []

## Input

- **def**:
  - **bytes**: 136427
  - **name**: cryo-char-block-v2.def
  - **sha256**: 10026bc46a38b4bd200fc1ca1bdd2eba96771cb4ecab42fcf5aaf439029fb9e3
- **fill**:
  - **fill**:
    - **COMP_FILL**:
      - **gds_layer**: 22/4
      - **polygons**: 64669
    - **METAL1_FILL**:
      - **gds_layer**: 34/4
      - **polygons**: 37033
    - **METAL2_FILL**:
      - **gds_layer**: 36/4
      - **polygons**: 37328
    - **METAL3_FILL**:
      - **gds_layer**: 42/4
      - **polygons**: 34163
    - **METAL4_FILL**:
      - **gds_layer**: 46/4
      - **polygons**: 10642
    - **METAL5_FILL**:
      - **gds_layer**: 81/4
      - **polygons**: 6641
    - **POLY2_FILL**:
      - **gds_layer**: 30/4
      - **polygons**: 54228
  - **sha256**:
    - **filled**: 70d17752657bea61b32c6af3cc4f86d02393a25109c4d9876e38fd1de93ae453
    - **unfilled**: c0bfeca7afbb8aa75130408e4b0bc5985cb396f22a8eb7400e17af561f906d0b
- **gds**:
  - **bytes**: 45250028
  - **name**: filled.gds
  - **sha256**: 70d17752657bea61b32c6af3cc4f86d02393a25109c4d9876e38fd1de93ae453
- **unfilled**:
  - **bytes**: 6023491
  - **name**: cryo-char-block-v2.gz
  - **sha256**: c0bfeca7afbb8aa75130408e4b0bc5985cb396f22a8eb7400e17af561f906d0b

## Top

- "cryo_char_block"

## Gds

- **bytes**: 45250028
- **name**: filled.gds
- **sha256**: 70d17752657bea61b32c6af3cc4f86d02393a25109c4d9876e38fd1de93ae453

## Options

- **budget**:
  - **antenna**: 0
  - **cup**: 0
  - **density**: 0
  - **drc**: 0
  - **lvs**: 0
- **drc**:
  - **decks**:
    - **antenna**: antenna
    - **cup**: cup
    - **density**: density
    - **drc**: all,-antenna,-density,-cup
  - **variant**: gf180mcuD
  - **workers**: 8
- **netlist**:
  - **label_layers**:
    - **well**: null

## Check

- **exit_code**: 0
- **layout_scope**: repo
- **open_exit_code**: 0
- **status**: match

## Lvs

- **abstracted_cells**:
  - cell: cryo_char_ctrl, instance_count: 1, lef_path: None, pin_count: 196, resolution_source: in_cell_labels
  - cell: dut_area_diode_bank, instance_count: 1, lef_path: None, pin_count: 9, resolution_source: in_cell_labels
  - cell: dut_array_nnative, instance_count: 1, lef_path: None, pin_count: 121, resolution_source: in_cell_labels
  - cell: dut_array_nthick, instance_count: 1, lef_path: None, pin_count: 169, resolution_source: in_cell_labels
  - cell: dut_array_nthin, instance_count: 1, lef_path: None, pin_count: 241, resolution_source: in_cell_labels
  - cell: dut_array_pthick, instance_count: 1, lef_path: None, pin_count: 224, resolution_source: in_cell_labels
  - cell: dut_array_pthin, instance_count: 1, lef_path: None, pin_count: 288, resolution_source: in_cell_labels
  - cell: dut_isofet_bank, instance_count: 1, lef_path: None, pin_count: 66, resolution_source: in_cell_labels
  - cell: dut_meander_via_bank, instance_count: 1, lef_path: None, pin_count: 48, resolution_source: in_cell_labels
  - cell: dut_moscap_bank, instance_count: 1, lef_path: None, pin_count: 45, resolution_source: in_cell_labels
  - cell: dut_pres_bank, instance_count: 1, lef_path: None, pin_count: 65, resolution_source: in_cell_labels
  - cell: dut_ro_bank, instance_count: 1, lef_path: None, pin_count: 22, resolution_source: in_cell_labels
  - cell: mim_452, instance_count: 1, lef_path: None, pin_count: 2, resolution_source: in_cell_labels
  - cell: mim_453, instance_count: 1, lef_path: None, pin_count: 2, resolution_source: in_cell_labels
  - cell: mim_454, instance_count: 1, lef_path: None, pin_count: 2, resolution_source: in_cell_labels
  - cell: mim_455, instance_count: 1, lef_path: None, pin_count: 2, resolution_source: in_cell_labels
  - cell: sw_bank_00, instance_count: 1, lef_path: None, pin_count: 91, resolution_source: in_cell_labels
  - cell: sw_bank_01, instance_count: 1, lef_path: None, pin_count: 96, resolution_source: in_cell_labels
  - cell: sw_bank_02, instance_count: 1, lef_path: None, pin_count: 96, resolution_source: in_cell_labels
  - cell: sw_bank_03, instance_count: 1, lef_path: None, pin_count: 96, resolution_source: in_cell_labels
  - cell: sw_bank_04, instance_count: 1, lef_path: None, pin_count: 96, resolution_source: in_cell_labels
  - cell: sw_bank_05, instance_count: 1, lef_path: None, pin_count: 115, resolution_source: in_cell_labels
  - cell: sw_bank_06, instance_count: 1, lef_path: None, pin_count: 116, resolution_source: in_cell_labels
  - cell: sw_bank_07, instance_count: 1, lef_path: None, pin_count: 116, resolution_source: in_cell_labels
  - cell: sw_bank_08, instance_count: 1, lef_path: None, pin_count: 116, resolution_source: in_cell_labels
  - cell: sw_bank_09, instance_count: 1, lef_path: None, pin_count: 74, resolution_source: in_cell_labels
  - cell: sw_bank_15, instance_count: 1, lef_path: None, pin_count: 51, resolution_source: in_cell_labels
  - cell: sw_bank_16, instance_count: 1, lef_path: None, pin_count: 96, resolution_source: in_cell_labels
  - cell: sw_bank_17, instance_count: 1, lef_path: None, pin_count: 96, resolution_source: in_cell_labels
  - cell: sw_bank_18, instance_count: 1, lef_path: None, pin_count: 96, resolution_source: in_cell_labels
  - cell: sw_bank_19, instance_count: 1, lef_path: None, pin_count: 115, resolution_source: in_cell_labels
  - cell: sw_bank_20, instance_count: 1, lef_path: None, pin_count: 116, resolution_source: in_cell_labels
  - cell: sw_bank_21, instance_count: 1, lef_path: None, pin_count: 116, resolution_source: in_cell_labels
  - cell: sw_bank_22, instance_count: 1, lef_path: None, pin_count: 109, resolution_source: in_cell_labels
  - cell: sw_bank_23, instance_count: 1, lef_path: None, pin_count: 96, resolution_source: in_cell_labels
  - cell: sw_bank_24, instance_count: 1, lef_path: None, pin_count: 96, resolution_source: in_cell_labels
  - cell: sw_bank_25, instance_count: 1, lef_path: None, pin_count: 115, resolution_source: in_cell_labels
  - cell: sw_bank_26, instance_count: 1, lef_path: None, pin_count: 71, resolution_source: in_cell_labels
  - cell: sw_bank_27, instance_count: 1, lef_path: None, pin_count: 63, resolution_source: in_cell_labels
  - cell: sw_bank_28, instance_count: 1, lef_path: None, pin_count: 84, resolution_source: in_cell_labels
  - cell: sw_bank_29, instance_count: 1, lef_path: None, pin_count: 72, resolution_source: in_cell_labels
  - cell: sw_bank_30, instance_count: 1, lef_path: None, pin_count: 40, resolution_source: in_cell_labels
  - cell: sw_bank_31, instance_count: 1, lef_path: None, pin_count: 24, resolution_source: in_cell_labels
  - cell: sw_bank_60, instance_count: 1, lef_path: None, pin_count: 60, resolution_source: in_cell_labels
  - cell: sw_bank_62, instance_count: 1, lef_path: None, pin_count: 28, resolution_source: in_cell_labels
- **budget_s**: 0
- **category_error_counts**: {}
- **counts**:
  - **devices**:
    - **layout**: 0
    - **matched**: 0
    - **reference**: 0
  - **nets**:
    - **layout**: 1654
    - **matched**: 5712
    - **reference**: 1654
  - **pins**:
    - **layout**: 28
    - **matched**: 4086
    - **reference**: 28
- **error_count**: 0
- **exit_code**: 0
- **mismatch_count**: 4
- **provenance**:
  - **deck**: gf180mcu
  - **deck_content_hash**: sha256:13628653b42748402964e8139c25b46ffb576da5a8b3d81ecd02d475331fc2c5
  - **klayout_version**: 0.30.14
  - **klt_version**: 0.9.3.dev6665+g7ccd86879437
  - **pdk**: null
- **status**: match

## Open control

- **break**: ctrl.clk
- **category_error_counts**:
  - **hints.rejected**: 1
  - **net.unmatched**: 1
  - **topology**: 1
- **exit_code**: 3
- **mismatch_count**: 7
- **opened_net_entries**:
  - category: net.unmatched, circuit: None, description: reference net has no layout counterpart, details: None, device: None, instance: None, net: {'layout': None, 'layout_id': None, 'reference': 'OPEN_CTRL_CLK', 'reference_id': 4214}, property: None, severity: error, side: reference, subcircuit: None
- **status**: mismatch

## Drc

- **categories**: 762
- **cup_census**:
  - **pass**: null
  - **skipped**: a pad-free block has no pad cells to census
- **decks**:
  - **antenna**: antenna
  - **cup**: cup
  - **density**: density
  - **drc**: all,-antenna,-density,-cup
- **engine**: klayout
- **exit_code**: 0
- **provenance**:
  - **deck**: gf180mcu.drc
  - **deck_content_hash**: sha256:e7c7d2597890cfcb4cf0e5312f5652051a119fb3e1cc1772a6e5c04594bc65d8
  - **klayout_version**: 0.30.12
  - **klt_version**: 0.9.3.dev6665+g7ccd86879437
  - **pdk**: open_pdks 792ef67037d74c8c51811eab3ce23cf793491296
- **rule_counts**: {}
- **stages**:
  - asserted: True, budget_s: 0, categories: 737, clean: True, decks: all,-antenna,-density,-cup, engine: klayout, exit_code: 0, omitted_decks: 15, provenance: {'deck': 'gf180mcu.drc', 'deck_content_hash': 'sha256:e7c7d2597890cfcb4cf0e5312f5652051a119fb3e1cc1772a6e5c04594bc65d8', 'klayout_version': '0.30.12', 'klt_version': '0.9.3.dev6665+g7ccd86879437', 'pdk': 'open_pdks 792ef67037d74c8c51811eab3ce23cf793491296'}, report: drc.json, rule_counts: {}, selected_decks: 162, stage: drc, status: clean_partial, violation_count: 0
  - asserted: True, budget_s: 0, categories: 1, clean: True, decks: density, engine: klayout, exit_code: 0, omitted_decks: 176, provenance: {'deck': 'gf180mcu.drc', 'deck_content_hash': 'sha256:e7c7d2597890cfcb4cf0e5312f5652051a119fb3e1cc1772a6e5c04594bc65d8', 'klayout_version': '0.30.12', 'klt_version': '0.9.3.dev6665+g7ccd86879437', 'pdk': 'open_pdks 792ef67037d74c8c51811eab3ce23cf793491296'}, report: drc-density.json, rule_counts: {}, selected_decks: 1, stage: density, status: clean_partial, violation_count: 0
  - asserted: True, budget_s: 0, categories: 24, clean: True, decks: antenna, engine: klayout, exit_code: 0, omitted_decks: 164, provenance: {'deck': 'gf180mcu.drc', 'deck_content_hash': 'sha256:e7c7d2597890cfcb4cf0e5312f5652051a119fb3e1cc1772a6e5c04594bc65d8', 'klayout_version': '0.30.12', 'klt_version': '0.9.3.dev6665+g7ccd86879437', 'pdk': 'open_pdks 792ef67037d74c8c51811eab3ce23cf793491296'}, report: drc-antenna.json, rule_counts: {}, selected_decks: 13, stage: antenna, status: clean_partial, violation_count: 0
- **status**: clean
- **violation_count**: 0

## Wall seconds

- **check the PDK revision**: 0
- **fetch the PDK (open_pdks 792ef67037d74c8c51811eab3ce23cf793491296)**: 76
- **fill: move the fill cells into the block**: 2
- **fill: readback**: 1
- **fill: the pinned GF180D dummy fill with eight worker threads**: 6
- **fill: wrap the block for the deck**: 0
- **install nix 2.28.4**: 14
- **install the pinned klt (git+https://github.com/2AMLogic/klayout-tools@7ccd868794371c038f08a74a40a7c06de809e774)**: 29
- **installed klt git commit 7ccd868794371c038f08a74a40a7c06de809e774**: 0
- **klt drc (antenna): /var/tmp/eda-job-cryo4-blockcheck-20261208T041903Z-s00/src/layout/vendor/precheck/gf180mcu/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc (decks=antenna), in the flake's dev shell for its klayout**: 13
- **klt drc (density): /var/tmp/eda-job-cryo4-blockcheck-20261208T041903Z-s00/src/layout/vendor/precheck/gf180mcu/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc (decks=density), in the flake's dev shell for its klayout**: 19
- **klt drc (drc): /var/tmp/eda-job-cryo4-blockcheck-20261208T041903Z-s00/src/layout/vendor/precheck/gf180mcu/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc (decks=all,-antenna,-density,-cup), in the flake's dev shell for its klayout**: 125
- **klt lvs (budget 0s)**: 20
- **klt lvs --check on both reports**: 1
- **klt lvs: open control (budget 0s)**: 21
- **netlist: open control ctrl.clk**: 0
- **netlist: pins**: 1341
- **netlist: reference**: 0
- **record the toolchain**: 3
- **summary: lvs exit 0, open control exit 3, decks exit 0/0/0/-2, check exits 0/0**: 0

## Image

- **base_ami**: EC2_IMAGE_2
- **built_at**: 2026-11-11T19:14:18Z
- **issue**: 2am-3632
- **pin_digest**: 82dfbbbf638f934eb74099e1faff5eeca4de66352daf4cf2f89229e9f18d829f
- **profile**: heavy
- **schema**: eda-batch-image/1
- **security**:
  - **awscli_botocore**: 1.43.62 /opt/aws-cli/lib/python3.12/site-packages/awscli/botocore/__init__.py
  - **awscli_certifi**: 2026.10.19
  - **awscli_pyvenv_cfg**: include-system-site-packages=false
  - **bundles**:
    - **awscli_botocore**:
      - **certs**: 120
      - **path**: /opt/aws-cli/lib/python3.12/site-packages/certifi/cacert.pem
      - **sha256**: 50f79f98dac192b20dbf73f35c56f0b0c557ab267ff5199d1117cc1180b70785
    - **eda_venv**:
      - **certs**: 120
      - **path**: /opt/eda/venv/lib/python3.12/site-packages/certifi/cacert.pem
      - **sha256**: 50f79f98dac192b20dbf73f35c56f0b0c557ab267ff5199d1117cc1180b70785
    - **system**:
      - **certs**: 120
      - **path**: /etc/ssl/certs/ca-certificates.crt
      - **sha256**: e05a523d99de77c6b1f2c7b7c3af502c8378f29e6e8484358ec55f96b0972ad6
    - **system_python**:
      - **certs**: 120
      - **path**: /etc/ssl/certs/ca-certificates.crt
      - **sha256**: e05a523d99de77c6b1f2c7b7c3af502c8378f29e6e8484358ec55f96b0972ad6
  - **ca_certificates**: 20260816ubuntu0.24.04.2
  - **distrusted_root**: emSign ECC Root CA - G3|AAA Certificate Services
  - **eda_certifi**: 2026.10.19
  - **libnss3**: 2:3.98-1ubuntu0.3
- **source_commit**: 1329fd0b9
- **tools**:
  - **awscli**: 1.46.3
  - **klt**: 0.9.0
  - **klt_build**: 0.9.0
  - **openroad**: 26Q4-1310-g98c6045c72
  - **orfs_commit**: 7bf5a814e47c54ec6c64692b464d398184d99891
  - **sby**: v0.70
  - **tool_bytes**: 4209819730
  - **yosys**: 0.68
  - **z3**: 4.8.12-3.1build1

## Evidence

- [{"path": "blockcheck.json", "sha256": "cba2e207d5a3397003eac4fd129428c8104b686f61565ac39e6de5f1dc210bcf", "bytes": 21530}, {"path": "console.log", "sha256": "edfd71a03e036303e6dc98abc610cf06205c53f2b1ee9175e48ee5d830e3b0e8", "bytes": 1917299}, {"path": "cryo_char_block.open.spice", "sha256": "801ad55a1fbc802d40cc7a55382b994b06865ee828b598c5bf655e09e0d5da26", "bytes": 68991}, {"path": "cryo_char_block.spice", "sha256": "4c0dece9b2a5b1c496f6ba92c9778d6591b2931bc7ec0859acf6c55bbeded84f", "bytes": 68980}, {"path": "drc-antenna.categories.txt", "sha256": "3ee7ec105239e0e759cf2eee45612cb67df64502253ac4cc7cd7b5c5f522c402", "bytes": 401}, {"path": "drc-antenna.json", "sha256": "39dc024931cbc132b583a635efb071aab5416962137e82f8cdd7961d93264a73", "bytes": 46188}, {"path": "drc-density.categories.txt", "sha256": "abdb994c6ffc1dbb0ce634d8d95d298ada0596006a5ff1f3195716208c33defb", "bytes": 7}, {"path": "drc-density.json", "sha256": "f39d0028264b270cf95b7a03c6cd34af19f15619a917b6884c0fb619a5b23159", "bytes": 41530}, {"path": "drc.categories.txt", "sha256": "a80dad6d997c92895584a65a4af04c8864a828780844ecc4df22ce2ec41c03e2", "bytes": 6922}, {"path": "drc.json", "sha256": "e93f594b6e15cd014cec8f37f64879b9d60afac94b3e6119949271f1034955de", "bytes": 121186}, {"path": "fill-readback.json", "sha256": "2fa9bfce487e3f0c2af95628bcd4b2dc0232e1a1499a36686d17502a7af05528", "bytes": 752}, {"path": "fill.sha256", "sha256": "0f8a9f4d3b29a4b520baf27d2d135687bc97451a042bf9b038861537a3fc5f05", "bytes": 317}, {"path": "harness.log", "sha256": "05f824c5878721b02e3aa87823e76c65930cb43035ffe5ea188afdf6456afcbc", "bytes": 4203}, {"path": "lvs-open.check.json", "sha256": "43c4e450ceb7eeeba9f4cf2981884cbf1e6f244b04710e672d9cf875d98b172b", "bytes": 894}, {"path": "lvs-open.json", "sha256": "df954911ac4bc859e766fd9f806a76aaa539c98eff467265edd3af9ffc19f38b", "bytes": 815630}, {"path": "lvs-open.req.json", "sha256": "b2b242268fc17fa14f2d90de0c27c354eefc0402cb18584af302933956ba2e69", "bytes": 1444}, {"path": "lvs.check.json", "sha256": "be0ac720ad02ce5045ef7554a9976b3fb1cfe99e529712c7d15f6e8b392d0c3a", "bytes": 889}, {"path": "lvs.json", "sha256": "ee42783814b81bdb1944571b72e71aa4ddc6ed5a8c28a1d3f63f0abc5fd5848b", "bytes": 813605}, {"path": "lvs.req.json", "sha256": "fba32f8a9511b7bb8d7f061a0c5c86f5f110579387a3f9bd63cdc817e933acfe", "bytes": 1439}, {"path": "phases.txt", "sha256": "d8894c159a6124ef52d2faf1f6536fad9fd50780fbc008751f7b6b94f58a613a", "bytes": 1997}, {"path": "pins.json", "sha256": "c134949af09b8670ccad07f5a1cb36f907535487a8f6530eee388bd8fca533a8", "bytes": 77050}, {"path": "run.json", "sha256": "7c380e243861c3b1bca10cdde8f987add0aa8429c215a3e64965702dd0437efb", "bytes": 622}, {"path": "status.json", "sha256": "8067b25e522fd2e70a847c0c9bc4e6edff47c12205afbaa7cdf2e1a09a9123dd", "bytes": 543}, {"path": "tools.json", "sha256": "bac59f9462caf1cf38d5290b235ff28496be76d2afefebe601c3369f1a7902f3", "bytes": 739}]
