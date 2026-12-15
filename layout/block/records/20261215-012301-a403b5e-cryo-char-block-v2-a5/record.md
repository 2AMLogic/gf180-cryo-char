# 20261215-012301-a403b5e-cryo-char-block-v2-a5

**Status**: pass

## Created (UTC)

- "2026-12-15T01:23:01+00:00"

## Repo commit

- "a403b5e8f5e1605bdd042c313514a06c10ce937c"

## Pins

- **abstract_cells**: ["cryo_char_ctrl", "dut_area_diode_bank", "dut_array_nnative", "dut_array_nthick", "dut_array_nthin", "dut_array_pthick", "dut_array_pthin", "dut_isofet_bank", "dut_meander_via_bank", "dut_moscap_bank", "dut_pres_bank", "dut_ro_bank", "mim_452", "mim_453", "mim_454", "mim_455", "sw_bank_00", "sw_bank_01", "sw_bank_02", "sw_bank_03", "sw_bank_04", "sw_bank_05", "sw_bank_06", "sw_bank_07", "sw_bank_08", "sw_bank_09", "sw_bank_15", "sw_bank_16", "sw_bank_17", "sw_bank_18", "sw_bank_19", "sw_bank_20", "sw_bank_21", "sw_bank_22", "sw_bank_23", "sw_bank_24", "sw_bank_25", "sw_bank_26", "sw_bank_27", "sw_bank_28", "sw_bank_29", "sw_bank_30", "sw_bank_31", "sw_bank_60", "sw_bank_62"]
- **boundary**: 28
- **gds_sha256**: 472d9476c66a54fc88e4b19db6efd15dfdd6e22157a4a7a1b65b097808920181
- **joined**:
  - **dut_area_diode_bank**: [["F1_445", "F1_450", "VSS"]]
  - **dut_meander_via_bank**: [["F1_465", "F2_465", "S1_465", "S2_465"], ["F1_466", "F2_466", "S1_466", "S2_466"], ["F1_467", "F2_467", "S1_467", "S2_467"], ["F1_468", "F2_468", "S1_468", "S2_468"], ["F1_471", "F2_471", "S1_471", "S2_471"], ["F1_472", "F2_472", "S1_472", "S2_472"], ["F1_473", "F2_473", "S1_473", "S2_473"], ["F1_474", "F2_474", "S1_474", "S2_474"], ["F1_478", "F2_478", "S1_478", "S2_478"], ["F1_479", "F2_479", "S1_479", "S2_479"], ["F1_480", "F2_480", "S1_480", "S2_480"], ["F1_481", "F2_481", "S1_481", "S2_481"]]
  - **sw_bank_31**: [["F1_511", "S1_511"], ["F2_511", "S2_511"]]
- **terminals**: 0
- **top**: cryo_char_block
- **unlabelled**: ["COMP_FILL", "METAL1_FILL", "METAL2_FILL", "METAL3_FILL", "METAL4_FILL", "METAL5_FILL", "POLY2_FILL"]

## Source tarball SHA-256

- "b4114630c952f00d04bdf3b54eb44883f96effaef488c45d096d7fde4eb1f931"

## Job

- **group**: cryo4-blockcheck-20261214T173524Z
- **shard**: s00
- **state**: done
- **ok**: true
- **exit_code**: 0
- **failure_reason**: null
- **wall_seconds**: 1407
- **instance_type**: m7i.4xlarge
- **image_id**: EC2_IMAGE_1
- **retry_count**: 0
- **started_at**: 2026-12-14T17:36:30Z
- **outputs**:
  - **found**: ["diecheck/out"]
  - **missing**: []

## Input

- **def**:
  - **bytes**: 137561
  - **name**: cryo-char-block-v2-a5.def
  - **sha256**: 186560d0ceaf5913ea1b9cef5df0c26700abed2f1fade8d02bda26eac68fa571
- **fill**:
  - **fill**:
    - **COMP_FILL**:
      - **gds_layer**: 22/4
      - **polygons**: 64669
    - **METAL1_FILL**:
      - **gds_layer**: 34/4
      - **polygons**: 35916
    - **METAL2_FILL**:
      - **gds_layer**: 36/4
      - **polygons**: 36336
    - **METAL3_FILL**:
      - **gds_layer**: 42/4
      - **polygons**: 32836
    - **METAL4_FILL**:
      - **gds_layer**: 46/4
      - **polygons**: 10598
    - **METAL5_FILL**:
      - **gds_layer**: 81/4
      - **polygons**: 6655
    - **POLY2_FILL**:
      - **gds_layer**: 30/4
      - **polygons**: 53913
  - **sha256**:
    - **filled**: 472d9476c66a54fc88e4b19db6efd15dfdd6e22157a4a7a1b65b097808920181
    - **unfilled**: bf1d24bd6ee7973947942b759102f397681e2080b46913b993791b6ca87aead0
- **gds**:
  - **bytes**: 45158582
  - **name**: filled.gds
  - **sha256**: 472d9476c66a54fc88e4b19db6efd15dfdd6e22157a4a7a1b65b097808920181
- **unfilled**:
  - **bytes**: 6061866
  - **name**: cryo-char-block-v2-a5.gz
  - **sha256**: bf1d24bd6ee7973947942b759102f397681e2080b46913b993791b6ca87aead0

## Top

- "cryo_char_block"

## Gds

- **bytes**: 45158582
- **name**: filled.gds
- **sha256**: 472d9476c66a54fc88e4b19db6efd15dfdd6e22157a4a7a1b65b097808920181
- **artifact**:
  - **sha256**: 472d9476c66a54fc88e4b19db6efd15dfdd6e22157a4a7a1b65b097808920181
  - **size**: 45158582
  - **kind**: evidence
  - **producer**:
    - **tool**: KLayout 0.30.12
    - **version**: 0.10.5.dev11+g063bcc9306c2
    - **loom.repo**: 2AMLogic/gf180-cryo-char
    - **commit**: 57f2a13f0dffdf488e9fd3550121fdeb6ec43d23
  - **uri**: artifact:evidence/2AMLogic__gf180-cryo-char/47/472d9476c66a54fc88e4b19db6efd15dfdd6e22157a4a7a1b65b097808920181
  - **name**: block/20261215-012301-a403b5e-cryo-char-block-v2-a5/cryo_char_block.gds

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
    - **layout**: 1634
    - **matched**: 5692
    - **reference**: 1634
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
- **fetch the PDK (open_pdks 792ef67037d74c8c51811eab3ce23cf793491296)**: 63
- **fill: move the fill cells into the block**: 2
- **fill: readback**: 0
- **fill: the pinned GF180D dummy fill with eight worker threads**: 5
- **fill: wrap the block for the deck**: 0
- **install nix 2.28.4**: 12
- **install the pinned klt (git+https://github.com/2AMLogic/klayout-tools@7ccd868794371c038f08a74a40a7c06de809e774)**: 30
- **installed klt git commit 7ccd868794371c038f08a74a40a7c06de809e774**: 0
- **klt drc (antenna): /var/tmp/eda-job-cryo4-blockcheck-20261214T173524Z-s00/src/layout/vendor/precheck/gf180mcu/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc (decks=antenna), in the flake's dev shell for its klayout**: 10
- **klt drc (density): /var/tmp/eda-job-cryo4-blockcheck-20261214T173524Z-s00/src/layout/vendor/precheck/gf180mcu/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc (decks=density), in the flake's dev shell for its klayout**: 17
- **klt drc (drc): /var/tmp/eda-job-cryo4-blockcheck-20261214T173524Z-s00/src/layout/vendor/precheck/gf180mcu/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc (decks=all,-antenna,-density,-cup), in the flake's dev shell for its klayout**: 98
- **klt lvs (budget 0s)**: 16
- **klt lvs --check on both reports**: 1
- **klt lvs: open control (budget 0s)**: 17
- **netlist: open control ctrl.clk**: 0
- **netlist: pins**: 1132
- **netlist: reference**: 0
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

- [{"path": "blockcheck.json", "sha256": "8e0f8dc132fee36a5d1dbe635af10f40eb8ce12e9919a1e718cadf2cc09a4e76", "bytes": 22795}, {"path": "console.log", "sha256": "43abe0f6561cb832c475daae6a1abf1a67c3366b6726fa7cb3bae6d4dae5d3f8", "bytes": 1911765}, {"path": "cryo_char_block.open.spice", "sha256": "bc9c0796276e7b1f8ae0b78dd3b64e52364a7def398ce09c73a3d6778a73077c", "bytes": 69121}, {"path": "cryo_char_block.spice", "sha256": "abc1996c7e63162ef62fe5cb7a1ca4ef6efba46adbf274104c5304a37dddc045", "bytes": 69110}, {"path": "drc-antenna.categories.txt", "sha256": "3ee7ec105239e0e759cf2eee45612cb67df64502253ac4cc7cd7b5c5f522c402", "bytes": 401}, {"path": "drc-antenna.json", "sha256": "26d1cf24d6c161fa460ee736614f5f6b9aef4247886b423a9a1cf821deaeff4d", "bytes": 46188}, {"path": "drc-density.categories.txt", "sha256": "abdb994c6ffc1dbb0ce634d8d95d298ada0596006a5ff1f3195716208c33defb", "bytes": 7}, {"path": "drc-density.json", "sha256": "5cae572cf9d0c3d7d35aabe5f392a8d3122807baee681c51a4bb0d5fe3efb5a3", "bytes": 41533}, {"path": "drc.categories.txt", "sha256": "a80dad6d997c92895584a65a4af04c8864a828780844ecc4df22ce2ec41c03e2", "bytes": 6922}, {"path": "drc.json", "sha256": "790d09691fcf5de09dde2758c93c597412f2d8f360f08408c35322d2bcf6bb62", "bytes": 121203}, {"path": "fill-readback.json", "sha256": "2648b7404158635847c6eb8bfff7c5c097a982e10e2842dc6832174f3e9b6b21", "bytes": 752}, {"path": "fill.sha256", "sha256": "42e5650b086ed0690bab7dc62079ab0b9e6954e078a18815960d7a5aac6caaa6", "bytes": 320}, {"path": "harness.log", "sha256": "96dcffce878ba80cf5406be5e0c631d0103abfba93fd37c2b1ff85f8e75b4b80", "bytes": 4100}, {"path": "lvs-open.check.json", "sha256": "4a0385effdac7cc4808c46678bfe95f4f4d84a7c282eff11677643f90c28e2a4", "bytes": 894}, {"path": "lvs-open.json", "sha256": "97500072a79aabf4ad3dd336fc9217ac3c9b38a82208df30ceafc74c7036106d", "bytes": 812853}, {"path": "lvs-open.req.json", "sha256": "b2b242268fc17fa14f2d90de0c27c354eefc0402cb18584af302933956ba2e69", "bytes": 1444}, {"path": "lvs.check.json", "sha256": "858789b1441bafcb8c65ba0b6967c28a875f7ff33e16bc2f816a7dac06988edd", "bytes": 889}, {"path": "lvs.json", "sha256": "2b06b095ef622b2bb789bae3b26846ea5bdc21042198e949cb18c275fa39410e", "bytes": 810828}, {"path": "lvs.req.json", "sha256": "fba32f8a9511b7bb8d7f061a0c5c86f5f110579387a3f9bd63cdc817e933acfe", "bytes": 1439}, {"path": "phases.txt", "sha256": "629092e9f1ec70efb1beb5596806cc4b51e61bbd12a995b4e3b58cb027a123ab", "bytes": 1997}, {"path": "pins.json", "sha256": "85cc71fbeffcebc54d9496b3760b61e3017548914c44e88baf38dcbefa169b99", "bytes": 77050}, {"path": "run.json", "sha256": "a5eca50e1fb6e3a6542a9c75873dd219eae34697b4e91c98787385d0950057f2", "bytes": 803}, {"path": "status.json", "sha256": "aafccae7399ecf93eecf6ccacd2a6a422a2772d186ebb7a3f9e8dd75f6b8308a", "bytes": 537}, {"path": "tools.json", "sha256": "bac59f9462caf1cf38d5290b235ff28496be76d2afefebe601c3369f1a7902f3", "bytes": 739}]
