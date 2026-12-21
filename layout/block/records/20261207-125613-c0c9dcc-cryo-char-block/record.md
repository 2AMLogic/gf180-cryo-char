# 20261207-125613-c0c9dcc-cryo-char-block

**Status**: pass

## Created (UTC)

- "2026-12-07T12:56:13+00:00"

## Repo commit

- "c0c9dccd65e1d78e983ee1451894fce59267ecad"

## Pins

- **abstract_cells**: ["cryo_char_ctrl", "dut_area_diode_bank", "dut_array_nnative", "dut_array_nthick", "dut_array_nthin", "dut_array_pthick", "dut_array_pthin", "dut_isofet_bank", "dut_meander_via_bank", "dut_moscap_bank", "dut_pres_bank", "dut_ro_bank", "mim_452", "mim_453", "sw_bank_00", "sw_bank_01", "sw_bank_02", "sw_bank_03", "sw_bank_04", "sw_bank_05", "sw_bank_06", "sw_bank_07", "sw_bank_08", "sw_bank_09", "sw_bank_15", "sw_bank_16", "sw_bank_17", "sw_bank_18", "sw_bank_19", "sw_bank_20", "sw_bank_21", "sw_bank_22", "sw_bank_23", "sw_bank_24", "sw_bank_25", "sw_bank_26", "sw_bank_27", "sw_bank_28", "sw_bank_29", "sw_bank_30", "sw_bank_31", "sw_bank_60", "sw_bank_62"]
- **boundary**: 27
- **gds_sha256**: dd173ef1f96fbec031378f7fcf5c3db229699d2e252500594f9f0fd402396c42
- **joined**:
  - **dut_area_diode_bank**: [["F1_445", "F1_450", "VSS"]]
  - **dut_meander_via_bank**: [["F1_465", "F2_465", "S1_465", "S2_465"], ["F1_466", "F2_466", "S1_466", "S2_466"], ["F1_467", "F2_467", "S1_467", "S2_467"], ["F1_468", "F2_468", "S1_468", "S2_468"], ["F1_471", "F2_471", "S1_471", "S2_471"], ["F1_472", "F2_472", "S1_472", "S2_472"], ["F1_473", "F2_473", "S1_473", "S2_473"], ["F1_474", "F2_474", "S1_474", "S2_474"], ["F1_478", "F2_478", "S1_478", "S2_478"], ["F1_479", "F2_479", "S1_479", "S2_479"], ["F1_480", "F2_480", "S1_480", "S2_480"], ["F1_481", "F2_481", "S1_481", "S2_481"]]
  - **sw_bank_31**: [["F1_511", "S1_511"], ["F2_511", "S2_511"]]
- **terminals**: 0
- **top**: cryo_char_block
- **unlabelled**: ["COMP_FILL", "METAL1_FILL", "METAL2_FILL", "METAL3_FILL", "METAL4_FILL", "METAL5_FILL", "POLY2_FILL"]

## Source tarball SHA-256

- "c7db85352946208660b866061ff02135b914b95918c18d2674a077edaeda20ef"

## Job

- **group**: cryo4-blockcheck-20261207T125056Z
- **shard**: s00
- **state**: done
- **ok**: true
- **exit_code**: 0
- **failure_reason**: null
- **wall_seconds**: 217
- **instance_type**: c7i.8xlarge
- **image_id**: EC2_IMAGE_1
- **retry_count**: 0
- **started_at**: 2026-12-07T12:52:08Z
- **outputs**:
  - **found**: ["diecheck/out"]
  - **missing**: []

## Input

- **def**:
  - **bytes**: 4114
  - **name**: cryo-char-block.def
  - **sha256**: 78d6a2956e41b3a57861f5285c9094ed22dcc19c6acab09b0f3da9c7d56da91c
- **fill**:
  - **fill**:
    - **COMP_FILL**:
      - **gds_layer**: 22/4
      - **polygons**: 28096
    - **METAL1_FILL**:
      - **gds_layer**: 34/4
      - **polygons**: 172547
    - **METAL2_FILL**:
      - **gds_layer**: 36/4
      - **polygons**: 174962
    - **METAL3_FILL**:
      - **gds_layer**: 42/4
      - **polygons**: 175413
    - **METAL4_FILL**:
      - **gds_layer**: 46/4
      - **polygons**: 158182
    - **METAL5_FILL**:
      - **gds_layer**: 81/4
      - **polygons**: 98895
    - **POLY2_FILL**:
      - **gds_layer**: 30/4
      - **polygons**: 26663
  - **sha256**:
    - **filled**: dd173ef1f96fbec031378f7fcf5c3db229699d2e252500594f9f0fd402396c42
    - **unfilled**: 1735aafede272e0d031d2cc1f6467a42c65fba84fdf2ccb95896f799960d682d
- **gds**:
  - **bytes**: 66370970
  - **name**: filled.gds
  - **sha256**: dd173ef1f96fbec031378f7fcf5c3db229699d2e252500594f9f0fd402396c42
- **unfilled**:
  - **bytes**: 12945878
  - **name**: cryo-char-block.gds
  - **sha256**: 1735aafede272e0d031d2cc1f6467a42c65fba84fdf2ccb95896f799960d682d

## Top

- "cryo_char_block"

## Gds

- **bytes**: 66370970
- **name**: filled.gds
- **sha256**: dd173ef1f96fbec031378f7fcf5c3db229699d2e252500594f9f0fd402396c42
- **artifact**:
  - **sha256**: dd173ef1f96fbec031378f7fcf5c3db229699d2e252500594f9f0fd402396c42
  - **size**: 66370970
  - **kind**: evidence
  - **producer**:
    - **tool**: KLayout 0.30.12
    - **version**: 0.10.1.dev915+g47bdbdd23024
    - **loom.repo**: 2AMLogic/gf180-cryo-char
    - **commit**: c0c9dccd65e1d78e983ee1451894fce59267ecad
  - **uri**: artifact:evidence/2AMLogic__gf180-cryo-char/dd/dd173ef1f96fbec031378f7fcf5c3db229699d2e252500594f9f0fd402396c42
  - **name**: block/20261207-125613-c0c9dcc-cryo-char-block/cryo_char_block.gds

## Options

- **budget**:
  - **antenna**: 900
  - **cup**: 0
  - **density**: 800
  - **drc**: 2400
  - **lvs**: 900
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
- **budget_s**: 900
- **category_error_counts**: {}
- **counts**:
  - **devices**:
    - **layout**: 0
    - **matched**: 0
    - **reference**: 0
  - **nets**:
    - **layout**: 4023
    - **matched**: 8075
    - **reference**: 4023
  - **pins**:
    - **layout**: 27
    - **matched**: 4079
    - **reference**: 27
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
  - category: net.unmatched, circuit: None, description: reference net has no layout counterpart, details: None, device: None, instance: None, net: {'layout': None, 'layout_id': None, 'reference': 'OPEN_CTRL_CLK', 'reference_id': 4209}, property: None, severity: error, side: reference, subcircuit: None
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
  - asserted: True, budget_s: 2400, categories: 737, clean: True, decks: all,-antenna,-density,-cup, engine: klayout, exit_code: 0, omitted_decks: 15, provenance: {'deck': 'gf180mcu.drc', 'deck_content_hash': 'sha256:e7c7d2597890cfcb4cf0e5312f5652051a119fb3e1cc1772a6e5c04594bc65d8', 'klayout_version': '0.30.12', 'klt_version': '0.9.3.dev6665+g7ccd86879437', 'pdk': 'open_pdks 792ef67037d74c8c51811eab3ce23cf793491296'}, report: drc.json, rule_counts: {}, selected_decks: 162, stage: drc, status: clean_partial, violation_count: 0
  - asserted: True, budget_s: 800, categories: 1, clean: True, decks: density, engine: klayout, exit_code: 0, omitted_decks: 176, provenance: {'deck': 'gf180mcu.drc', 'deck_content_hash': 'sha256:e7c7d2597890cfcb4cf0e5312f5652051a119fb3e1cc1772a6e5c04594bc65d8', 'klayout_version': '0.30.12', 'klt_version': '0.9.3.dev6665+g7ccd86879437', 'pdk': 'open_pdks 792ef67037d74c8c51811eab3ce23cf793491296'}, report: drc-density.json, rule_counts: {}, selected_decks: 1, stage: density, status: clean_partial, violation_count: 0
  - asserted: True, budget_s: 900, categories: 24, clean: True, decks: antenna, engine: klayout, exit_code: 0, omitted_decks: 164, provenance: {'deck': 'gf180mcu.drc', 'deck_content_hash': 'sha256:e7c7d2597890cfcb4cf0e5312f5652051a119fb3e1cc1772a6e5c04594bc65d8', 'klayout_version': '0.30.12', 'klt_version': '0.9.3.dev6665+g7ccd86879437', 'pdk': 'open_pdks 792ef67037d74c8c51811eab3ce23cf793491296'}, report: drc-antenna.json, rule_counts: {}, selected_decks: 13, stage: antenna, status: clean_partial, violation_count: 0
- **status**: clean
- **violation_count**: 0

## Wall seconds

- **check the PDK revision**: 0
- **fetch the PDK (open_pdks 792ef67037d74c8c51811eab3ce23cf793491296)**: 72
- **fill: move the fill cells into the block**: 2
- **fill: readback**: 1
- **fill: the pinned GF180D dummy fill with eight worker threads**: 5
- **fill: wrap the block for the deck**: 0
- **install nix 2.28.4**: 12
- **install the pinned klt (git+https://github.com/2AMLogic/klayout-tools@7ccd868794371c038f08a74a40a7c06de809e774)**: 32
- **installed klt git commit 7ccd868794371c038f08a74a40a7c06de809e774**: 0
- **klt drc (antenna): /var/tmp/eda-job-cryo4-blockcheck-20261207T125056Z-s00/src/layout/vendor/precheck/gf180mcu/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc (decks=antenna), in the flake's dev shell for its klayout**: 10
- **klt drc (density): /var/tmp/eda-job-cryo4-blockcheck-20261207T125056Z-s00/src/layout/vendor/precheck/gf180mcu/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc (decks=density), in the flake's dev shell for its klayout**: 15
- **klt drc (drc): /var/tmp/eda-job-cryo4-blockcheck-20261207T125056Z-s00/src/layout/vendor/precheck/gf180mcu/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc (decks=all,-antenna,-density,-cup), in the flake's dev shell for its klayout**: 37
- **klt lvs (budget 900s)**: 9
- **klt lvs --check on both reports**: 1
- **klt lvs: open control (budget 900s)**: 8
- **netlist: open control ctrl.clk**: 0
- **netlist: pins**: 11
- **netlist: reference**: 0
- **record the toolchain**: 2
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

- [{"path": "blockcheck.json", "sha256": "9ffb12f519de4a280e7ffcafc37e3f86b2d28fcbffa7aa1ad2cda296706c0b4c", "bytes": 21174}, {"path": "console.log", "sha256": "24a85b1b0955685e016b4acd4fb32d6a66c2b507c89161c0f6fcc82e4613f83e", "bytes": 2572502}, {"path": "cryo_char_block.open.spice", "sha256": "eaa0bc4a7bf74835847cefb23f931d98fcf19b6657f5879c3060329962dbbedc", "bytes": 56171}, {"path": "cryo_char_block.spice", "sha256": "f781fc568196851bef0e1ee65b2a5c34d0465b078d174ab6f43cdcde3109e3a4", "bytes": 56160}, {"path": "drc-antenna.categories.txt", "sha256": "3ee7ec105239e0e759cf2eee45612cb67df64502253ac4cc7cd7b5c5f522c402", "bytes": 401}, {"path": "drc-antenna.json", "sha256": "1da516dce75ec44cc536f1ac98153ab43b2b4358eda615bd78fdbb0240242e15", "bytes": 46182}, {"path": "drc-density.categories.txt", "sha256": "abdb994c6ffc1dbb0ce634d8d95d298ada0596006a5ff1f3195716208c33defb", "bytes": 7}, {"path": "drc-density.json", "sha256": "cf103b70fc8c14fc74a3cc1e52758a4433fb002a0e9f5119b9a1401cfa315e20", "bytes": 41521}, {"path": "drc.categories.txt", "sha256": "a80dad6d997c92895584a65a4af04c8864a828780844ecc4df22ce2ec41c03e2", "bytes": 6922}, {"path": "drc.json", "sha256": "57140216a39f7047f0050c712d03896b11b4ed0395b8aa38a137ec9786c6db7b", "bytes": 121216}, {"path": "fill-readback.json", "sha256": "6aba26f6204773c588047b7c36b6ada03413f09e064aba7a24d57970c5b3a7e3", "bytes": 757}, {"path": "fill.sha256", "sha256": "bc03de9ae99b20e0b4cefdd16afc4b290f9838d7b843d1f60ff3e50bf0b614ef", "bytes": 315}, {"path": "harness.log", "sha256": "d9a3461bddcb7d48da9c707ababdeab45288f53c313cdb39fae23db52ea1f122", "bytes": 4206}, {"path": "lvs-open.check.json", "sha256": "ed7afd24307c1896ecc01bbe5ab2976571bded553ee365fb7a20faece38930d1", "bytes": 894}, {"path": "lvs-open.json", "sha256": "2260674d851235493aa6611c5425c92a604ba9d1ae7ff4c24f28b5d13c8b4fd4", "bytes": 1143199}, {"path": "lvs-open.req.json", "sha256": "e9c0d983578f3a20c6d3906c2a6f36906f2155e0970b0e7812286d2eb5e004b5", "bytes": 1410}, {"path": "lvs.check.json", "sha256": "5d519d0ad65e1a917495b5f42e967d7175f280c7c29ca594fc70db1a4787ad59", "bytes": 889}, {"path": "lvs.json", "sha256": "faf0e0fb96740aee7050c59262f8b805f19eccc7775ade1da81fdb7bebec73c0", "bytes": 1141174}, {"path": "lvs.req.json", "sha256": "228147662e0c87d861ff3fc945fd5b10df2209f3c21413305c7db42402e8bb26", "bytes": 1405}, {"path": "phases.txt", "sha256": "06fd9f294341e9a3a8de80cbc981476fa1fdf5ba3211badb0d6ea4913ff49fd1", "bytes": 2001}, {"path": "pins.json", "sha256": "70fcff91bbb99184b91295fc8ec993a023892be3e93ca86684ee0c7053e5a2f9", "bytes": 76486}, {"path": "run.json", "sha256": "1eca26621489ac910758e978b069556844941f2333f727a82b133f3fe75394eb", "bytes": 621}, {"path": "status.json", "sha256": "36ff434c6a03c319e90971f0224664890be00f395dc6f580e562098a9b49c7ce", "bytes": 538}, {"path": "tools.json", "sha256": "bac59f9462caf1cf38d5290b235ff28496be76d2afefebe601c3369f1a7902f3", "bytes": 739}]
