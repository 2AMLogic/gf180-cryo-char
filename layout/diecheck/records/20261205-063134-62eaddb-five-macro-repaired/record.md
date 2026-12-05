# 20261205-063134-62eaddb-five-macro-repaired

**Status**: fail

## Created (UTC)

- "2026-12-05T06:31:34+00:00"

## Repo commit

- "62eaddbe1ac2153769bd90397e98c4755b3f1b4f"

## Pins

- **abstract_cells**: ["cryo_char_ctrl", "gf180mcu_fd_io__asig_5p0", "gf180mcu_fd_io__bi_24t", "gf180mcu_fd_io__cor", "gf180mcu_fd_io__dvdd", "gf180mcu_fd_io__dvss", "gf180mcu_fd_io__fill1", "gf180mcu_fd_io__fill10", "gf180mcu_fd_io__fill5", "gf180mcu_fd_io__fillnc", "gf180mcu_fd_io__in_c", "gf180mcu_fd_io__in_s", "gf180mcu_fd_sc_mcu7t5v0__filltie", "gf180mcu_fd_sc_mcu7t5v0__tieh", "gf180mcu_fd_sc_mcu7t5v0__tiel", "mim_452", "mim_453", "mim_454", "mim_455"]
- **gds_sha256**: b7d9956a6028427a4d05a774179bfd4df812e250bf9fabf51ecbcfc21eeae125
- **terminals**: 74
- **unlabelled**: ["COMP_FILL", "METAL1_FILL", "METAL2_FILL", "METAL3_FILL", "METAL4_FILL", "METAL5_FILL", "POLY2_FILL", "gf180mcu_ws_ip__logo", "gf180mcu_ws_ip__marker", "gf180mcu_ws_ip__project_id", "gf180mcu_ws_ip__qrcode_id", "gf180mcu_ws_ip__shuttle_id", "sealring"]

## Source tarball SHA-256

- "c906795ab2fbc8e2809bb2d22d566883877827eabe1384896541ba36c3cd2c6f"

## Job

- **group**: cryo91-diecheck-five-macro-repaired-20261205T0540Z
- **shard**: s00
- **state**: done
- **ok**: true
- **exit_code**: 0
- **failure_reason**: null
- **wall_seconds**: 3185
- **instance_type**: m7i.4xlarge
- **image_id**: ami-08688417b66e0c74d
- **retry_count**: 0
- **started_at**: 2026-12-05T05:30:40Z
- **outputs**:
  - **found**: ["diecheck/out"]
  - **missing**: []

## Input

- **def**:
  - **bytes**: 2451751
  - **name**: five-macro-repaired.def
  - **sha256**: 06d5ea023e2332a811821b3289b63107fbebbe0284090d91609cf6bc45aa4928
- **gds**:
  - **bytes**: 169841162
  - **name**: five-macro-repaired.gds
  - **sha256**: b7d9956a6028427a4d05a774179bfd4df812e250bf9fabf51ecbcfc21eeae125

## Options

- **budget**:
  - **antenna**: 900
  - **cup**: 400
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

- **cup_census**:
  - **failures**: []
  - **flat**:
    - **distinct_geometries**: 4292
    - **markers**: 6438
    - **sha256**: 803c831b32bf0bc1ceb02767f942ec900f17f42022569f286c55a5ba02de5417
  - **library**:
    - **cells**: 962
    - **compared**: 932
    - **layers**: [[37, 0], [167, 5], [34, 0], [36, 0], [42, 0], [46, 0], [81, 0]]
    - **modified**: {}
    - **path**: $PDK_ROOT/ciel/gf180mcu/versions/792ef67037d74c8c51811eab3ce23cf793491296/gf180mcuD/libs.ref/gf180mcu_fd_io/gds/gf180mcu_fd_io.gds
    - **sha256**: 99586e415ba4d9013ee6b0acfcc419bf2a1e30d9dcaa99953deb2878c82ebf51
  - **outside**: []
  - **pad_library**: gf180mcu_fd_io
  - **pads**:
    - **hierarchy_cells**: 932
    - **instances**: 1140
  - **pass**: true
  - **pin**:
    - **flat_markers**: 6438
    - **flat_sha256**: 803c831b32bf0bc1ceb02767f942ec900f17f42022569f286c55a5ba02de5417
    - **report_items**: 696
    - **rule**: CUP.3
  - **report**:
    - **by_cell**:
      - **Bondpad_5LM**: 58
      - **chip_top**: 522
      - **gf180mcu_fd_io__asig_5p0**: 29
      - **gf180mcu_fd_io__bi_24t**: 29
      - **gf180mcu_fd_io__in_c**: 29
      - **gf180mcu_fd_io__in_s**: 29
    - **dbu_um**: 0.001
    - **items**: 696
    - **path**: drc-cup.json
    - **rule_counts**:
      - **CUP.3**: 696
  - **rule**: CUP.3
  - **schema**: gf180-cryo-char.layout.cup-census/1
  - **top**: chip_top
  - **unattributed**: []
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
  - budget_s: 2400, decks: all,-antenna,-density,-cup, engine: klayout, exit_code: 0, provenance: {'deck': 'gf180mcu.drc', 'deck_content_hash': 'sha256:e7c7d2597890cfcb4cf0e5312f5652051a119fb3e1cc1772a6e5c04594bc65d8', 'klayout_version': '0.30.12', 'klt_version': '0.9.3.dev6665+g7ccd86879437', 'pdk': 'open_pdks 792ef67037d74c8c51811eab3ce23cf793491296'}, report: drc.json, rule_counts: {}, stage: drc, status: clean_partial, violation_count: 0
  - budget_s: 800, decks: density, engine: klayout, exit_code: 0, provenance: {'deck': 'gf180mcu.drc', 'deck_content_hash': 'sha256:e7c7d2597890cfcb4cf0e5312f5652051a119fb3e1cc1772a6e5c04594bc65d8', 'klayout_version': '0.30.12', 'klt_version': '0.9.3.dev6665+g7ccd86879437', 'pdk': 'open_pdks 792ef67037d74c8c51811eab3ce23cf793491296'}, report: drc-density.json, rule_counts: {}, stage: density, status: clean_partial, violation_count: 0
  - budget_s: 900, decks: antenna, engine: klayout, exit_code: 0, provenance: {'deck': 'gf180mcu.drc', 'deck_content_hash': 'sha256:e7c7d2597890cfcb4cf0e5312f5652051a119fb3e1cc1772a6e5c04594bc65d8', 'klayout_version': '0.30.12', 'klt_version': '0.9.3.dev6665+g7ccd86879437', 'pdk': 'open_pdks 792ef67037d74c8c51811eab3ce23cf793491296'}, report: drc-antenna.json, rule_counts: {}, stage: antenna, status: clean_partial, violation_count: 0
  - budget_s: 400, decks: cup, engine: klayout, exit_code: 3, provenance: {'deck': 'gf180mcu.drc', 'deck_content_hash': 'sha256:e7c7d2597890cfcb4cf0e5312f5652051a119fb3e1cc1772a6e5c04594bc65d8', 'klayout_version': '0.30.12', 'klt_version': '0.9.3.dev6665+g7ccd86879437', 'pdk': 'open_pdks 792ef67037d74c8c51811eab3ce23cf793491296'}, report: drc-cup.json, rule_counts: {'CUP.3': 696}, stage: cup, status: violations, violation_count: 696
- **status**: clean_partial
- **violation_count**: 0

## Wall seconds

- **CUP census: the CUP deck's markers against the pad hierarchy and the pin**: 2
- **check the PDK revision**: 0
- **fetch the PDK (open_pdks 792ef67037d74c8c51811eab3ce23cf793491296)**: 75
- **install nix 2.28.4**: 12
- **install the pinned klt (git+https://github.com/2AMLogic/klayout-tools@7ccd868794371c038f08a74a40a7c06de809e774)**: 26
- **installed klt git commit 7ccd868794371c038f08a74a40a7c06de809e774**: 0
- **klt drc (antenna): /var/tmp/eda-job-cryo91-diecheck-five-macro-repaired-20261205T0540Z-s00/src/layout/vendor/precheck/gf180mcu/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc (decks=antenna), in the flake's dev shell for its klayout**: 38
- **klt drc (cup): /var/tmp/eda-job-cryo91-diecheck-five-macro-repaired-20261205T0540Z-s00/src/layout/vendor/precheck/gf180mcu/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc (decks=cup), in the flake's dev shell for its klayout**: 18
- **klt drc (density): /var/tmp/eda-job-cryo91-diecheck-five-macro-repaired-20261205T0540Z-s00/src/layout/vendor/precheck/gf180mcu/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc (decks=density), in the flake's dev shell for its klayout**: 359
- **klt drc (drc): /var/tmp/eda-job-cryo91-diecheck-five-macro-repaired-20261205T0540Z-s00/src/layout/vendor/precheck/gf180mcu/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc (decks=all,-antenna,-density,-cup), in the flake's dev shell for its klayout**: 1504
- **klt lvs (budget 900s)**: 552
- **klt lvs --check on both reports**: 2
- **klt lvs: open control (budget 900s)**: 593
- **netlist: open control ctrl.clk**: 0
- **netlist: pins**: 1
- **netlist: reference**: 0
- **record the toolchain**: 3
- **summary: lvs exit 0, open control exit 3, decks exit 0/0/0/3, check exits 0/0**: 0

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

- [{"path": "chip_top.open.spice", "sha256": "1a4b78601406be3dea29fcd8440240d6328a7735e9929b4ccfa782a2d870c86f", "bytes": 83362}, {"path": "chip_top.spice", "sha256": "bff511608cb899e706ad7b722d4df7554d95e225a98e9b77c16ff2393c39cc19", "bytes": 83351}, {"path": "console.log", "sha256": "b6fa895ae486d1e8f9ff05bb8b4825cb759127bed40f502a0d9431a61be81be5", "bytes": 884605}, {"path": "cup-census.json", "sha256": "a30a41970c19be5b092ce727f5c49f9e42f377a0155a747ed4794634fe9245fa", "bytes": 1542}, {"path": "diecheck.json", "sha256": "797bdec52d11f952f6b128f888729694a43dbb75894093a0083f8c227e5e9fac", "bytes": 16425}, {"path": "drc-antenna.categories.txt", "sha256": "3ee7ec105239e0e759cf2eee45612cb67df64502253ac4cc7cd7b5c5f522c402", "bytes": 401}, {"path": "drc-antenna.json", "sha256": "3ae2518adf8503555282c237389da858e9ac560a5d1d0ed2c7ca6a57e4be2982", "bytes": 46306}, {"path": "drc-cup.categories.txt", "sha256": "2401b8c3bb0278af9640e4a755bbd0e1403fe38c476b8616535084c8d66f9f64", "bytes": 12}, {"path": "drc-cup.json", "sha256": "5c827c1da73deb05d16b4d44facbe18e22f8cd1005941dd853f518d1e550431e", "bytes": 375328}, {"path": "drc-density.categories.txt", "sha256": "abdb994c6ffc1dbb0ce634d8d95d298ada0596006a5ff1f3195716208c33defb", "bytes": 7}, {"path": "drc-density.json", "sha256": "054b346481a885f2a38800e9f9a3d191b9855ca4aaf7b19a1507e3c372bd20c1", "bytes": 41659}, {"path": "drc.categories.txt", "sha256": "a80dad6d997c92895584a65a4af04c8864a828780844ecc4df22ce2ec41c03e2", "bytes": 6922}, {"path": "drc.json", "sha256": "22dfb0df591bba4e8fbceff230268f87086b84e4db7f565cfab83943cb0bb314", "bytes": 121303}, {"path": "harness.log", "sha256": "d13a79db40f3f187f840eb2f18af9a251dc208d5ebee68a589571a8e319c9112", "bytes": 4296}, {"path": "lvs-open.check.json", "sha256": "e67c108326e2849582edd7f456008554ee0b47a1af60c6a234d41b14345a8980", "bytes": 894}, {"path": "lvs-open.json", "sha256": "8bb17e46a499a2f29072547206c52e0a8277c2cbd111db7fa2d4bc0363755787", "bytes": 109879}, {"path": "lvs-open.req.json", "sha256": "dc7c7a62358a780b4e70de8f64482f72cc66a1c867dd51bfc6dde09bc1000268", "bytes": 1060}, {"path": "lvs.check.json", "sha256": "8be4c32326abaf422189df24f7c0e9be50b82f08a216579b92437b72da20e8cb", "bytes": 889}, {"path": "lvs.json", "sha256": "89ab41fb24ee398b1b094b8fbe3b9b61ec26afe92b7ce2d59ec807e8633d8945", "bytes": 108675}, {"path": "lvs.req.json", "sha256": "d0fa45dc3e7f211d9994239f44966927bad8c07febeaf42d4a78e26ce8a4f228", "bytes": 1055}, {"path": "phases.txt", "sha256": "5a00ecf2cd3e3d3d9ccdcfdaa9023132ef3fd5519732c3bb9384235cfbe56169", "bytes": 2136}, {"path": "pins.json", "sha256": "c522f78dabb1aef503cf8f48b55784588c8fbe2df34b20da63842594e629e887", "bytes": 212813}, {"path": "run.json", "sha256": "aa056b6a2fba7f3df41bbca3b37506321fb1c3f47283e712e534b8e232cca311", "bytes": 632}, {"path": "status.json", "sha256": "5c3bd163e521411813d94eb77f505bf8e00ec43d78edf51b42604dbb7beea912", "bytes": 569}, {"path": "tools.json", "sha256": "bac59f9462caf1cf38d5290b235ff28496be76d2afefebe601c3369f1a7902f3", "bytes": 739}]
