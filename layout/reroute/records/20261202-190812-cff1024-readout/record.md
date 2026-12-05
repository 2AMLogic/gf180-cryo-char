# 20261202-190812-cff1024-readout

**Status**: pass

## Created (UTC)

- "2026-12-02T19:08:12+00:00"

## Repo commit

- "cff10249323f1fc0e916b948912e2b0f38dfe9e2"

## Pins

- **klt_install**: git+https://github.com/2AMLogic/klayout-tools@046ba74652fc096bd97071fc3237f7159dd40183
- **klt_required_commands**: ["drc", "stats", "cells", "diff", "artifact", "gen", "extract", "lvs", "socket-check", "lef-abstract"]
- **klt_last_verified_commit**: 046ba74652fc096bd97071fc3237f7159dd40183
- **klayout_package_min**: 0.30
- **die**:
  - **top**: chip_top
  - **slot**: 1x1
  - **width_um**: 3932
  - **height_um**: 5122
  - **dbu_um**: 0.001
- **wafer_space**:
  - **pdk**:
    - **name**: gf180mcuD
    - **open_pdks_commit**: 792ef67037d74c8c51811eab3ce23cf793491296
    - **delivered_by**: ciel
  - **template**:
    - **repo**: https://github.com/wafer-space/gf180mcu-project-template
    - **commit**: d99f6e1ba14e549e80d5d83e113fbd82ed37ed5c
    - **target**: librelane-condensed
    - **slot**: 1x1
    - **scl**: gf180mcu_fd_sc_mcu7t5v0
    - **pad**: gf180mcu_fd_io
    - **sram**: gf180mcu_fd_ip_sram
  - **precheck**:
    - **repo**: https://github.com/wafer-space/gf180mcu-precheck
    - **commit**: 9b4e7dab6af073d02b81ecc368069540d2f67db9
- **nix**:
  - **version**: 2.28.4
  - **url**: https://releases.nixos.org/nix/nix-2.28.4/nix-2.28.4-x86_64-linux.tar.xz
  - **sha256**: 06016b9166b4461c331969df803d86a0f9781d783c443adfd2067560c8a2bab5
- **reroute**:
  - **openroad_version**: 26Q4-1310-g98c6045c72
  - **klt_route_commit**: 4f24005b034d55051ddeded1510ef4b9d185554d
  - **klt_route_version**: 0.9.3.dev5698+g4f24005b034d
  - **klt_extract_commit**: ab8e93cca745e3bda20a826fd41864eecd5bd9dd
  - **route_pdk_open_pdks_commit**: f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7
  - **klayout_package**: 0.30.14

## Source tarball SHA-256

- "44058c9bc408564114c0ad61b9f2f368b8fdac4e464e8193d37988c5d0882e82"

## Job

- **group**: cryo123-reroute-20261201T162815Z
- **shard**: s00
- **state**: done
- **ok**: true
- **exit_code**: 0
- **failure_reason**: null
- **wall_seconds**: 536
- **instance_type**: m7i.4xlarge
- **image_id**: ami-08688417b66e0c74d
- **retry_count**: 1
- **started_at**: 2026-12-01T17:37:06Z
- **outputs**:
  - **found**: ["reroute/out"]
  - **missing**: []

## Input

- **netlist**:
  - **name**: cryo_char_ctrl.gl.v
  - **sha256**: edba685c99d6f2383fbadfe49650551380d94787fb3e6564ed735a4ff9952551
- **request**:
  - **name**: request-par.json
  - **sha256**: 3a5077e1cdc8e10ffbeee3b057e5488d32acb33c695f8b64f4110f0e34c79f0f

## Route

- **core_area_um2**: 52074.5
- **cts_sinks**:
  - **clk**: 64
  - **ro_clk[0]**: 12
  - **ro_clk[1]**: 12
  - **ro_clk[2]**: 12
  - **ro_clk[3]**: 12
  - **ro_clk[4]**: 12
  - **ro_clk[5]**: 12
  - **ro_clk[6]**: 12
  - **ro_clk[7]**: 12
- **die_area_um2**: 62235.3
- **engine_version**: 26Q4-1310-g98c6045c72
- **global_connect**: true
- **klt_git_commit**: 4f24005b034d55051ddeded1510ef4b9d185554d
- **klt_matches_pin**: true
- **klt_version**: 0.9.3.dev5698+g4f24005b034d
- **openroad_matches_pin**: true
- **pdk**: open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7
- **pdk_matches_pin**: true
- **pdn**: true
- **pinned_openroad_version**: 26Q4-1310-g98c6045c72
- **placed_components**: 2858
- **placed_taps**: 450
- **route_drc_violation_count**: 0
- **shipped_dbu_um**: 0.001
- **source_dbu_um**: 0.0005
- **stage_reached**: route
- **status**: ok

## Drc

- **curated**:
  - **checked_rules**: 72
  - **pass**: true
  - **provenance**:
    - **input**: sha256:2b1fd8563c6215c2f8f0a3fafa420c5f30ab4c7809b6f489c7c3b878a24200cc
    - **klayout_version**: 0.30.14
    - **klt_git_commit**: 046ba74652fc096bd97071fc3237f7159dd40183
    - **klt_version**: 0.9.2
    - **pdk**: open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7
  - **status**: clean
  - **violation_count**: 0
- **klayout**:
  - **completed**: true
  - **klayout_binary**: /nix/store/3r0gkdjijcs04pg5rlz2wmfz0j3xpfp9-devshell-dir/bin/klayout
  - **provenance**:
    - **input**: sha256:2b1fd8563c6215c2f8f0a3fafa420c5f30ab4c7809b6f489c7c3b878a24200cc
    - **klayout_version**: 0.30.14
    - **klt_git_commit**: 046ba74652fc096bd97071fc3237f7159dd40183
    - **klt_version**: 0.9.2
    - **pdk**: open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7
  - **rule_counts**:
    - **DCF.1b**: 1
    - **M1.4**: 1
    - **M2.4**: 1
    - **M3.4**: 1
    - **M4.4**: 1
    - **M5.4**: 1
    - **MT.3**: 1
    - **PL.8**: 1
  - **status**: violations
  - **violation_count**: 8

## Lvs

- **error_count**: 0
- **instance_count**: 2858
- **mismatch_count**: 5
- **pass**: true
- **power_finding_count**: 0
- **power_status**: match
- **provenance**:
  - **input**: sha256:2b1fd8563c6215c2f8f0a3fafa420c5f30ab4c7809b6f489c7c3b878a24200cc
  - **klayout_version**: 0.30.14
  - **klt_git_commit**: 046ba74652fc096bd97071fc3237f7159dd40183
  - **klt_version**: 0.9.2
  - **pdk**: open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7
- **status**: match

## Erc

- **erc_finding_count**: 0
- **erc_status**: clean
- **islands**:
  - **VDD**: 1
  - **VSS**: 1
- **pass**: true
- **provenance**:
  - **input**: sha256:2b1fd8563c6215c2f8f0a3fafa420c5f30ab4c7809b6f489c7c3b878a24200cc
  - **klayout_version**: 0.30.14
  - **klt_git_commit**: 046ba74652fc096bd97071fc3237f7159dd40183
  - **klt_version**: 0.9.2
  - **pdk**: null

## Extraction

- **device_count**: 8042
- **net_count**: 3685
- **pass**: true
- **pin_count**: 194
- **provenance**:
  - **input**: sha256:2b1fd8563c6215c2f8f0a3fafa420c5f30ab4c7809b6f489c7c3b878a24200cc
  - **klayout_version**: 0.30.14
  - **klt_git_commit**: ab8e93cca745e3bda20a826fd41864eecd5bd9dd
  - **klt_version**: 0.9.3.dev4036+gab8e93cca745
  - **pdk**: open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7
- **status**: extracted

## Timing

- **pass**: true
- **timing**:
  - **engine_version**: 26Q4-1310-g98c6045c72
  - **provenance**:
    - **input**: sha256:2e8962c47e0e68ac515075a0ef60a39416f51afb96c7452cd69da889f5537725
    - **klayout_version**: 0.30.14
    - **klt_git_commit**: 046ba74652fc096bd97071fc3237f7159dd40183
    - **klt_version**: 0.9.2
    - **pdk**: open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7
  - **setup_violations**:
    - **ff_125C_3v60**: 0
    - **ff_n40C_3v60**: 0
    - **ss_125C_3v00**: 0
    - **ss_n40C_3v00**: 0
    - **tt_025C_3v30**: 0
  - **status**: ok
  - **worst_slack_ns**:
    - **ff_125C_3v60**: 5.77814
    - **ff_n40C_3v60**: 7.00185
    - **ss_125C_3v00**: 0.45205
    - **ss_n40C_3v00**: 3.33752
    - **tt_025C_3v30**: 5.08355
- **timing-stress**:
  - **engine_version**: 26Q4-1310-g98c6045c72
  - **provenance**:
    - **input**: sha256:2e8962c47e0e68ac515075a0ef60a39416f51afb96c7452cd69da889f5537725
    - **klayout_version**: 0.30.14
    - **klt_git_commit**: 046ba74652fc096bd97071fc3237f7159dd40183
    - **klt_version**: 0.9.2
    - **pdk**: open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7
  - **setup_violations**:
    - **ff_125C_3v60**: 0
    - **ff_n40C_3v60**: 0
    - **ss_125C_3v00**: 3
    - **ss_n40C_3v00**: 0
    - **tt_025C_3v30**: 0
  - **status**: ok
  - **worst_slack_ns**:
    - **ff_125C_3v60**: 5.27814
    - **ff_n40C_3v60**: 6.50185
    - **ss_125C_3v00**: -0.04795
    - **ss_n40C_3v00**: 2.83752
    - **tt_025C_3v30**: 4.58355

## Controller integration

- **named_terminals**: 194
- **openroad_binary**: 26Q4-1310-g98c6045c72
- **openroad_image**: null
- **pass**: true
- **supply_connections**:
  - **connected**:
    - **VDD**: VDD
    - **VSS**: VSS
  - **without_macro_grid**:
    - **VDD**: null
    - **VSS**: null

## Exit codes

- **controller**: 0
- **drc_curated**: 0
- **drc_klayout**: 3
- **erc**: 0
- **extract**: 0
- **lvs**: 0
- **replay**: 0
- **route**: 0
- **sta**: 0

## Artifacts

- [{"bytes": 2573, "path": "flow/controller-integration/evidence.json", "sha256": "81d10886f57963f984bf92d13829bcf62b49ddc7461b4fd8f8e71204daffea75"}, {"bytes": 96951, "path": "flow/readout/cryo_char_ctrl.asbuilt.v", "sha256": "b1852e31d8fa3506aff81805a347af6f3c7e280fac9ec2afa4a7d80e91307b89"}, {"bytes": 931614, "path": "flow/readout/cryo_char_ctrl.def", "sha256": "2e8962c47e0e68ac515075a0ef60a39416f51afb96c7452cd69da889f5537725"}, {"bytes": 1218764, "path": "flow/readout/cryo_char_ctrl.gds", "sha256": "2b1fd8563c6215c2f8f0a3fafa420c5f30ab4c7809b6f489c7c3b878a24200cc"}, {"bytes": 65796, "path": "flow/readout/cryo_char_ctrl.lef", "sha256": "d732df72173f26e7f6d3182520342acc3666e7467dc19a959075341c1fd4f2c5"}, {"bytes": 1205665, "path": "flow/readout/cryo_char_ctrl.spef", "sha256": "b7e92555be085f0cf0d0125a55ad3a3c673de4deaa6d4c83847382b8ae1aa0a0"}, {"bytes": 17833, "path": "flow/readout/drc-curated.json", "sha256": "35330ba2fbd7994f981b87a89eedc89c8abd16dd16224244377bd0639d897c31"}, {"bytes": 23135, "path": "flow/readout/drc-klayout.json", "sha256": "9c32f6b300e5e237737627469899e7cb1029c4101e6514ed51c08d77006e68ef"}, {"bytes": 7442, "path": "flow/readout/erc.report.json", "sha256": "c03669aded0b130558c0fedd8bfd36f740f7ba22a5dbcc6ae7216b3d5c348846"}, {"bytes": 1525, "path": "flow/readout/extraction.json", "sha256": "bbfcb71a745dee302d643b1c09b7ee14ac5058a6ffd87e307dba5ccd8cbd33e9"}, {"bytes": 148294, "path": "flow/readout/lvs.report.json", "sha256": "dd3d1e941d0c765bfdfb36152f88f42fee6345028724c51578072ef1d18c9e5b"}, {"bytes": 59718, "path": "flow/readout/pnr.report.json", "sha256": "820e4d32384f7f3d0d16035b6c31d5a1021be92be3d0568a9421f0666aecb29c"}, {"bytes": 1091, "path": "flow/readout/route.json", "sha256": "e6f69addbf89bb95025988853e609ce7c1368f908dbfe9fb97cb63beb045036a"}, {"bytes": 54793, "path": "flow/readout/timing-stress.report.json", "sha256": "4cb2205bf5a5b63089245f66a3fe8fd59fc09f9749b849ce19346418907c85aa"}, {"bytes": 54775, "path": "flow/readout/timing.report.json", "sha256": "4113a38c51f0538a8d9da8065b6d225fc886cb6dccae216d4c70dae12438cca0"}]

## Openroad version

- "26Q4-1310-g98c6045c72"

## Wall seconds

- **abstract LEF from the routed DEF**: 0
- **bootstrap: nix, the shuttle PDK, the tool record**: 0
- **check the PDK revision**: 0
- **collect the artifacts**: 0
- **controller integration: the five-macro floorplan**: 12
- **fetch the PDK (open_pdks 792ef67037d74c8c51811eab3ce23cf793491296)**: 77
- **fetch the route PDK (open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7) with Ciel**: 15
- **install nix 2.28.4**: 13
- **install the pinned klt revisions**: 64
- **klt drc: the native deck, in the dev shell for its klayout**: 32
- **klt drc: the released deck**: 13
- **klt erc and the open-contact control**: 8
- **klt extract: the pinned extractor**: 33
- **klt lvs and the two fault controls**: 41
- **klt route klt 0.9.3.dev5698+g4f24005b034d, signoff klt 0.9.2, extract klt 0.9.3.dev4036+gab8e93cca745**: 1
- **klt sta: the measured and the stressed case**: 11
- **record the image's OpenROAD**: 14
- **record the toolchain**: 3
- **replay: reproduce.py --reroute against the bytes just recorded**: 101
- **route: reproduce.py --record**: 98
- **summary: route 0, drc 0/3, lvs 0, erc 0, extract 0, sta 0, controller 0, replay 0**: 0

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

- [{"path": "console.log", "sha256": "89034edcdac2838a93394c140e9ce64be5fd4c58ef17cf4c0caa798385b9eeee", "bytes": 118490}, {"path": "harness.log", "sha256": "8e00e154fa1d912709dba6da8e1476a8494ba2cc6229ba1ec444fd128c35e7d4", "bytes": 3908}, {"path": "openroad-version.txt", "sha256": "31bc4e3849f4a5a75e4175a2dbab35e5e57bb440386377c76ff87e1aadd66cda", "bytes": 23}, {"path": "phases.txt", "sha256": "8cc8b22bda767bb1e3e66f8a7b7c1d0889ce298f1371d8be6d23ed30bdd42f5b", "bytes": 1611}, {"path": "reroute.json", "sha256": "21e039717d1535530f8664d0491010efffbd2ebbe1f1d57b9132361cbc7b286d", "bytes": 12166}, {"path": "run.json", "sha256": "70d567393434960223b9ce9ce7735fe9e02d160d094a02cf74bd82c405ceae0f", "bytes": 629}, {"path": "status.json", "sha256": "ce97629ed80e0aa15cef74fe6bb2bf6bb51da1d8ecd40860d579b3577eb04d5c", "bytes": 550}, {"path": "tools.json", "sha256": "0270ef58eca80921e8826b7507367f94f13ba1d8f0a37be77551323ecd57f668", "bytes": 739}]
