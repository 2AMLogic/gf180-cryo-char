# 20261201-162337-a6b98ab-readout

**Status**: pass

## Created (UTC)

- "2026-12-01T16:23:37+00:00"

## Repo commit

- "a6b98abfde2a0d39baa26898bca6e2d250bc3752"

## Pins

- **die**:
  - **dbu_um**: 0.001
  - **height_um**: 5122
  - **slot**: 1x1
  - **top**: chip_top
  - **width_um**: 3932
- **klayout_package_min**: 0.30
- **klt_install**: git+https://github.com/2AMLogic/klayout-tools@046ba74652fc096bd97071fc3237f7159dd40183
- **klt_last_verified_commit**: 046ba74652fc096bd97071fc3237f7159dd40183
- **klt_required_commands**: ["drc", "stats", "cells", "diff", "artifact", "gen", "extract", "lvs", "socket-check", "lef-abstract"]
- **nix**:
  - **sha256**: 06016b9166b4461c331969df803d86a0f9781d783c443adfd2067560c8a2bab5
  - **url**: https://releases.nixos.org/nix/nix-2.28.4/nix-2.28.4-x86_64-linux.tar.xz
  - **version**: 2.28.4
- **reroute**:
  - **klayout_package**: 0.30.14
  - **klt_extract_commit**: ab8e93cca745e3bda20a826fd41864eecd5bd9dd
  - **klt_route_commit**: 4f24005b034d55051ddeded1510ef4b9d185554d
  - **klt_route_version**: 0.9.3.dev5698+g4f24005b034d
  - **openroad_version**: 26Q4-1310-g98c6045c72
  - **route_pdk_open_pdks_commit**: f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7
- **wafer_space**:
  - **pdk**:
    - **delivered_by**: ciel
    - **name**: gf180mcuD
    - **open_pdks_commit**: 792ef67037d74c8c51811eab3ce23cf793491296
  - **precheck**:
    - **commit**: 9b4e7dab6af073d02b81ecc368069540d2f67db9
    - **repo**: https://github.com/wafer-space/gf180mcu-precheck
  - **template**:
    - **commit**: d99f6e1ba14e549e80d5d83e113fbd82ed37ed5c
    - **pad**: gf180mcu_fd_io
    - **repo**: https://github.com/wafer-space/gf180mcu-project-template
    - **scl**: gf180mcu_fd_sc_mcu7t5v0
    - **slot**: 1x1
    - **sram**: gf180mcu_fd_ip_sram
    - **target**: librelane-condensed

## Source tarball SHA-256

- "80c8f7327644664faff84b74bef2238a6d8999bf009a0939411dae46ae83aec1"

## Job

- **group**: cryo123-reroute-20261201T161454Z
- **shard**: s00
- **state**: done
- **ok**: true
- **exit_code**: 0
- **failure_reason**: null
- **wall_seconds**: 421
- **instance_type**: m7i.4xlarge
- **image_id**: ami-08688417b66e0c74d
- **retry_count**: 0
- **started_at**: 2026-12-01T16:16:02Z
- **outputs**:
  - **found**: ["reroute/out"]
  - **missing**: []

## Input

- **mim_lef**:
  - **bytes**: 6148
  - **name**: mim_kelvin.lef
  - **sha256**: 885586bdedc93ed69ae53b7a75a382317edf2ce7d913fc5492858c5f505466a0
- **netlist**:
  - **bytes**: 80786
  - **name**: cryo_char_ctrl.gl.v
  - **sha256**: edba685c99d6f2383fbadfe49650551380d94787fb3e6564ed735a4ff9952551
- **request**:
  - **bytes**: 1752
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
- **route**: 0
- **sta**: 0

## Artifacts

- [{"bytes": 2573, "path": "flow/controller-integration/evidence.json", "sha256": "81d10886f57963f984bf92d13829bcf62b49ddc7461b4fd8f8e71204daffea75"}, {"bytes": 96951, "path": "flow/readout/cryo_char_ctrl.asbuilt.v", "sha256": "b1852e31d8fa3506aff81805a347af6f3c7e280fac9ec2afa4a7d80e91307b89"}, {"bytes": 931614, "path": "flow/readout/cryo_char_ctrl.def", "sha256": "2e8962c47e0e68ac515075a0ef60a39416f51afb96c7452cd69da889f5537725"}, {"bytes": 1218764, "path": "flow/readout/cryo_char_ctrl.gds", "sha256": "2b1fd8563c6215c2f8f0a3fafa420c5f30ab4c7809b6f489c7c3b878a24200cc"}, {"bytes": 65796, "path": "flow/readout/cryo_char_ctrl.lef", "sha256": "d732df72173f26e7f6d3182520342acc3666e7467dc19a959075341c1fd4f2c5"}, {"bytes": 1205665, "path": "flow/readout/cryo_char_ctrl.spef", "sha256": "b7e92555be085f0cf0d0125a55ad3a3c673de4deaa6d4c83847382b8ae1aa0a0"}, {"bytes": 17833, "path": "flow/readout/drc-curated.json", "sha256": "35330ba2fbd7994f981b87a89eedc89c8abd16dd16224244377bd0639d897c31"}, {"bytes": 23135, "path": "flow/readout/drc-klayout.json", "sha256": "5d3f2721468c1c2789512ee4334e07bda9485ff5001c3e74d63a514b145c770e"}, {"bytes": 7442, "path": "flow/readout/erc.report.json", "sha256": "c03669aded0b130558c0fedd8bfd36f740f7ba22a5dbcc6ae7216b3d5c348846"}, {"bytes": 1525, "path": "flow/readout/extraction.json", "sha256": "bbfcb71a745dee302d643b1c09b7ee14ac5058a6ffd87e307dba5ccd8cbd33e9"}, {"bytes": 148294, "path": "flow/readout/lvs.report.json", "sha256": "dd3d1e941d0c765bfdfb36152f88f42fee6345028724c51578072ef1d18c9e5b"}, {"bytes": 59718, "path": "flow/readout/pnr.report.json", "sha256": "b27f5879a6c2ecaf548126235bde2085633b51806a162bf56b4ba9f1531d26a9"}, {"bytes": 1091, "path": "flow/readout/route.json", "sha256": "e6f69addbf89bb95025988853e609ce7c1368f908dbfe9fb97cb63beb045036a"}, {"bytes": 54793, "path": "flow/readout/timing-stress.report.json", "sha256": "976f6b731fe51c5fd178af2e539c4dac0d42acad493fd599a97f43318cf759d5"}, {"bytes": 54775, "path": "flow/readout/timing.report.json", "sha256": "54e58c394a28ba9df2fa64a2f01638abeb4bf10ba0f94957c4987a556df23c2d"}]

## Openroad version

- "26Q4-1310-g98c6045c72"

## Wall seconds

- **abstract LEF from the routed DEF**: 0
- **bootstrap: nix, the shuttle PDK, the tool record**: 0
- **check the PDK revision**: 0
- **collect the artifacts**: 0
- **controller integration: the five-macro floorplan**: 11
- **fetch the PDK (open_pdks 792ef67037d74c8c51811eab3ce23cf793491296)**: 73
- **fetch the route PDK (open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7) with Ciel**: 21
- **install nix 2.28.4**: 11
- **install the pinned klt revisions**: 60
- **klt drc: the native deck, in the dev shell for its klayout**: 29
- **klt drc: the released deck**: 13
- **klt erc and the open-contact control**: 7
- **klt extract: the pinned extractor**: 31
- **klt lvs and the two fault controls**: 40
- **klt route klt 0.9.3.dev5698+g4f24005b034d, signoff klt 0.9.2, extract klt 0.9.3.dev4036+gab8e93cca745**: 1
- **klt sta: the measured and the stressed case**: 9
- **record the image's OpenROAD**: 15
- **record the toolchain**: 2
- **route: reproduce.py --record**: 98
- **summary: route 0, drc 0/3, lvs 0, erc 0, extract 0, sta 0, controller 0**: 0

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

- [{"path": "console.log", "sha256": "ade6d725b2fe2e0815e4f1cb7ec4042de3139967915ad6ab80e2a58a3717fb4a", "bytes": 118452}, {"path": "harness.log", "sha256": "48de657b548433792c0c605bec1a26802b66cb84cd049b78142d9b6cda0acb2b", "bytes": 3801}, {"path": "openroad-version.txt", "sha256": "31bc4e3849f4a5a75e4175a2dbab35e5e57bb440386377c76ff87e1aadd66cda", "bytes": 23}, {"path": "phases.txt", "sha256": "6e6c9e8d5f3020e49fb35fa65aa982448497f51ae4bc858c5cd53f52ef474539", "bytes": 1506}, {"path": "reroute.json", "sha256": "c63b6c6881d1ad25ad3ff515ee46f0b5b9b0b9d3ec6d14a68003e639014404eb", "bytes": 12042}, {"path": "run.json", "sha256": "d5ed0e2f57e8d2a947c4a805eb416ac47e1c99dc2dbc0bf9fc27325e46e104be", "bytes": 629}, {"path": "status.json", "sha256": "f936b5916fedf1b15a6bcddf38a12e8acc5cd308c01de66c2f24edfe886b399d", "bytes": 550}, {"path": "tools.json", "sha256": "0270ef58eca80921e8826b7507367f94f13ba1d8f0a37be77551323ecd57f668", "bytes": 739}]
