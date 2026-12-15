# 20261215-012300-a403b5e-cryo-char-block-a5

**Status**: pass

## Created (UTC)

- "2026-12-15T01:23:00+00:00"

## Repo commit

- "a403b5e8f5e1605bdd042c313514a06c10ce937c"

## Pins

- **abstract_cells**: ["cryo_char_ctrl", "dut_area_diode_bank", "dut_array_nnative", "dut_array_nthick", "dut_array_nthin", "dut_array_pthick", "dut_array_pthin", "dut_isofet_bank", "dut_meander_via_bank", "dut_moscap_bank", "dut_pres_bank", "dut_ro_bank", "gf180mcu_fd_sc_mcu7t5v0__filltie", "gf180mcu_fd_sc_mcu7t5v0__inv_1", "mim_452", "mim_453", "sw_bank_00", "sw_bank_01", "sw_bank_02", "sw_bank_03", "sw_bank_04", "sw_bank_05", "sw_bank_06", "sw_bank_07", "sw_bank_08", "sw_bank_09", "sw_bank_15", "sw_bank_16", "sw_bank_17", "sw_bank_18", "sw_bank_19", "sw_bank_20", "sw_bank_21", "sw_bank_22", "sw_bank_23", "sw_bank_24", "sw_bank_25", "sw_bank_26", "sw_bank_27", "sw_bank_28", "sw_bank_29", "sw_bank_30", "sw_bank_31", "sw_bank_60", "sw_bank_62"]
- **boundary**: 28
- **gds_sha256**: f29df24078ded497ac802e96af137de95d9b54ddef2c55c6013aae97870f09f0
- **joined**:
  - **dut_area_diode_bank**: [["F1_445", "F1_450", "VSS"]]
  - **dut_meander_via_bank**: [["F1_465", "F2_465", "S1_465", "S2_465"], ["F1_466", "F2_466", "S1_466", "S2_466"], ["F1_467", "F2_467", "S1_467", "S2_467"], ["F1_468", "F2_468", "S1_468", "S2_468"], ["F1_471", "F2_471", "S1_471", "S2_471"], ["F1_472", "F2_472", "S1_472", "S2_472"], ["F1_473", "F2_473", "S1_473", "S2_473"], ["F1_474", "F2_474", "S1_474", "S2_474"], ["F1_478", "F2_478", "S1_478", "S2_478"], ["F1_479", "F2_479", "S1_479", "S2_479"], ["F1_480", "F2_480", "S1_480", "S2_480"], ["F1_481", "F2_481", "S1_481", "S2_481"]]
  - **sw_bank_31**: [["F1_511", "S1_511"], ["F2_511", "S2_511"]]
- **terminals**: 0
- **top**: cryo_char_block
- **unlabelled**: ["COMP_FILL", "METAL1_FILL", "METAL2_FILL", "METAL3_FILL", "METAL4_FILL", "METAL5_FILL", "POLY2_FILL"]

## Source tarball SHA-256

- "9fed7e273cad16ad3a5644e8d55ec95c76e660a4c055b89998003d336872a809"

## Job

- **group**: cryo4-blockcheck-20261214T173500Z
- **shard**: s00
- **state**: done
- **ok**: true
- **exit_code**: 0
- **failure_reason**: null
- **wall_seconds**: 215
- **instance_type**: m7i.4xlarge
- **image_id**: EC2_IMAGE_1
- **retry_count**: 0
- **started_at**: 2026-12-14T17:36:07Z
- **outputs**:
  - **found**: ["diecheck/out"]
  - **missing**: []

## Input

- **def**:
  - **bytes**: 9549
  - **name**: cryo-char-block-v1-a5.def
  - **sha256**: 0e8aec3fed6da80333236160dafc9c71933bf4a2df85813ee938227d11db05d1
- **fill**:
  - **fill**:
    - **COMP_FILL**:
      - **gds_layer**: 22/4
      - **polygons**: 28093
    - **METAL1_FILL**:
      - **gds_layer**: 34/4
      - **polygons**: 172509
    - **METAL2_FILL**:
      - **gds_layer**: 36/4
      - **polygons**: 174924
    - **METAL3_FILL**:
      - **gds_layer**: 42/4
      - **polygons**: 175377
    - **METAL4_FILL**:
      - **gds_layer**: 46/4
      - **polygons**: 158182
    - **METAL5_FILL**:
      - **gds_layer**: 81/4
      - **polygons**: 98895
    - **POLY2_FILL**:
      - **gds_layer**: 30/4
      - **polygons**: 26657
  - **sha256**:
    - **filled**: f29df24078ded497ac802e96af137de95d9b54ddef2c55c6013aae97870f09f0
    - **unfilled**: 16a59864e69381984544c34835dc2f9b80fd3382118eb1f1f94ef2f70bda0409
- **gds**:
  - **bytes**: 66363928
  - **name**: filled.gds
  - **sha256**: f29df24078ded497ac802e96af137de95d9b54ddef2c55c6013aae97870f09f0
- **unfilled**:
  - **bytes**: 2264974
  - **name**: cryo-char-block-v1-a5.gz
  - **sha256**: 16a59864e69381984544c34835dc2f9b80fd3382118eb1f1f94ef2f70bda0409

## Top

- "cryo_char_block"

## Gds

- **bytes**: 66363928
- **name**: filled.gds
- **sha256**: f29df24078ded497ac802e96af137de95d9b54ddef2c55c6013aae97870f09f0
- **artifact**:
  - **sha256**: f29df24078ded497ac802e96af137de95d9b54ddef2c55c6013aae97870f09f0
  - **size**: 66363928
  - **kind**: evidence
  - **producer**:
    - **tool**: KLayout 0.30.12
    - **version**: 0.10.5.dev11+g063bcc9306c2
    - **loom.repo**: 2AMLogic/gf180-cryo-char
    - **commit**: 57f2a13f0dffdf488e9fd3550121fdeb6ec43d23
  - **uri**: artifact:evidence/2AMLogic__gf180-cryo-char/f2/f29df24078ded497ac802e96af137de95d9b54ddef2c55c6013aae97870f09f0
  - **name**: block/20261215-012300-a403b5e-cryo-char-block-a5/cryo_char_block.gds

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
  - cell: cryo_char_ctrl, instance_count: 1, lef_path: None, pin_count: 194, resolution_source: in_cell_labels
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
  - cell: gf180mcu_fd_sc_mcu7t5v0__filltie, instance_count: 1, lef_path: None, pin_count: 2, resolution_source: in_cell_labels
  - cell: gf180mcu_fd_sc_mcu7t5v0__inv_1, instance_count: 1, lef_path: None, pin_count: 4, resolution_source: in_cell_labels
  - cell: mim_452, instance_count: 1, lef_path: None, pin_count: 2, resolution_source: in_cell_labels
  - cell: mim_453, instance_count: 1, lef_path: None, pin_count: 2, resolution_source: in_cell_labels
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
    - **layout**: 4023
    - **matched**: 8081
    - **reference**: 4023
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
  - category: net.unmatched, circuit: None, description: reference net has no layout counterpart, details: None, device: None, instance: None, net: {'layout': None, 'layout_id': None, 'reference': 'OPEN_CTRL_CLK', 'reference_id': 4216}, property: None, severity: error, side: reference, subcircuit: None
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
- **fetch the PDK (open_pdks 792ef67037d74c8c51811eab3ce23cf793491296)**: 67
- **fill: move the fill cells into the block**: 2
- **fill: readback**: 1
- **fill: the pinned GF180D dummy fill with eight worker threads**: 5
- **fill: wrap the block for the deck**: 0
- **install nix 2.28.4**: 11
- **install the pinned klt (git+https://github.com/2AMLogic/klayout-tools@7ccd868794371c038f08a74a40a7c06de809e774)**: 27
- **installed klt git commit 7ccd868794371c038f08a74a40a7c06de809e774**: 1
- **klt drc (antenna): /var/tmp/eda-job-cryo4-blockcheck-20261214T173500Z-s00/src/layout/vendor/precheck/gf180mcu/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc (decks=antenna), in the flake's dev shell for its klayout**: 10
- **klt drc (density): /var/tmp/eda-job-cryo4-blockcheck-20261214T173500Z-s00/src/layout/vendor/precheck/gf180mcu/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc (decks=density), in the flake's dev shell for its klayout**: 16
- **klt drc (drc): /var/tmp/eda-job-cryo4-blockcheck-20261214T173500Z-s00/src/layout/vendor/precheck/gf180mcu/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc (decks=all,-antenna,-density,-cup), in the flake's dev shell for its klayout**: 41
- **klt lvs (budget 0s)**: 8
- **klt lvs --check on both reports**: 1
- **klt lvs: open control (budget 0s)**: 8
- **netlist: open control ctrl.clk**: 0
- **netlist: pins**: 11
- **netlist: reference**: 1
- **record the toolchain**: 3
- **summary: lvs exit 0, open control exit 3, decks exit 0/0/0/-2, check exits 0/0**: 1

## Image

- **base_ami**: EC2_IMAGE_2
- **built_at**: 2026-12-11T21:03:51Z
- **heavy_bytes**: 9759530831
- **issue**: 2am-3632
- **openems**:
  - **apt**: cmake=3.28.3-1build7 git=1:2.43.0-1ubuntu7.5 pkg-config=1.8.1-2build1 python3-dev=3.12.3-0ubuntu2.1 cython3=3.0.8-1ubuntu3 libhdf5-dev=1.10.10+repack-3.1ubuntu4 libvtk9-dev=9.1.0+really9.1.0+dfsg2-7.1build3 libboost-all-dev=1.83.0.1ubuntu2 libcgal-dev=5.6-1build3 libtinyxml-dev=2.6.2-6.1 bison=2:3.8.2+dfsg-1ubuntu0.24.04.1 flex=2.6.4-8.2build1 libreadline-dev=8.2-4build1
  - **consumer**: 2AMLogic/sg13g2-sat-rx@0f2d5aa540721bad773e45d2b2bd7f7a8c4186c7
  - **openems_project_commit**: ea3c012c688c9110973b2fdbf77b7b8aa09a099b
- **pdk**:
  - **bytes**: 2847000239
  - **gf180mcu_open_pdks**: f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7
  - **ihp_bytes**: 772208661
  - **ihp_open_pdk**: 0.3.0
  - **root_default**: /opt/pdk
  - **sky130_open_pdks**: f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7
  - **variants**: sky130A gf180mcuD ihp-sg13g2
- **pin_digest**: 47c3d107a417beff27327346a3d85ae7d7d046ddde2a7e4672d0ab9e36259b18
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
      - **certs**: 112
      - **path**: /etc/ssl/certs/ca-certificates.crt
      - **sha256**: eef5c97caf4410d2ea59dd3ea34b80502950bedb765d58bf3a173772b90dca32
    - **system_python**:
      - **certs**: 112
      - **path**: /etc/ssl/certs/ca-certificates.crt
      - **sha256**: eef5c97caf4410d2ea59dd3ea34b80502950bedb765d58bf3a173772b90dca32
  - **ca_certificates**: 20261130ubuntu0.24.04.1
  - **distrusted_root**: emSign ECC Root CA - G3|AAA Certificate Services
  - **eda_certifi**: 2026.10.19
  - **libnss3**: 2:3.98-1ubuntu0.3
- **source_commit**: a51a75451510dc36d5b47db2fed95371984da6ed
- **tools**:
  - **awscli**: 1.46.3
  - **klayout**: 0.30.12-1
  - **klt**: 0.10.0
  - **klt_build**: 0.10.0
  - **magic**: 8.3.683
  - **magic_bytes**: 11144270
  - **netgen**: 1.5.133-1.2
  - **openems_prereq_bytes**: 2688036864
  - **openroad**: 26Q4-1310-g98c6045c72
  - **orfs_commit**: 7bf5a814e47c54ec6c64692b464d398184d99891
  - **python3_tk**: 3.12.3-0ubuntu1
  - **python3_tk_bytes**: 2506752
  - **sby**: v0.70
  - **tool_bytes**: 4209819730
  - **verification_apt_bytes**: 1022976
  - **yosys**: 0.68
  - **z3**: 4.8.12-3.1build1

## Evidence

- [{"path": "blockcheck.json", "sha256": "f33abe2d99f8a8fa77d313ef76d65d3968db24a03044e123d767537a45a1d46c", "bytes": 22890}, {"path": "console.log", "sha256": "567411ea408e466ff2f3f49f1235f12bb55905d7eb73d6abb3a3a0a5d10fe88a", "bytes": 2574922}, {"path": "cryo_char_block.open.spice", "sha256": "c5d874f5f2987244f7d3cd324958c2b9178e5f9aa607f605990e1da8bf7710c1", "bytes": 56422}, {"path": "cryo_char_block.spice", "sha256": "df450a263a85435e8cf0f487a5e8624c44ce22a91706ec77cfbd3ae134ab6192", "bytes": 56411}, {"path": "drc-antenna.categories.txt", "sha256": "3ee7ec105239e0e759cf2eee45612cb67df64502253ac4cc7cd7b5c5f522c402", "bytes": 401}, {"path": "drc-antenna.json", "sha256": "389904a4b1fdaa0c296442c006ab1f7b10308f9e2acae754fbedcf1e5707ddb6", "bytes": 46182}, {"path": "drc-density.categories.txt", "sha256": "abdb994c6ffc1dbb0ce634d8d95d298ada0596006a5ff1f3195716208c33defb", "bytes": 7}, {"path": "drc-density.json", "sha256": "7f524fbb5ae16ec091e4a23f38ca0c357c33a210aba5651f414c65416a686216", "bytes": 41520}, {"path": "drc.categories.txt", "sha256": "a80dad6d997c92895584a65a4af04c8864a828780844ecc4df22ce2ec41c03e2", "bytes": 6922}, {"path": "drc.json", "sha256": "9101ffc874accc8092bd2079113ca4b7be98321c0819cc1231404ab0519a2092", "bytes": 121216}, {"path": "fill-readback.json", "sha256": "cd191707dcdf00639cfa8bfa2a54052d90b87b5978d4d16f2effdd1bc7cac998", "bytes": 757}, {"path": "fill.sha256", "sha256": "cfd0a6ad61c04b96115e5f87b22e72ae4eb781d3b832e1201b652ecfc94b3857", "bytes": 320}, {"path": "harness.log", "sha256": "73dd493953cdc384f5140039466c04a372636388f4d3118799fea24884463f2f", "bytes": 4100}, {"path": "lvs-open.check.json", "sha256": "3b29aea4aa40c75f7c7b6adc8ee4e1bb127418a7a9644552bbe7c132db4a9500", "bytes": 894}, {"path": "lvs-open.json", "sha256": "1477df097abbf11634c82b2e791a50e9b7f28bd58a8a640eb6ebd8042818806b", "bytes": 1144432}, {"path": "lvs-open.req.json", "sha256": "e57254c358bbe8eaa3499cc59ed1351bd8fa9e378f629e2dbe0f6e60486854ca", "bytes": 1492}, {"path": "lvs.check.json", "sha256": "592a67ef711321295672a2af1b97bbbba78244c2e9c1f4df8ff576b09aa3337d", "bytes": 889}, {"path": "lvs.json", "sha256": "5673b264fc71351dc8dceb835a7bcccd28dc2af1e7307255803aa024fa9fd396", "bytes": 1142407}, {"path": "lvs.req.json", "sha256": "34d8936e9307e2a0fd2eb1c1f1e5375c90ce799c0f36ecc1c3eb382baeb356b8", "bytes": 1487}, {"path": "phases.txt", "sha256": "f6bf784729f5b0588ad6b3085584e8a3a70c136fb7994d57b81e57ad93f48e29", "bytes": 1997}, {"path": "pins.json", "sha256": "87a11d8690576a6cff8c555c3a78e36af5d0d6cfd130220402cfd3ec42d31ba5", "bytes": 77028}, {"path": "run.json", "sha256": "7f607eb41a28c9bbc5f14ffed9adf2953cd3bee0fcd7b6f790234bbe6dd5dfc3", "bytes": 802}, {"path": "status.json", "sha256": "3e9eca015c8ee50318fffc02af6c234c950ab56b5d28961f8a71d62a820a556b", "bytes": 536}, {"path": "tools.json", "sha256": "bac59f9462caf1cf38d5290b235ff28496be76d2afefebe601c3369f1a7902f3", "bytes": 739}]
