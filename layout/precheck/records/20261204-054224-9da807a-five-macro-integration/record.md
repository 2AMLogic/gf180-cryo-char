# 20261204-054224-9da807a-five-macro-integration

**Status**: pass

## Created (UTC)

- "2026-12-04T05:42:24+00:00"

## Repo commit

- "9da807a019b4b5f586c2c9b3223219de9ec2af4b"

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

- "81fec5a4946bc7b078eae325b166d3f924243761cd8ebf481d7e1fe6dc4caa3b"

## Job

- **group**: cryo93-five-macro-precheck-20261203T054418Z
- **shard**: s00
- **state**: done
- **ok**: true
- **exit_code**: 0
- **failure_reason**: null
- **wall_seconds**: 3344
- **instance_type**: m7i.4xlarge
- **image_id**: ami-08688417b66e0c74d
- **retry_count**: 1
- **started_at**: 2026-12-03T07:36:46Z
- **outputs**:
  - **found**: ["precheck/out"]
  - **missing**: []

## Input

- **bytes**: 170913636
- **name**: five-macro-integration.gds
- **sha256**: aed691199835bad60b66e0e079a003b3e5e91d0cb6443e4472fedd6c05c79f18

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
- **fetch the PDK (open_pdks 792ef67037d74c8c51811eab3ce23cf793491296)**: 71
- **install nix 2.28.4**: 11
- **precheck five-macro-integration.gds id=FFFFFFFF threads=2 workers=8 cob=0**: 3260
- **record the toolchain**: 2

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

- "RUN_2026-12-03_07-38-11"

## Evidence

- [{"path": "console.log", "sha256": "fb5e04828991c24a3736678227abfabdc22875471f264ffcc927963f8fdbd9fd", "bytes": 9271893}, {"path": "flow/01-klayout-readlayout/config.json", "sha256": "feff0ecd24ecc4b80b79a0cd7f4790b2d86809eae5d7afe504b5534c79d86aee", "bytes": 12239}, {"path": "flow/01-klayout-readlayout/klayout-readlayout.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/01-klayout-readlayout/klayout-readlayout.process_stats.json", "sha256": "23675f98ddb5a5c38cc591891dca16e8fb102ddc1b7852b7bc99e7819d0fee09", "bytes": 504}, {"path": "flow/01-klayout-readlayout/runtime.txt", "sha256": "58b233c1aa9ce6af4e3f660c0de325b38e82d6a4958b111cb3459f773495e1b1", "bytes": 12}, {"path": "flow/01-klayout-readlayout/state_in.json", "sha256": "8bbbb272fcbae1f9f875f02f7fae97bb73751ce58d1f651e21b7928aaf9cee9d", "bytes": 21}, {"path": "flow/01-klayout-readlayout/state_out.json", "sha256": "8b62a81876695f8b9b8d09b1714d5bed6f2d51a2eed25d3b2eede0f0cc411ff7", "bytes": 182}, {"path": "flow/02-klayout-checktoplevel/config.json", "sha256": "0028b3f116ad68fdad5d6bdd9c07145fc7970bbf1bede3283c09ab5d6b693922", "bytes": 12594}, {"path": "flow/02-klayout-checktoplevel/klayout-checktoplevel.log", "sha256": "4ebd65461afa7921a781e9456ba6f02daa939e34434ffd1b8c439986582c6252", "bytes": 197}, {"path": "flow/02-klayout-checktoplevel/klayout-checktoplevel.process_stats.json", "sha256": "c1ed439de70762fc809d370f883a7736391ac2e83d606b66c05d03d66d43d1b2", "bytes": 504}, {"path": "flow/02-klayout-checktoplevel/runtime.txt", "sha256": "5c556c7a9c743ed101ede38cfa26a518fa9102b750d1238dbd2da05b0158c0b7", "bytes": 12}, {"path": "flow/02-klayout-checktoplevel/state_in.json", "sha256": "8b62a81876695f8b9b8d09b1714d5bed6f2d51a2eed25d3b2eede0f0cc411ff7", "bytes": 182}, {"path": "flow/02-klayout-checktoplevel/state_out.json", "sha256": "8b62a81876695f8b9b8d09b1714d5bed6f2d51a2eed25d3b2eede0f0cc411ff7", "bytes": 182}, {"path": "flow/03-klayout-checksize/config.json", "sha256": "946a05de4b254ebbbae2b160df8c2d97f42d2833b49a26a7c88635dd79ad6028", "bytes": 12161}, {"path": "flow/03-klayout-checksize/klayout-checksize.log", "sha256": "044bfe1854e73877262598d84a95b90f126f0377f375e28c96c221ce497e7154", "bytes": 170}, {"path": "flow/03-klayout-checksize/klayout-checksize.process_stats.json", "sha256": "f4d64b2b0c36ef87732cfa6b620e66015db84fa5f13f6afae5580a5a86f9bf3a", "bytes": 478}, {"path": "flow/03-klayout-checksize/runtime.txt", "sha256": "d02e6644cdd0985074ea4410d5019a4268ba06fbc3d268f89bff2be05ee6a336", "bytes": 12}, {"path": "flow/03-klayout-checksize/state_in.json", "sha256": "8b62a81876695f8b9b8d09b1714d5bed6f2d51a2eed25d3b2eede0f0cc411ff7", "bytes": 182}, {"path": "flow/03-klayout-checksize/state_out.json", "sha256": "8b62a81876695f8b9b8d09b1714d5bed6f2d51a2eed25d3b2eede0f0cc411ff7", "bytes": 182}, {"path": "flow/04-klayout-generateid/config.json", "sha256": "aa34e7406340e4d47c1f9bcc7e57530b2cdaa1f66bab008a1158552867476e0a", "bytes": 12162}, {"path": "flow/04-klayout-generateid/klayout-generateid.log", "sha256": "79fd3dc1f0c441ee253d170b1ec798196baf6ac31c67d0f95b98ab80a6da2824", "bytes": 1835}, {"path": "flow/04-klayout-generateid/klayout-generateid.process_stats.json", "sha256": "05e32ee6dd1aff5d44982d88cc238470ba1a389f9ec7c058d6aaa3e252f5714b", "bytes": 504}, {"path": "flow/04-klayout-generateid/runtime.txt", "sha256": "7cc12d5b7f8c92b4afb77ee528e2ea5104770ca84f3863a4eb1c3318b6dc8c06", "bytes": 12}, {"path": "flow/04-klayout-generateid/state_in.json", "sha256": "8b62a81876695f8b9b8d09b1714d5bed6f2d51a2eed25d3b2eede0f0cc411ff7", "bytes": 182}, {"path": "flow/04-klayout-generateid/state_out.json", "sha256": "4aa998faefa8c03a457675f49d2a520fc0a6bce814e01e48bf0a51a05fe6f916", "bytes": 182}, {"path": "flow/05-klayout-render/config.json", "sha256": "301a6df433ce334e419abb1c971a561cec7f5accb7048b4bd13207e95cdca68f", "bytes": 12835}, {"path": "flow/05-klayout-render/klayout-render.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/05-klayout-render/klayout-render.process_stats.json", "sha256": "09bd138c4ee2cf802e11435eee7c5b25d641e676501535fa85d16d359abcf0c1", "bytes": 495}, {"path": "flow/05-klayout-render/runtime.txt", "sha256": "1261abd39e074c693eb123b1c0d1407b59f0a990b9953594f829e55204d0e0ae", "bytes": 12}, {"path": "flow/05-klayout-render/state_in.json", "sha256": "4aa998faefa8c03a457675f49d2a520fc0a6bce814e01e48bf0a51a05fe6f916", "bytes": 182}, {"path": "flow/05-klayout-render/state_out.json", "sha256": "b20d2382d8a3ad496287b862f3b3c12aafceb293a4315d500f2cb4fee29662c0", "bytes": 342}, {"path": "flow/06-klayout-density/config.json", "sha256": "551bf0ddfb6df403a5cdedea70e8a6af72153377e232f01471f258584aee74a4", "bytes": 12932}, {"path": "flow/06-klayout-density/klayout-density.log", "sha256": "932f6784441afc5f87c35cb58294b6669ee1bdecff1fa8a6986f95734fed6ef7", "bytes": 11405}, {"path": "flow/06-klayout-density/klayout-density.process_stats.json", "sha256": "02d4885fbfba1d4fedc16b7a8ab8872f4c305bb44270234e421ae2ae077c0ca4", "bytes": 502}, {"path": "flow/06-klayout-density/reports/density.klayout.json", "sha256": "985cc131e7b4867a77403682d07e0a7345570015cfe8f148b96a80c5d63912f4", "bytes": 35}, {"path": "flow/06-klayout-density/runtime.txt", "sha256": "a4928f9bdcc7cddefd7dbf536852d7dbe556055cb22adf93692b773ffce6e8ee", "bytes": 12}, {"path": "flow/06-klayout-density/state_in.json", "sha256": "b20d2382d8a3ad496287b862f3b3c12aafceb293a4315d500f2cb4fee29662c0", "bytes": 342}, {"path": "flow/06-klayout-density/state_out.json", "sha256": "da08914ed4ee2aabbf60e234e3797b90b3ebb0c532f15259cef20cb4fba3fd31", "bytes": 390}, {"path": "flow/06-klayout-density/xml_drc_report_to_json.log", "sha256": "3bcf612aebee78620e3adf6ce86d9bf59ea1b2cad857b6b43c50fe1262d405d0", "bytes": 45}, {"path": "flow/06-klayout-density/xml_drc_report_to_json.process_stats.json", "sha256": "076595b0b5ed82a0a214920745c58886c4f8f8476b9eeb8da4b3d2c580a4cf41", "bytes": 503}, {"path": "flow/07-checker-klayoutdensity/config.json", "sha256": "d224a74fc02a1052c728aeb2d3197bef96c37418e5008115f3b2bdf5e772b3ac", "bytes": 12136}, {"path": "flow/07-checker-klayoutdensity/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/07-checker-klayoutdensity/state_in.json", "sha256": "da08914ed4ee2aabbf60e234e3797b90b3ebb0c532f15259cef20cb4fba3fd31", "bytes": 390}, {"path": "flow/07-checker-klayoutdensity/state_out.json", "sha256": "da08914ed4ee2aabbf60e234e3797b90b3ebb0c532f15259cef20cb4fba3fd31", "bytes": 390}, {"path": "flow/08-klayout-zeroareapolygons/config.json", "sha256": "ea52abc2fe57d9d27c2688deba24a4ceefc3c129436441bbfdaa9cb111cc6af8", "bytes": 12597}, {"path": "flow/08-klayout-zeroareapolygons/klayout-zeroareapolygons.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/08-klayout-zeroareapolygons/klayout-zeroareapolygons.process_stats.json", "sha256": "c43b0aa074f52435a43467cba2b1bcdf6901e30c57f23c6036380ebc83247cd5", "bytes": 498}, {"path": "flow/08-klayout-zeroareapolygons/reports/density.klayout.json", "sha256": "1bc67c54a19f9d3954cf27d1493a55e61364fa13fb630f4c26cdd99cf2fdbb34", "bytes": 1165}, {"path": "flow/08-klayout-zeroareapolygons/runtime.txt", "sha256": "eae56bb63edde3ac236856f11a80fc1cf344a0712649ba65488ebb03ac19bf8b", "bytes": 12}, {"path": "flow/08-klayout-zeroareapolygons/state_in.json", "sha256": "da08914ed4ee2aabbf60e234e3797b90b3ebb0c532f15259cef20cb4fba3fd31", "bytes": 390}, {"path": "flow/08-klayout-zeroareapolygons/state_out.json", "sha256": "847625259348c24132656953eaa0031d164c8e947d44ade0c397686461b4331e", "bytes": 439}, {"path": "flow/08-klayout-zeroareapolygons/xml_drc_report_to_json.log", "sha256": "c053120105c6f8695d73d28e61f4c1686f5f4e77d76539794f37c740e982f319", "bytes": 50}, {"path": "flow/08-klayout-zeroareapolygons/xml_drc_report_to_json.process_stats.json", "sha256": "24334200e4571adfc5284a7a39422ca3c04d8932b76636cd9541126823f9102d", "bytes": 500}, {"path": "flow/09-checker-klayoutzeroareapolygons/config.json", "sha256": "ea99b0d937a8a8f529be9583ae4ecc913202ef66a2c454604779b957b0d15377", "bytes": 12156}, {"path": "flow/09-checker-klayoutzeroareapolygons/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/09-checker-klayoutzeroareapolygons/state_in.json", "sha256": "847625259348c24132656953eaa0031d164c8e947d44ade0c397686461b4331e", "bytes": 439}, {"path": "flow/09-checker-klayoutzeroareapolygons/state_out.json", "sha256": "847625259348c24132656953eaa0031d164c8e947d44ade0c397686461b4331e", "bytes": 439}, {"path": "flow/10-klayout-antenna/config.json", "sha256": "60949bcebbee8285e496b0ad2b2d223f34bbf6f1e3f6c41722c2b14df4c0a8cc", "bytes": 12895}, {"path": "flow/10-klayout-antenna/klayout-antenna.log", "sha256": "4c804eb70e1c53ef550b0cfda9a5b199521f7bbc0c448eae2d5a96ab6e8247b6", "bytes": 14218}, {"path": "flow/10-klayout-antenna/klayout-antenna.process_stats.json", "sha256": "2bcf53ee77a3688a8a5e83939017c91736ed5115c88a83ba4995771d63eb1f8d", "bytes": 499}, {"path": "flow/10-klayout-antenna/reports/antenna.klayout.json", "sha256": "5156c1f39453297d8adcc426452f701e40e506c505782d41e6ff98895fda04e2", "bytes": 659}, {"path": "flow/10-klayout-antenna/runtime.txt", "sha256": "fec883eaa404cd7520c0cc09e929883c3c4e0f82a0afb41771e0b1b2d880dd35", "bytes": 12}, {"path": "flow/10-klayout-antenna/state_in.json", "sha256": "847625259348c24132656953eaa0031d164c8e947d44ade0c397686461b4331e", "bytes": 439}, {"path": "flow/10-klayout-antenna/state_out.json", "sha256": "3a73b456c7d53fea3903927d08d2347ca1d4ca48bf6e967661d3927d83105a54", "bytes": 483}, {"path": "flow/10-klayout-antenna/xml_drc_report_to_json.log", "sha256": "26254726d4a247299fe7d8676612dc18541e96e27fed4de27f9c8eee8bc059cb", "bytes": 45}, {"path": "flow/10-klayout-antenna/xml_drc_report_to_json.process_stats.json", "sha256": "86a467d65f481b8cd0b28ed9ca106daa6f3214b28575a4337784ff8de73d42c0", "bytes": 496}, {"path": "flow/11-checker-klayoutantenna/config.json", "sha256": "14174f89d5af8f0a8a7a59e50a1a82af008c186a4c31d687e6a6e80936ec1240", "bytes": 12136}, {"path": "flow/11-checker-klayoutantenna/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/11-checker-klayoutantenna/state_in.json", "sha256": "3a73b456c7d53fea3903927d08d2347ca1d4ca48bf6e967661d3927d83105a54", "bytes": 483}, {"path": "flow/11-checker-klayoutantenna/state_out.json", "sha256": "3a73b456c7d53fea3903927d08d2347ca1d4ca48bf6e967661d3927d83105a54", "bytes": 483}, {"path": "flow/12-magic-drc/config.json", "sha256": "ef270db4956c8b33deea3f47224faee88507f0aee0b442fb6e27206bd99d0c3b", "bytes": 103988}, {"path": "flow/12-magic-drc/magic-drc.process_stats.json", "sha256": "8f3e8352fd4db0613c3cecbf109c65e5901cdd0ebdd38310afe53622d4c0043b", "bytes": 500}, {"path": "flow/12-magic-drc/reports/drc.magic.rpt", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/12-magic-drc/runtime.txt", "sha256": "b7a419200035a8d6e488e34ab6a3a2202a4730237775053a87cc28b537fd0554", "bytes": 12}, {"path": "flow/12-magic-drc/state_in.json", "sha256": "3a73b456c7d53fea3903927d08d2347ca1d4ca48bf6e967661d3927d83105a54", "bytes": 483}, {"path": "flow/12-magic-drc/state_out.json", "sha256": "8f9c6bfa304d3e777d532ce7fb3adb7313120987916eab368246cd9bbb2d02d8", "bytes": 521}, {"path": "flow/13-checker-magicdrc/config.json", "sha256": "f4a5cf98534bffe1ce5c9c7a23110c3a432a5e6bc847da42d441cb78f9092625", "bytes": 12125}, {"path": "flow/13-checker-magicdrc/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/13-checker-magicdrc/state_in.json", "sha256": "8f9c6bfa304d3e777d532ce7fb3adb7313120987916eab368246cd9bbb2d02d8", "bytes": 521}, {"path": "flow/13-checker-magicdrc/state_out.json", "sha256": "8f9c6bfa304d3e777d532ce7fb3adb7313120987916eab368246cd9bbb2d02d8", "bytes": 521}, {"path": "flow/14-klayout-drc/config.json", "sha256": "592db5f883181c78a035a31cc7fb7989b032281d3cc1d7162b6cdd02fb86fbc4", "bytes": 12932}, {"path": "flow/14-klayout-drc/klayout-drc.log", "sha256": "4ef7a09e1fa9d92c50878d6c5b7ffcca55b7b218dede3d81e6d2bae1701e5bd5", "bytes": 97358}, {"path": "flow/14-klayout-drc/klayout-drc.process_stats.json", "sha256": "ff9f305245b37dd09c70b23f9a22cb56a923125cdf5a0174f35e6835373c4855", "bytes": 496}, {"path": "flow/14-klayout-drc/reports/drc.klayout.json", "sha256": "b79f1aa9fecc882b1e94eb2742f8b9337eaa2e124de8a5be0aaaaef614c457e8", "bytes": 14310}, {"path": "flow/14-klayout-drc/runtime.txt", "sha256": "aa426198cebbaf1e782ab77a792560ee91aa5712893efe49ac468cb0d3481199", "bytes": 12}, {"path": "flow/14-klayout-drc/state_in.json", "sha256": "8f9c6bfa304d3e777d532ce7fb3adb7313120987916eab368246cd9bbb2d02d8", "bytes": 521}, {"path": "flow/14-klayout-drc/state_out.json", "sha256": "72bc17283aa5976a15573b617b4ab8df177b92bc67be3d9de3d18e088c724ba7", "bytes": 561}, {"path": "flow/14-klayout-drc/xml_drc_report_to_json.log", "sha256": "d145c58244c876c4aca168707ecf2096ffe222eb25210e8ed44702961da6082a", "bytes": 41}, {"path": "flow/14-klayout-drc/xml_drc_report_to_json.process_stats.json", "sha256": "1c4b7343cd51d658d3d493bcd52fc64648f0b49c9edba6db683cf0053d205f76", "bytes": 499}, {"path": "flow/15-checker-klayoutdrc/config.json", "sha256": "f1de8ba9f704132fd3f38425dddf30f2dad0b1bdf6d0208ee19de3a1d28e4dc3", "bytes": 12128}, {"path": "flow/15-checker-klayoutdrc/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/15-checker-klayoutdrc/state_in.json", "sha256": "72bc17283aa5976a15573b617b4ab8df177b92bc67be3d9de3d18e088c724ba7", "bytes": 561}, {"path": "flow/15-checker-klayoutdrc/state_out.json", "sha256": "72bc17283aa5976a15573b617b4ab8df177b92bc67be3d9de3d18e088c724ba7", "bytes": 561}, {"path": "flow/16-klayout-writelayout/config.json", "sha256": "2588247955e8ade6b6ff9ffbba4c58eba996d4cee9926d5d102b0269d7bed422", "bytes": 12129}, {"path": "flow/16-klayout-writelayout/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/16-klayout-writelayout/state_in.json", "sha256": "72bc17283aa5976a15573b617b4ab8df177b92bc67be3d9de3d18e088c724ba7", "bytes": 561}, {"path": "flow/16-klayout-writelayout/state_out.json", "sha256": "72bc17283aa5976a15573b617b4ab8df177b92bc67be3d9de3d18e088c724ba7", "bytes": 561}, {"path": "flow/error.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/final/metrics.json", "sha256": "6c3a79b2fcd586e74d2ec512994da1d45bf4b676331a2c46a96dbd2ad8c3fbab", "bytes": 197}, {"path": "flow/flow.log", "sha256": "cd741d9593704d962acd9dbe92e0160d50153ff04f786011ad1056a8c5ab4164", "bytes": 4645}, {"path": "flow/resolved.json", "sha256": "cfdd95c538594f850065a7b62bb731b5a700e35631d4a5818f1bbbdca73856bc", "bytes": 106244}, {"path": "flow/warning.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow-files.txt", "sha256": "9a0683ec0ad0f36cadddd62243c600004b087bfb44ac986df04a0826b34206a3", "bytes": 5487}, {"path": "harness.log", "sha256": "1a2bd0d9e09e2c46d83c9464ed9e1d50a604cd849f50c71d8059cc7c36ea6a32", "bytes": 2402}, {"path": "phases.txt", "sha256": "891561f9bc427186a035d2949628abe7a87f45d30fc5a7b60fb52f83a9a3ba29", "bytes": 418}, {"path": "precheck.json", "sha256": "9c4db1900071849ed5a87693fc5bfebf6abd9b87b928bb60e9884cbbdbcd1f59", "bytes": 3948}, {"path": "run.json", "sha256": "31fcffbaa6d949ac03d0b4ab72388a8d26f462e1852ce94cf0ee044d97ad9702", "bytes": 632}, {"path": "status.json", "sha256": "0d4483edb6917fbcbb646c662db7dae38766e1ef82453e851ea2870943a4da1d", "bytes": 562}, {"path": "tools.json", "sha256": "bac59f9462caf1cf38d5290b235ff28496be76d2afefebe601c3369f1a7902f3", "bytes": 739}]
