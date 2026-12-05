# 20261204-145758-8db3437-five-macro

**Status**: fail

## Created (UTC)

- "2026-12-04T14:57:58+00:00"

## Repo commit

- "8db3437de3011d91dadbe68b88d0925a6d523437"

## Pins

- **abstract_cells**: ["cryo_char_ctrl", "gf180mcu_fd_io__asig_5p0", "gf180mcu_fd_io__bi_24t", "gf180mcu_fd_io__cor", "gf180mcu_fd_io__dvdd", "gf180mcu_fd_io__dvss", "gf180mcu_fd_io__fill1", "gf180mcu_fd_io__fill10", "gf180mcu_fd_io__fill5", "gf180mcu_fd_io__fillnc", "gf180mcu_fd_io__in_c", "gf180mcu_fd_io__in_s", "gf180mcu_fd_sc_mcu7t5v0__filltie", "gf180mcu_fd_sc_mcu7t5v0__tieh", "gf180mcu_fd_sc_mcu7t5v0__tiel", "mim_452", "mim_453", "mim_454", "mim_455"]
- **gds_sha256**: cf71b5a88c972dd31daca20fd0979a25c8c78a58e2e2784453f4d4db7f1e116c
- **terminals**: 74
- **unlabelled**: ["COMP_FILL", "METAL1_FILL", "METAL2_FILL", "METAL3_FILL", "METAL4_FILL", "METAL5_FILL", "POLY2_FILL", "gf180mcu_ws_ip__logo", "gf180mcu_ws_ip__marker", "gf180mcu_ws_ip__project_id", "gf180mcu_ws_ip__qrcode_id", "gf180mcu_ws_ip__shuttle_id", "sealring"]

## Source tarball SHA-256

- "a3afb37548b054063003e04dbbab8b1b15ec51376d2aadc597d3fd770f939c95"

## Job

- **group**: cryo237-diecheck-five-macro-20261204T1306Z
- **shard**: s00
- **state**: done
- **ok**: true
- **exit_code**: 0
- **failure_reason**: null
- **wall_seconds**: 3115
- **instance_type**: m7i.4xlarge
- **image_id**: ami-08688417b66e0c74d
- **retry_count**: 1
- **started_at**: 2026-12-04T14:05:18Z
- **outputs**:
  - **found**: ["diecheck/out"]
  - **missing**: []

## Input

- **def**:
  - **bytes**: 2429023
  - **name**: five-macro.def
  - **sha256**: 53c20239d5c4955c2e4f8a7a0d9fb53dd99be33a89b73ea0b3234810777f3d20
- **gds**:
  - **bytes**: 169840446
  - **name**: five-macro.gds
  - **sha256**: cf71b5a88c972dd31daca20fd0979a25c8c78a58e2e2784453f4d4db7f1e116c

## Options

- **budget**:
  - **drc**: 4500
  - **lvs**: 900
- **drc**:
  - **decks**: all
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
  - cell: cryo_char_ctrl, instance_count: 1, lef_path: None, pin_count: 114, resolution_source: in_cell_labels
  - cell: gf180mcu_fd_io__asig_5p0, instance_count: 9, lef_path: None, pin_count: 5, resolution_source: in_cell_labels
  - cell: gf180mcu_fd_io__bi_24t, instance_count: 33, lef_path: None, pin_count: 13, resolution_source: in_cell_labels
  - cell: gf180mcu_fd_io__cor, instance_count: 4, lef_path: None, pin_count: 4, resolution_source: in_cell_labels
  - cell: gf180mcu_fd_io__dvdd, instance_count: 8, lef_path: None, pin_count: 3, resolution_source: in_cell_labels
  - cell: gf180mcu_fd_io__dvss, instance_count: 10, lef_path: None, pin_count: 3, resolution_source: in_cell_labels
  - cell: gf180mcu_fd_io__fill1, instance_count: 58, lef_path: None, pin_count: 4, resolution_source: in_cell_labels
  - cell: gf180mcu_fd_io__fill10, instance_count: 906, lef_path: None, pin_count: 4, resolution_source: in_cell_labels
  - cell: gf180mcu_fd_io__fill5, instance_count: 78, lef_path: None, pin_count: 4, resolution_source: in_cell_labels
  - cell: gf180mcu_fd_io__fillnc, instance_count: 20, lef_path: None, pin_count: 4, resolution_source: in_cell_labels
  - cell: gf180mcu_fd_io__in_c, instance_count: 13, lef_path: None, pin_count: 8, resolution_source: in_cell_labels
  - cell: gf180mcu_fd_io__in_s, instance_count: 1, lef_path: None, pin_count: 8, resolution_source: in_cell_labels
  - cell: gf180mcu_fd_sc_mcu7t5v0__filltie, instance_count: 47, lef_path: None, pin_count: 2, resolution_source: in_cell_labels
  - cell: gf180mcu_fd_sc_mcu7t5v0__tieh, instance_count: 2, lef_path: None, pin_count: 3, resolution_source: in_cell_labels
  - cell: gf180mcu_fd_sc_mcu7t5v0__tiel, instance_count: 255, lef_path: None, pin_count: 3, resolution_source: in_cell_labels
  - cell: mim_452, instance_count: 1, lef_path: None, pin_count: 2, resolution_source: in_cell_labels
  - cell: mim_453, instance_count: 1, lef_path: None, pin_count: 2, resolution_source: in_cell_labels
  - cell: mim_454, instance_count: 1, lef_path: None, pin_count: 2, resolution_source: in_cell_labels
  - cell: mim_455, instance_count: 1, lef_path: None, pin_count: 2, resolution_source: in_cell_labels
- **budget_s**: 900
- **category_error_counts**: {}
- **counts**:
  - **devices**:
    - **layout**: 0
    - **matched**: 0
    - **reference**: 0
  - **nets**:
    - **layout**: 469
    - **matched**: 659
    - **reference**: 468
  - **pins**:
    - **layout**: 59
    - **matched**: 249
    - **reference**: 58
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
  - **topology**: 3
- **exit_code**: 3
- **mismatch_count**: 7
- **opened_net_entries**:
  - category: topology, circuit: None, description: nets were paired despite a name/identity conflict, details: None, device: None, instance: None, net: {'layout': 'vsubs', 'layout_id': 658, 'reference': 'OPEN_CTRL_CLK', 'reference_id': 322}, property: None, severity: error, side: both, subcircuit: None
- **status**: mismatch

## Drc

- **budget_s**: 4500
- **engine**: klayout
- **exit_code**: 3
- **provenance**:
  - **deck**: gf180mcu.drc
  - **deck_content_hash**: sha256:e7c7d2597890cfcb4cf0e5312f5652051a119fb3e1cc1772a6e5c04594bc65d8
  - **klayout_version**: 0.30.12
  - **klt_version**: 0.9.3.dev6665+g7ccd86879437
  - **pdk**: open_pdks 792ef67037d74c8c51811eab3ce23cf793491296
- **rule_counts**:
  - **ANT.16_ii_ANT.4**: 12
  - **CUP.3**: 696
  - **M2.3**: 94
  - **M3.3**: 94
  - **M4.2a**: 6
  - **V2.3b**: 216
  - **V4.2b**: 8
- **status**: violations
- **violation_count**: 1126

## Wall seconds

- **check the PDK revision**: 0
- **fetch the PDK (open_pdks 792ef67037d74c8c51811eab3ce23cf793491296)**: 73
- **install nix 2.28.4**: 13
- **install the pinned klt (git+https://github.com/2AMLogic/klayout-tools@7ccd868794371c038f08a74a40a7c06de809e774)**: 23
- **installed klt git commit 7ccd868794371c038f08a74a40a7c06de809e774**: 0
- **klt drc: /var/tmp/eda-job-cryo237-diecheck-five-macro-20261204T1306Z-s00/src/layout/vendor/precheck/gf180mcu/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc (decks=all), in the flake's dev shell for its klayout**: 1763
- **klt lvs (budget 900s)**: 630
- **klt lvs --check on both reports**: 2
- **klt lvs: open control (budget 900s)**: 605
- **netlist: open control ctrl.clk**: 1
- **netlist: pins**: 1
- **netlist: reference**: 1
- **record the toolchain**: 2
- **summary: lvs exit 0, open control exit 3, drc exit 3, check exits 0/0**: 0

## Image

- **base_ami**: ami-08b275ac6cc5dbefb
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

- [{"path": "chip_top.open.spice", "sha256": "1a4b78601406be3dea29fcd8440240d6328a7735e9929b4ccfa782a2d870c86f", "bytes": 83362}, {"path": "chip_top.spice", "sha256": "bff511608cb899e706ad7b722d4df7554d95e225a98e9b77c16ff2393c39cc19", "bytes": 83351}, {"path": "console.log", "sha256": "b60e057f10c8e7f68da23f6993fed605e26a1cb980748a7611eec3e9a7123998", "bytes": 1121776}, {"path": "diecheck.json", "sha256": "c61529782af6ecc028e584f058ed01ecbd1dacb4ee6b3e4cb279093c935e6fa1", "bytes": 10982}, {"path": "drc.categories.txt", "sha256": "a3fa33db3c5f82d2846bb645abba231411e346cc3ab291e152632c11e13970c2", "bytes": 7342}, {"path": "drc.json", "sha256": "f46a4afe5422e1c4f0e1208a54e3f280c08a3c3ab32272aced400b4e0d17c5ac", "bytes": 828945}, {"path": "harness.log", "sha256": "8933f71ca751f3031fa2c631ecf228f853133120094e7398002f9846bc2418e2", "bytes": 3328}, {"path": "lvs-open.check.json", "sha256": "bbd9b0d01e1e3a5a5939918e98644624709423e86665f8235301e789d0727b2b", "bytes": 894}, {"path": "lvs-open.json", "sha256": "c2b709bea0882d0455245d93925265c1f59364d19fbc6a086f7afc7f08a8f9b9", "bytes": 109870}, {"path": "lvs-open.req.json", "sha256": "a9f32824e1633833d4df33d18578b761b36b5751435e9c13dba36139ce54c049", "bytes": 1051}, {"path": "lvs.check.json", "sha256": "4c278cc5f475d19a7790876f119c3d42b7b46af67fbb9fcc4585fefba444a183", "bytes": 889}, {"path": "lvs.json", "sha256": "7ab66885c227f15ad2ae05e2dc36f2ec56c66250d11f8f9aa2c8e0b5206cf4b1", "bytes": 108666}, {"path": "lvs.req.json", "sha256": "2b528fae551ebd84fb4b6aa6fccac145cebc97045cb517a35b3cb2715e08a9b2", "bytes": 1046}, {"path": "phases.txt", "sha256": "2c16a360087ae48e76d76b2d7c4a4ba8c1317438cc9de487a5041eacbe086a93", "bytes": 1193}, {"path": "pins.json", "sha256": "209d91988adb33a368f8ad5b0995b04c67e48b0713ffb5270a257305530efbb0", "bytes": 212813}, {"path": "run.json", "sha256": "06772690b7bfebf5603ce091af5b0a100041ed95f7412d49e1cfb41359dfdcb7", "bytes": 632}, {"path": "status.json", "sha256": "29bfd80e0a77cd4858a9ba5ddf301c66fcaf4c515df87e9828524d725680a5b3", "bytes": 561}, {"path": "tools.json", "sha256": "bac59f9462caf1cf38d5290b235ff28496be76d2afefebe601c3369f1a7902f3", "bytes": 739}]
