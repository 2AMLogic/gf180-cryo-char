# 20261204-101055-8eace96-five-macro-integration

**Status**: pass

## Created (UTC)

- "2026-12-04T10:10:55+00:00"

## Repo commit

- "8eace96ba1e5ae1a4341179dbb4f37eba8e0bdc0"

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

- "21e78066f4112c7c8ca765c135d8865cb986c89d329b5bdaba750b9c706cdfe1"

## Job

- **group**: cryo240-five-macro-precheck-20261204T091039Z
- **shard**: s00
- **state**: done
- **ok**: true
- **exit_code**: 0
- **failure_reason**: null
- **wall_seconds**: 3465
- **instance_type**: m7i.4xlarge
- **image_id**: ami-08688417b66e0c74d
- **retry_count**: 0
- **started_at**: 2026-12-04T09:11:47Z
- **outputs**:
  - **found**: ["precheck/out"]
  - **missing**: []

## Input

- **bytes**: 169841162
- **name**: five-macro-integration.gds
- **sha256**: b7d9956a6028427a4d05a774179bfd4df812e250bf9fabf51ecbcfc21eeae125

## Options

- **cob**: false
- **id**: FFFFFFFF
- **slot**: 1x1
- **threads**: 2
- **top**: chip_top
- **workers**: 8

## Tools

- **klayout**: KLayout 0.30.12
- **librelane**: 3.1.0.dev3
- **magic**: 8.3.677
- **nix**: nix (Nix) 2.28.4
- **openroad**: dcf36133a369abc8f3c5e5738cd4d82e4903c0e0
- **paths**:
  - **klayout**: /nix/store/pbq1kkpw4pyzsm582vz7jk2ayypzd2c0-devshell-dir/bin/klayout
  - **magic**: /nix/store/pbq1kkpw4pyzsm582vz7jk2ayypzd2c0-devshell-dir/bin/magic
  - **openroad**: /nix/store/pbq1kkpw4pyzsm582vz7jk2ayypzd2c0-devshell-dir/bin/openroad
  - **yosys**: /nix/store/pbq1kkpw4pyzsm582vz7jk2ayypzd2c0-devshell-dir/bin/yosys
- **python**: Python 3.13.13
- **yosys**: Yosys 0.69 (git sha1 9f75ca1f9834a39a863915b5dae0c7b1e33533bc, Release, Clang /nix/store/874j5xydsj6nr6i1zdrjvhln5gmxvvrr-clang-wrapper-21.1.8/bin/clang++ 21.1.8)

## PDK revision observed

- ["open_pdks 792ef67037d74c8c51811eab3ce23cf793491296"]

## Metrics

- **klayout__antenna_error__count**: 0
- **klayout__density_error__count**: 0
- **klayout__drc_error__count**: 0
- **klayout__zero_area_polygons__count**: 0
- **magic__drc_error__count**: 0

## Wall seconds

- **check the PDK revision**: 0
- **fetch the PDK (open_pdks 792ef67037d74c8c51811eab3ce23cf793491296)**: 67
- **install nix 2.28.4**: 11
- **precheck five-macro-integration.gds id=FFFFFFFF threads=2 workers=8 cob=0**: 3384
- **record the toolchain**: 3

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

## Run tag

- "RUN_2026-12-04_09-13-08"

## Evidence

- [{"path": "console.log", "sha256": "92eae1bb84630b71d28217679ac6950eda27aa4cf4e468212c03e01658c17b8e", "bytes": 9098717}, {"path": "flow/01-klayout-readlayout/config.json", "sha256": "06e0416b97048019cf00373cd7e9e096eef604615491a8d9ad2833f93e730ec1", "bytes": 12283}, {"path": "flow/01-klayout-readlayout/klayout-readlayout.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/01-klayout-readlayout/klayout-readlayout.process_stats.json", "sha256": "87a68580cc88f5f5efe3178cb69d511df3e7ffc6f70158378945efb75559f5c0", "bytes": 504}, {"path": "flow/01-klayout-readlayout/runtime.txt", "sha256": "e09e09ad02203f04e642582332b556b6879c924af3a25a34b0674a7d5e4eeb89", "bytes": 12}, {"path": "flow/01-klayout-readlayout/state_in.json", "sha256": "8bbbb272fcbae1f9f875f02f7fae97bb73751ce58d1f651e21b7928aaf9cee9d", "bytes": 21}, {"path": "flow/01-klayout-readlayout/state_out.json", "sha256": "5a3d3c395352e60570750663463ed79be9119a3dd0a9a12563bc7677b501756b", "bytes": 183}, {"path": "flow/02-klayout-checktoplevel/config.json", "sha256": "f930f800d76586fa3c812a332b75e6c221b0eaf63f2319421af4d3069f93a20b", "bytes": 12640}, {"path": "flow/02-klayout-checktoplevel/klayout-checktoplevel.log", "sha256": "d4abaa52c207672c6c909d0c4edbfbace7127bed0c237dac7334c136f2e4aff8", "bytes": 198}, {"path": "flow/02-klayout-checktoplevel/klayout-checktoplevel.process_stats.json", "sha256": "e80932d5690df37304302487b68abd920387503a4aa89ba8010dc50c9720541c", "bytes": 504}, {"path": "flow/02-klayout-checktoplevel/runtime.txt", "sha256": "e56822e6f7ee0b6f20e3a5081977aba7496741aa6a33bdc13f8aae9d6d281eaa", "bytes": 12}, {"path": "flow/02-klayout-checktoplevel/state_in.json", "sha256": "5a3d3c395352e60570750663463ed79be9119a3dd0a9a12563bc7677b501756b", "bytes": 183}, {"path": "flow/02-klayout-checktoplevel/state_out.json", "sha256": "5a3d3c395352e60570750663463ed79be9119a3dd0a9a12563bc7677b501756b", "bytes": 183}, {"path": "flow/03-klayout-checksize/config.json", "sha256": "5756f220ad890801026f730cad22866bd610c32813b46457d983d381ff26e13c", "bytes": 12204}, {"path": "flow/03-klayout-checksize/klayout-checksize.log", "sha256": "044bfe1854e73877262598d84a95b90f126f0377f375e28c96c221ce497e7154", "bytes": 170}, {"path": "flow/03-klayout-checksize/klayout-checksize.process_stats.json", "sha256": "a25eb3aa4aa4f029c26cdc85ed21fec4e6ced5a4c18dd035c81db8b13f2807cd", "bytes": 490}, {"path": "flow/03-klayout-checksize/runtime.txt", "sha256": "d02e6644cdd0985074ea4410d5019a4268ba06fbc3d268f89bff2be05ee6a336", "bytes": 12}, {"path": "flow/03-klayout-checksize/state_in.json", "sha256": "5a3d3c395352e60570750663463ed79be9119a3dd0a9a12563bc7677b501756b", "bytes": 183}, {"path": "flow/03-klayout-checksize/state_out.json", "sha256": "5a3d3c395352e60570750663463ed79be9119a3dd0a9a12563bc7677b501756b", "bytes": 183}, {"path": "flow/04-klayout-generateid/config.json", "sha256": "5140091275c97d540d58d4eef5e07fd311878d09cbf4433837f222a0502f71a1", "bytes": 12205}, {"path": "flow/04-klayout-generateid/klayout-generateid.log", "sha256": "79fd3dc1f0c441ee253d170b1ec798196baf6ac31c67d0f95b98ab80a6da2824", "bytes": 1835}, {"path": "flow/04-klayout-generateid/klayout-generateid.process_stats.json", "sha256": "7c2da6c1097924120700eb696489a815e288f7663355f21568f759d5bef9bd5c", "bytes": 503}, {"path": "flow/04-klayout-generateid/runtime.txt", "sha256": "edca39f3d87fb6c8284ff5734584266f2b0f3c14e040b0dddde6196c8201e38e", "bytes": 12}, {"path": "flow/04-klayout-generateid/state_in.json", "sha256": "5a3d3c395352e60570750663463ed79be9119a3dd0a9a12563bc7677b501756b", "bytes": 183}, {"path": "flow/04-klayout-generateid/state_out.json", "sha256": "8ac15725667eb7681baca88fa41a7677e46b0bdeb92fd80f93bce996c5803284", "bytes": 183}, {"path": "flow/05-klayout-render/config.json", "sha256": "a4a993361493fafc0d5560df060b4476f2510c5a72b2e756d6386f0935be7800", "bytes": 12881}, {"path": "flow/05-klayout-render/klayout-render.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/05-klayout-render/klayout-render.process_stats.json", "sha256": "c8453f2b622543ca024784d6e2653c54bc0acae55914815e8049384131726142", "bytes": 496}, {"path": "flow/05-klayout-render/runtime.txt", "sha256": "cf2cc7076a5ff5451d5f85c2b0318e474a2bf14744bee26fc0df390c0e473fa0", "bytes": 12}, {"path": "flow/05-klayout-render/state_in.json", "sha256": "8ac15725667eb7681baca88fa41a7677e46b0bdeb92fd80f93bce996c5803284", "bytes": 183}, {"path": "flow/05-klayout-render/state_out.json", "sha256": "93495ad6f309187704274c93a814b4c83f96247fa523ac9d69bdfd4791400bad", "bytes": 344}, {"path": "flow/06-klayout-density/config.json", "sha256": "73da7bac5bfa70def1dfa24bca7558a1878b2b6dc730151f23f985cf55a52932", "bytes": 12979}, {"path": "flow/06-klayout-density/klayout-density.log", "sha256": "d84d7d44000ffd7b928b81b510764c4dfbb38d676f8d21ee4e21b7de0223ddc6", "bytes": 11411}, {"path": "flow/06-klayout-density/klayout-density.process_stats.json", "sha256": "c7439ad0bd873bc6d771b69b630e2a41488864af202b8e52dabe401a7621ff27", "bytes": 501}, {"path": "flow/06-klayout-density/reports/density.klayout.json", "sha256": "985cc131e7b4867a77403682d07e0a7345570015cfe8f148b96a80c5d63912f4", "bytes": 35}, {"path": "flow/06-klayout-density/runtime.txt", "sha256": "7688fc240a26f4426fefa3e94e8223bfafd43823c8b0838b2d21c9900cf982dd", "bytes": 12}, {"path": "flow/06-klayout-density/state_in.json", "sha256": "93495ad6f309187704274c93a814b4c83f96247fa523ac9d69bdfd4791400bad", "bytes": 344}, {"path": "flow/06-klayout-density/state_out.json", "sha256": "6475e4670992530ce003c441c0a46a520b5c9fba2035f23aa86277e717d722ec", "bytes": 392}, {"path": "flow/06-klayout-density/xml_drc_report_to_json.log", "sha256": "3bcf612aebee78620e3adf6ce86d9bf59ea1b2cad857b6b43c50fe1262d405d0", "bytes": 45}, {"path": "flow/06-klayout-density/xml_drc_report_to_json.process_stats.json", "sha256": "443e8f70e97373999c59e590ff2d8ce0cc33715b92350579da48556e473fc840", "bytes": 500}, {"path": "flow/07-checker-klayoutdensity/config.json", "sha256": "d50bc1e9e67ac2c169479d97ebf7b4a0b954a1290fee421da570a3c58c4f19f5", "bytes": 12179}, {"path": "flow/07-checker-klayoutdensity/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/07-checker-klayoutdensity/state_in.json", "sha256": "6475e4670992530ce003c441c0a46a520b5c9fba2035f23aa86277e717d722ec", "bytes": 392}, {"path": "flow/07-checker-klayoutdensity/state_out.json", "sha256": "6475e4670992530ce003c441c0a46a520b5c9fba2035f23aa86277e717d722ec", "bytes": 392}, {"path": "flow/08-klayout-zeroareapolygons/config.json", "sha256": "0aca8e37773f5db53fe42b44f6668a37bc7fdf52f5f9b1a3aa3f21196cc68d20", "bytes": 12643}, {"path": "flow/08-klayout-zeroareapolygons/klayout-zeroareapolygons.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/08-klayout-zeroareapolygons/klayout-zeroareapolygons.process_stats.json", "sha256": "c9ce737a439ae55da9cf431d66597b396d3a7351d61905ea2491459e864e0bae", "bytes": 500}, {"path": "flow/08-klayout-zeroareapolygons/reports/density.klayout.json", "sha256": "1bc67c54a19f9d3954cf27d1493a55e61364fa13fb630f4c26cdd99cf2fdbb34", "bytes": 1165}, {"path": "flow/08-klayout-zeroareapolygons/runtime.txt", "sha256": "73f3ae466a1c796627aeb46ec7d90500270316ad5db89bfdbb515dac6577efa5", "bytes": 12}, {"path": "flow/08-klayout-zeroareapolygons/state_in.json", "sha256": "6475e4670992530ce003c441c0a46a520b5c9fba2035f23aa86277e717d722ec", "bytes": 392}, {"path": "flow/08-klayout-zeroareapolygons/state_out.json", "sha256": "4118bcf7283a5e336005604141a14e51cab70beae4014b9d30e728588a14b18d", "bytes": 441}, {"path": "flow/08-klayout-zeroareapolygons/xml_drc_report_to_json.log", "sha256": "c053120105c6f8695d73d28e61f4c1686f5f4e77d76539794f37c740e982f319", "bytes": 50}, {"path": "flow/08-klayout-zeroareapolygons/xml_drc_report_to_json.process_stats.json", "sha256": "e7cb7e6ab17e0e45f4346355fa7373ca0cb9ca04d211d93c2b9f6973ac05b8d4", "bytes": 500}, {"path": "flow/09-checker-klayoutzeroareapolygons/config.json", "sha256": "e99112de08efecc9248c9c1d0980afb64ef195b4fcb14dc8c818015bddbccfd0", "bytes": 12199}, {"path": "flow/09-checker-klayoutzeroareapolygons/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/09-checker-klayoutzeroareapolygons/state_in.json", "sha256": "4118bcf7283a5e336005604141a14e51cab70beae4014b9d30e728588a14b18d", "bytes": 441}, {"path": "flow/09-checker-klayoutzeroareapolygons/state_out.json", "sha256": "4118bcf7283a5e336005604141a14e51cab70beae4014b9d30e728588a14b18d", "bytes": 441}, {"path": "flow/10-klayout-antenna/config.json", "sha256": "73771084da3218ef8f0e24fd1331e07a2ed7e8eb43feab1b150b20b6e7ba15ce", "bytes": 12942}, {"path": "flow/10-klayout-antenna/klayout-antenna.log", "sha256": "592864a687270d753cdfb52fd5a7f7ee6801460c04d142009386b02a7a9559da", "bytes": 14223}, {"path": "flow/10-klayout-antenna/klayout-antenna.process_stats.json", "sha256": "c0fd94e4961f8b058e547362c781439ac503252979ea88fbc61df26e58079092", "bytes": 500}, {"path": "flow/10-klayout-antenna/reports/antenna.klayout.json", "sha256": "b8f0d6b13e7893dd6c578efe8f3c18c60ae6dfeea2b3d38d564291c25a0836a9", "bytes": 659}, {"path": "flow/10-klayout-antenna/runtime.txt", "sha256": "e324ffbb7bcce230e2f016fead6d70a8cc42b427d7b84c3afccf728f50491821", "bytes": 12}, {"path": "flow/10-klayout-antenna/state_in.json", "sha256": "4118bcf7283a5e336005604141a14e51cab70beae4014b9d30e728588a14b18d", "bytes": 441}, {"path": "flow/10-klayout-antenna/state_out.json", "sha256": "09905b6c3eb0c1faf261de6d6b3069209260b15cbc117395cfbee7e7d37b13a5", "bytes": 485}, {"path": "flow/10-klayout-antenna/xml_drc_report_to_json.log", "sha256": "26254726d4a247299fe7d8676612dc18541e96e27fed4de27f9c8eee8bc059cb", "bytes": 45}, {"path": "flow/10-klayout-antenna/xml_drc_report_to_json.process_stats.json", "sha256": "24334200e4571adfc5284a7a39422ca3c04d8932b76636cd9541126823f9102d", "bytes": 500}, {"path": "flow/11-checker-klayoutantenna/config.json", "sha256": "a053760b60c38e0fe933653a7bef87ae1fcd67d201dd54fda78713d9b05e47c0", "bytes": 12179}, {"path": "flow/11-checker-klayoutantenna/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/11-checker-klayoutantenna/state_in.json", "sha256": "09905b6c3eb0c1faf261de6d6b3069209260b15cbc117395cfbee7e7d37b13a5", "bytes": 485}, {"path": "flow/11-checker-klayoutantenna/state_out.json", "sha256": "09905b6c3eb0c1faf261de6d6b3069209260b15cbc117395cfbee7e7d37b13a5", "bytes": 485}, {"path": "flow/12-magic-drc/config.json", "sha256": "64edaba93ab79a2cdf2ba1d1bd578fd0970db873c78f9dcac7051b153ef29e9b", "bytes": 104492}, {"path": "flow/12-magic-drc/magic-drc.process_stats.json", "sha256": "dece177a3023bcdee6c24d958d79b3bfd3ef118d0c3653eaf22700b50c483f43", "bytes": 500}, {"path": "flow/12-magic-drc/reports/drc.magic.rpt", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/12-magic-drc/runtime.txt", "sha256": "1c4d6aa349024bf996a592158beae82dbd401fe5a3e41d27882f3e59b243c6b8", "bytes": 12}, {"path": "flow/12-magic-drc/state_in.json", "sha256": "09905b6c3eb0c1faf261de6d6b3069209260b15cbc117395cfbee7e7d37b13a5", "bytes": 485}, {"path": "flow/12-magic-drc/state_out.json", "sha256": "6593c7f082dc8fb93f26bc37bc67cf22636f6a704eae0adaaf1d6bce20f0f5b4", "bytes": 523}, {"path": "flow/13-checker-magicdrc/config.json", "sha256": "b9bf966922952b658a9877927febc7ee62291a88876c461d463bd211c6524558", "bytes": 12168}, {"path": "flow/13-checker-magicdrc/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/13-checker-magicdrc/state_in.json", "sha256": "6593c7f082dc8fb93f26bc37bc67cf22636f6a704eae0adaaf1d6bce20f0f5b4", "bytes": 523}, {"path": "flow/13-checker-magicdrc/state_out.json", "sha256": "6593c7f082dc8fb93f26bc37bc67cf22636f6a704eae0adaaf1d6bce20f0f5b4", "bytes": 523}, {"path": "flow/14-klayout-drc/config.json", "sha256": "5fe73184027dd69304d8dda661ff10f037a2641e377c0df0fe6d832d4628fba0", "bytes": 12979}, {"path": "flow/14-klayout-drc/klayout-drc.log", "sha256": "3666132a95e6358a9b3fd848d49c4e53b5730f6eb96e14875633880a6ff106b6", "bytes": 97361}, {"path": "flow/14-klayout-drc/klayout-drc.process_stats.json", "sha256": "5553bb446c4604094d135dbde307b7727c74d8bd0c6b4875b1a52d200112a126", "bytes": 497}, {"path": "flow/14-klayout-drc/reports/drc.klayout.json", "sha256": "9101fc9701ec64dd0268e8249f4b125fba604bf57058eced2ed56e40d76de8fb", "bytes": 14310}, {"path": "flow/14-klayout-drc/runtime.txt", "sha256": "cc1655fd9a147fb121ac70597a68ce10608fab0739286fbbd0acf8d63e8a377d", "bytes": 12}, {"path": "flow/14-klayout-drc/state_in.json", "sha256": "6593c7f082dc8fb93f26bc37bc67cf22636f6a704eae0adaaf1d6bce20f0f5b4", "bytes": 523}, {"path": "flow/14-klayout-drc/state_out.json", "sha256": "9ae0978041fbc3299568afbf50ec400e77e44cc48f93164101863108b5175d85", "bytes": 563}, {"path": "flow/14-klayout-drc/xml_drc_report_to_json.log", "sha256": "d145c58244c876c4aca168707ecf2096ffe222eb25210e8ed44702961da6082a", "bytes": 41}, {"path": "flow/14-klayout-drc/xml_drc_report_to_json.process_stats.json", "sha256": "3bc285bb7097c9580b6af30cefe6ebb3f77f8b3186d896985f7722ce8345a795", "bytes": 475}, {"path": "flow/15-checker-klayoutdrc/config.json", "sha256": "ed365fd38a741556d650047bd5ad6a7a79451e00543599c81d21e153177a479d", "bytes": 12171}, {"path": "flow/15-checker-klayoutdrc/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/15-checker-klayoutdrc/state_in.json", "sha256": "9ae0978041fbc3299568afbf50ec400e77e44cc48f93164101863108b5175d85", "bytes": 563}, {"path": "flow/15-checker-klayoutdrc/state_out.json", "sha256": "9ae0978041fbc3299568afbf50ec400e77e44cc48f93164101863108b5175d85", "bytes": 563}, {"path": "flow/16-klayout-writelayout/config.json", "sha256": "caccd7cac7aaa698b46b2ec618f50c52cbb081fab933153f2120bcf46bba0f4e", "bytes": 12172}, {"path": "flow/16-klayout-writelayout/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/16-klayout-writelayout/state_in.json", "sha256": "9ae0978041fbc3299568afbf50ec400e77e44cc48f93164101863108b5175d85", "bytes": 563}, {"path": "flow/16-klayout-writelayout/state_out.json", "sha256": "9ae0978041fbc3299568afbf50ec400e77e44cc48f93164101863108b5175d85", "bytes": 563}, {"path": "flow/error.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/final/metrics.json", "sha256": "6c3a79b2fcd586e74d2ec512994da1d45bf4b676331a2c46a96dbd2ad8c3fbab", "bytes": 197}, {"path": "flow/flow.log", "sha256": "4ccd90bd7a79dbc4b21335c13ad1dec53288e132ec7c313153b2c2dcab7901cc", "bytes": 4647}, {"path": "flow/resolved.json", "sha256": "c8d0175121056f2fc94decb3f73b4b43885d3b592015d1f6a90a8d397b063f22", "bytes": 106755}, {"path": "flow/warning.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow-files.txt", "sha256": "3607023e4f2231afd4ecca5039e87b9522bc6e65dd5a9a756d8f54d096fe1c34", "bytes": 5487}, {"path": "harness.log", "sha256": "9903a623578be9d18e7f66a174419f6049d76ce713cc1808175aaa17f89381d9", "bytes": 2403}, {"path": "phases.txt", "sha256": "88ec164387bcaf6d84ae2ebb1ab8385eeb92857a120d2e185427da87ea70b214", "bytes": 418}, {"path": "precheck.json", "sha256": "968b77b244c590201ccad7eca4cdb80ca0544d9df55e12ab88d17760ca851f4a", "bytes": 3949}, {"path": "run.json", "sha256": "de0de53aa2c50e54c7457c7b9ac2dfeb00b3c81c7503a4628d1e19bcd5d78979", "bytes": 632}, {"path": "status.json", "sha256": "1218ca2811b2f72fb4d1908f92f9ffba7b6557a1c4ce553e68a1733b07481bbb", "bytes": 563}, {"path": "tools.json", "sha256": "bac59f9462caf1cf38d5290b235ff28496be76d2afefebe601c3369f1a7902f3", "bytes": 739}]
