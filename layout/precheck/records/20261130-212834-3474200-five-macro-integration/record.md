# 20261130-212834-3474200-five-macro-integration

**Status**: fail

## Created (UTC)

- "2026-11-30T21:28:34+00:00"

## Repo commit

- "3474200b5edd006f5c831b15f7705e967176e565"

## Pins

- **klt_install**: git+https://github.com/2AMLogic/klayout-tools@046ba74652fc096bd97071fc3237f7159dd40183
- **klt_required_commands**: ["drc", "stats", "cells", "diff", "artifact"]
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

## Source tarball SHA-256

- "e77a8f1862349b1229989cc814c26112ac38d5cba3677d67f3e38ea09a679c93"

## Job

- **group**: cryo4-five-macro-precheck-20261129
- **shard**: s00
- **state**: failed
- **ok**: false
- **exit_code**: 1
- **failure_reason**: null
- **wall_seconds**: 3462
- **instance_type**: m7i.4xlarge
- **image_id**: ami-08688417b66e0c74d
- **retry_count**: 0
- **started_at**: 2026-11-29T02:21:28Z
- **outputs**:
  - **found**: ["precheck/out"]
  - **missing**: []

## Input

- **bytes**: 169840446
- **name**: five-macro-integration.gds
- **sha256**: cf71b5a88c972dd31daca20fd0979a25c8c78a58e2e2784453f4d4db7f1e116c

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

- **klayout__antenna_error__count**: 12
- **klayout__density_error__count**: 0
- **klayout__drc_error__count**: 418
- **klayout__zero_area_polygons__count**: 0
- **magic__drc_error__count**: 0

## Wall seconds

- **check the PDK revision**: 0
- **fetch the PDK (open_pdks 792ef67037d74c8c51811eab3ce23cf793491296)**: 72
- **install nix 2.28.4**: 13
- **precheck five-macro-integration.gds id=FFFFFFFF threads=2 workers=8 cob=0**: 3374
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

- "RUN_2026-11-29_02-22-56"

## Evidence

- [{"path": "console.log", "sha256": "3c5232b746a96300cfdefca08ecc57b55758f460bc6b411b2699216705ec4fa5", "bytes": 9098696}, {"path": "flow/01-klayout-readlayout/config.json", "sha256": "6b8e376c53a0dbd583910b16649c4e24ddbdfdd50e40e8caaf240fc11969d8f9", "bytes": 11843}, {"path": "flow/01-klayout-readlayout/klayout-readlayout.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/01-klayout-readlayout/klayout-readlayout.process_stats.json", "sha256": "bc865779e896eac76f948087167db23be5451b0c4da4a0a027747fc6e55d2917", "bytes": 504}, {"path": "flow/01-klayout-readlayout/runtime.txt", "sha256": "e09e09ad02203f04e642582332b556b6879c924af3a25a34b0674a7d5e4eeb89", "bytes": 12}, {"path": "flow/01-klayout-readlayout/state_in.json", "sha256": "8bbbb272fcbae1f9f875f02f7fae97bb73751ce58d1f651e21b7928aaf9cee9d", "bytes": 21}, {"path": "flow/01-klayout-readlayout/state_out.json", "sha256": "e5c6d3cc50a157c16b02c6fa23c00df9ea7a967cd06dee7bd252514d19c91117", "bytes": 173}, {"path": "flow/02-klayout-checktoplevel/config.json", "sha256": "18b7b19dd7bf531099a1c8fe3a046ef1debff0fc8904f35218eec31df05a7005", "bytes": 12180}, {"path": "flow/02-klayout-checktoplevel/klayout-checktoplevel.log", "sha256": "43457f4ebe41cb8f12938c792b99a6277b594dbcf127c668d1a94ac2fbb8e312", "bytes": 188}, {"path": "flow/02-klayout-checktoplevel/klayout-checktoplevel.process_stats.json", "sha256": "9b53171afdfec6cb824b9ed65a6680d27e145f70066323ad7bf63d2ef26a1ded", "bytes": 504}, {"path": "flow/02-klayout-checktoplevel/runtime.txt", "sha256": "e56822e6f7ee0b6f20e3a5081977aba7496741aa6a33bdc13f8aae9d6d281eaa", "bytes": 12}, {"path": "flow/02-klayout-checktoplevel/state_in.json", "sha256": "e5c6d3cc50a157c16b02c6fa23c00df9ea7a967cd06dee7bd252514d19c91117", "bytes": 173}, {"path": "flow/02-klayout-checktoplevel/state_out.json", "sha256": "e5c6d3cc50a157c16b02c6fa23c00df9ea7a967cd06dee7bd252514d19c91117", "bytes": 173}, {"path": "flow/03-klayout-checksize/config.json", "sha256": "211dd5a3780e881fafcbbb2ed3a240d8db78569d7cedc872f09ee6255080e99e", "bytes": 11774}, {"path": "flow/03-klayout-checksize/klayout-checksize.log", "sha256": "044bfe1854e73877262598d84a95b90f126f0377f375e28c96c221ce497e7154", "bytes": 170}, {"path": "flow/03-klayout-checksize/klayout-checksize.process_stats.json", "sha256": "d40a89af3385058d2b3a9c417de6f78c0e110515066753c512785778dc5ef230", "bytes": 490}, {"path": "flow/03-klayout-checksize/runtime.txt", "sha256": "6fbeddd1f1b75efb6f5871cecfd6232c8cad7c02a593e74c74863d0dbc98d9b8", "bytes": 12}, {"path": "flow/03-klayout-checksize/state_in.json", "sha256": "e5c6d3cc50a157c16b02c6fa23c00df9ea7a967cd06dee7bd252514d19c91117", "bytes": 173}, {"path": "flow/03-klayout-checksize/state_out.json", "sha256": "e5c6d3cc50a157c16b02c6fa23c00df9ea7a967cd06dee7bd252514d19c91117", "bytes": 173}, {"path": "flow/04-klayout-generateid/config.json", "sha256": "540a48691f15e1181d789c73774cf0f6b794b9a6226fc0105ca29d0048142970", "bytes": 11775}, {"path": "flow/04-klayout-generateid/klayout-generateid.log", "sha256": "79fd3dc1f0c441ee253d170b1ec798196baf6ac31c67d0f95b98ab80a6da2824", "bytes": 1835}, {"path": "flow/04-klayout-generateid/klayout-generateid.process_stats.json", "sha256": "9fd69688b9cce7c6a66c3f8bae57aa79dc8b841a3da608c1e5a3707f1fcdf1cd", "bytes": 504}, {"path": "flow/04-klayout-generateid/runtime.txt", "sha256": "edca39f3d87fb6c8284ff5734584266f2b0f3c14e040b0dddde6196c8201e38e", "bytes": 12}, {"path": "flow/04-klayout-generateid/state_in.json", "sha256": "e5c6d3cc50a157c16b02c6fa23c00df9ea7a967cd06dee7bd252514d19c91117", "bytes": 173}, {"path": "flow/04-klayout-generateid/state_out.json", "sha256": "47f6bffd41499af06a4f2a651bc2ba0e4e33a7d681a2d0584dec912680810c53", "bytes": 173}, {"path": "flow/05-klayout-render/config.json", "sha256": "7c1bba55d6080fe0b48110c79de95673f70507f465358ee3ec9ee5686152d58d", "bytes": 12421}, {"path": "flow/05-klayout-render/klayout-render.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/05-klayout-render/klayout-render.process_stats.json", "sha256": "e1120b6d2dc3dd0368e2bd28f83abc4f688b21493b31ef6f345d08bba03c51d8", "bytes": 494}, {"path": "flow/05-klayout-render/runtime.txt", "sha256": "acc5e8f844d0a726e2cb2568ac32733a7191f537edbe659112b2d402b1940d71", "bytes": 12}, {"path": "flow/05-klayout-render/state_in.json", "sha256": "47f6bffd41499af06a4f2a651bc2ba0e4e33a7d681a2d0584dec912680810c53", "bytes": 173}, {"path": "flow/05-klayout-render/state_out.json", "sha256": "69e2fa81dcfc37e1b5a2e0d252ca3b7ae5a225276e4cee0a6b78a7778866873b", "bytes": 324}, {"path": "flow/06-klayout-density/config.json", "sha256": "084d60d8bc8e3fef2c1c3eff42929a64762d1408e956c3e1d3a15cc8a4daf1f8", "bytes": 12509}, {"path": "flow/06-klayout-density/klayout-density.log", "sha256": "34e29943641810884f0fa3ed94669fa872e34fb2abb3f2380750856c37634db8", "bytes": 11383}, {"path": "flow/06-klayout-density/klayout-density.process_stats.json", "sha256": "fd0077e3d51a33dd6d1f504e53649b698306c03ceef5ef82b662018ba692cfbe", "bytes": 500}, {"path": "flow/06-klayout-density/reports/density.klayout.json", "sha256": "985cc131e7b4867a77403682d07e0a7345570015cfe8f148b96a80c5d63912f4", "bytes": 35}, {"path": "flow/06-klayout-density/runtime.txt", "sha256": "faff638dd2de19266c18eca18dc2e6d0ed882f7cf61928c436c29e4d22b7d0f5", "bytes": 12}, {"path": "flow/06-klayout-density/state_in.json", "sha256": "69e2fa81dcfc37e1b5a2e0d252ca3b7ae5a225276e4cee0a6b78a7778866873b", "bytes": 324}, {"path": "flow/06-klayout-density/state_out.json", "sha256": "4601cba046673a60e897792dfe2758bdd816ef75f52eca0caabbe77d20a0f501", "bytes": 372}, {"path": "flow/06-klayout-density/xml_drc_report_to_json.log", "sha256": "3bcf612aebee78620e3adf6ce86d9bf59ea1b2cad857b6b43c50fe1262d405d0", "bytes": 45}, {"path": "flow/06-klayout-density/xml_drc_report_to_json.process_stats.json", "sha256": "6a7fb8e1f60000e5a6ef5bc932e9f88ee341e817cfce24e461a1e88c62c9c1db", "bytes": 499}, {"path": "flow/07-checker-klayoutdensity/config.json", "sha256": "f8a0715f90b6b155bc5c2354fad92c26038bd9b6ad19ca170747b9b2f1d87d15", "bytes": 11749}, {"path": "flow/07-checker-klayoutdensity/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/07-checker-klayoutdensity/state_in.json", "sha256": "4601cba046673a60e897792dfe2758bdd816ef75f52eca0caabbe77d20a0f501", "bytes": 372}, {"path": "flow/07-checker-klayoutdensity/state_out.json", "sha256": "4601cba046673a60e897792dfe2758bdd816ef75f52eca0caabbe77d20a0f501", "bytes": 372}, {"path": "flow/08-klayout-zeroareapolygons/config.json", "sha256": "2f91d4df516339a962319ba38fa0aa8563b2625d045e4b416363fae26a60d5e6", "bytes": 12183}, {"path": "flow/08-klayout-zeroareapolygons/klayout-zeroareapolygons.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/08-klayout-zeroareapolygons/klayout-zeroareapolygons.process_stats.json", "sha256": "548248556e3579a05a987887c0759ed1faa4a02065b1daef1705d12a0accb613", "bytes": 499}, {"path": "flow/08-klayout-zeroareapolygons/reports/density.klayout.json", "sha256": "1bc67c54a19f9d3954cf27d1493a55e61364fa13fb630f4c26cdd99cf2fdbb34", "bytes": 1165}, {"path": "flow/08-klayout-zeroareapolygons/runtime.txt", "sha256": "e72bb983ee3a17dedb012ac2b7fa36005016bb42db69bdacae05c95bf83ca432", "bytes": 12}, {"path": "flow/08-klayout-zeroareapolygons/state_in.json", "sha256": "4601cba046673a60e897792dfe2758bdd816ef75f52eca0caabbe77d20a0f501", "bytes": 372}, {"path": "flow/08-klayout-zeroareapolygons/state_out.json", "sha256": "db9a2a8c9737c4ca2335eddaef8bfb656611bdce03f29d40129e747bd3e05bc9", "bytes": 421}, {"path": "flow/08-klayout-zeroareapolygons/xml_drc_report_to_json.log", "sha256": "c053120105c6f8695d73d28e61f4c1686f5f4e77d76539794f37c740e982f319", "bytes": 50}, {"path": "flow/08-klayout-zeroareapolygons/xml_drc_report_to_json.process_stats.json", "sha256": "7902cc1cb632570ae13e734813347fcf4fadafc6b3700560231d26c8d5e64cbf", "bytes": 499}, {"path": "flow/09-checker-klayoutzeroareapolygons/config.json", "sha256": "2b68fc7e474230321187e7e826f97afe7b0cd976acbdd3c4807c14dc4489dbf1", "bytes": 11769}, {"path": "flow/09-checker-klayoutzeroareapolygons/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/09-checker-klayoutzeroareapolygons/state_in.json", "sha256": "db9a2a8c9737c4ca2335eddaef8bfb656611bdce03f29d40129e747bd3e05bc9", "bytes": 421}, {"path": "flow/09-checker-klayoutzeroareapolygons/state_out.json", "sha256": "db9a2a8c9737c4ca2335eddaef8bfb656611bdce03f29d40129e747bd3e05bc9", "bytes": 421}, {"path": "flow/10-klayout-antenna/config.json", "sha256": "b1c0af1e1287255dfd033c0d8f889b31536617459c95474c954b4fc9239d34e2", "bytes": 12472}, {"path": "flow/10-klayout-antenna/klayout-antenna.log", "sha256": "796bcf2ca92ec635fad08dd97cbe83cabca0bce40b3c84d7eac463003457e876", "bytes": 14360}, {"path": "flow/10-klayout-antenna/klayout-antenna.process_stats.json", "sha256": "21004e1d295d9aa7aff3c0b04fb48182480ff351d6d5a4fbe1a972820c837686", "bytes": 501}, {"path": "flow/10-klayout-antenna/reports/antenna.klayout.json", "sha256": "5f2af0c1b592843360c6746d52685c11512643d68c191453801af46d73725e52", "bytes": 661}, {"path": "flow/10-klayout-antenna/runtime.txt", "sha256": "08d893033007f07de721753607c29d18046b57394d09e9bccbfa4d37ff013289", "bytes": 12}, {"path": "flow/10-klayout-antenna/state_in.json", "sha256": "db9a2a8c9737c4ca2335eddaef8bfb656611bdce03f29d40129e747bd3e05bc9", "bytes": 421}, {"path": "flow/10-klayout-antenna/state_out.json", "sha256": "95e03cb39f6d4a5a4f95caf687edcca7b731b11dfad0f817951978404ffe5b0f", "bytes": 466}, {"path": "flow/10-klayout-antenna/xml_drc_report_to_json.log", "sha256": "c3ddda6432fb647ee49f40e97ea6bd6cad315b32b061d2db3f91bb1cb3a5ca1a", "bytes": 46}, {"path": "flow/10-klayout-antenna/xml_drc_report_to_json.process_stats.json", "sha256": "fa4ba8b60fce520a04fd54cf7172d854cad012e38ba41164ef168deffa9bfbcd", "bytes": 500}, {"path": "flow/11-checker-klayoutantenna/config.json", "sha256": "6b0bf4c82f48e1a45ce4c0eba5d46cd9036fda680e0322e947ab12b44bee4126", "bytes": 11749}, {"path": "flow/11-checker-klayoutantenna/state_in.json", "sha256": "95e03cb39f6d4a5a4f95caf687edcca7b731b11dfad0f817951978404ffe5b0f", "bytes": 466}, {"path": "flow/12-magic-drc/config.json", "sha256": "6a11829ac015f52d873886fbeb42a08066727f0d1f3b1dc0f46d7da42e63ff4e", "bytes": 99452}, {"path": "flow/12-magic-drc/magic-drc.process_stats.json", "sha256": "396e48963fe7c8fa795002253c35a63a81c3d2497f1f355770247443bbc32818", "bytes": 500}, {"path": "flow/12-magic-drc/reports/drc.magic.rpt", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/12-magic-drc/runtime.txt", "sha256": "fbdb549d75f528e2fbd8d79de9f8e5d9ae7dbf6b931d35c10d980133bc937d59", "bytes": 12}, {"path": "flow/12-magic-drc/state_in.json", "sha256": "95e03cb39f6d4a5a4f95caf687edcca7b731b11dfad0f817951978404ffe5b0f", "bytes": 466}, {"path": "flow/12-magic-drc/state_out.json", "sha256": "a4ff131a7c7cc8fcf6e981d88f7d007fd1e98270e3dc418eaac353ecd0e07eb7", "bytes": 504}, {"path": "flow/13-checker-magicdrc/config.json", "sha256": "2b8706a705dad2dbfa3ef17b971d813060795cbc85bcbadf77945c51bae5c8c6", "bytes": 11738}, {"path": "flow/13-checker-magicdrc/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/13-checker-magicdrc/state_in.json", "sha256": "a4ff131a7c7cc8fcf6e981d88f7d007fd1e98270e3dc418eaac353ecd0e07eb7", "bytes": 504}, {"path": "flow/13-checker-magicdrc/state_out.json", "sha256": "a4ff131a7c7cc8fcf6e981d88f7d007fd1e98270e3dc418eaac353ecd0e07eb7", "bytes": 504}, {"path": "flow/14-klayout-drc/config.json", "sha256": "74f789dc1ada89005a317c22f350a16dfeb8e5804f057329056b859a7022305a", "bytes": 12509}, {"path": "flow/14-klayout-drc/klayout-drc.log", "sha256": "32142c6c487e617b0eb7eb5b8c0035a4d569f34091243157c7a4159b6ea52350", "bytes": 97888}, {"path": "flow/14-klayout-drc/klayout-drc.process_stats.json", "sha256": "91b4a4afc32d9c5ecd63e46d90450bfb068422ea834cc140f843c429fa9f4b54", "bytes": 497}, {"path": "flow/14-klayout-drc/reports/drc.klayout.json", "sha256": "8aaa3c171f2e4cfdf50950871ff484a685bfaef99ab0b5e8107ad3bbf7f44171", "bytes": 14316}, {"path": "flow/14-klayout-drc/runtime.txt", "sha256": "33e0ef30da9a01e2d647608fcdcd1f8ffa380670c90de5428814824f8289db3f", "bytes": 12}, {"path": "flow/14-klayout-drc/state_in.json", "sha256": "a4ff131a7c7cc8fcf6e981d88f7d007fd1e98270e3dc418eaac353ecd0e07eb7", "bytes": 504}, {"path": "flow/14-klayout-drc/state_out.json", "sha256": "ccb8d1a5a473700071abcc2a3ee5b6faab8c153ea8fa2ef9145a367d32109520", "bytes": 546}, {"path": "flow/14-klayout-drc/xml_drc_report_to_json.log", "sha256": "f8ab4d65847ae2f1810d5cea1b2b642344e1012b5f2def51bcde2376c4c7232e", "bytes": 43}, {"path": "flow/14-klayout-drc/xml_drc_report_to_json.process_stats.json", "sha256": "e48cf97f727e79fb697920f0f38e1c89a7e8e1fa3488dd700089ccf6c66c7526", "bytes": 475}, {"path": "flow/15-checker-klayoutdrc/config.json", "sha256": "a7fb6bcd220a3862e2c92e32f3b95b433f85897df34882df70e3c41173526c6b", "bytes": 11741}, {"path": "flow/15-checker-klayoutdrc/state_in.json", "sha256": "ccb8d1a5a473700071abcc2a3ee5b6faab8c153ea8fa2ef9145a367d32109520", "bytes": 546}, {"path": "flow/16-klayout-writelayout/config.json", "sha256": "8c4808da96958ebbc557dc53c1866483fbe811851ae8788e6f41550b88e6771a", "bytes": 11742}, {"path": "flow/16-klayout-writelayout/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/16-klayout-writelayout/state_in.json", "sha256": "ccb8d1a5a473700071abcc2a3ee5b6faab8c153ea8fa2ef9145a367d32109520", "bytes": 546}, {"path": "flow/16-klayout-writelayout/state_out.json", "sha256": "ccb8d1a5a473700071abcc2a3ee5b6faab8c153ea8fa2ef9145a367d32109520", "bytes": 546}, {"path": "flow/error.log", "sha256": "12030b07eac9885a4c0b719af1eb1a2398d3f17e63110f7e2a2b02115ccacadc", "bytes": 85}, {"path": "flow/final/metrics.json", "sha256": "c515640d65bc7743f2cacc7f2029a79581a529e8ad7eb070e7a9607c54290fd0", "bytes": 200}, {"path": "flow/flow.log", "sha256": "96a21d5f76da4ef35becae9d89b7b9ce434e52aa8d7862f4620edfa16fae4f20", "bytes": 4621}, {"path": "flow/resolved.json", "sha256": "b9a2a9eb8184319c8160683d676c0ddb55df356b1086f35f739e2e828a497d25", "bytes": 101645}, {"path": "flow/warning.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow-files.txt", "sha256": "4f9c821ad1eba7dc9ae2db1ecb677447b6b0162dcb5c4d4c898429722af7b072", "bytes": 5316}, {"path": "harness.log", "sha256": "d9d80284941fc4377403dd104d96ed7c14b6bb4505ede651608175d332186791", "bytes": 5971}, {"path": "phases.txt", "sha256": "9789c2bf3199cc12607d056a616e54971af145dcf090b046d8a94dbdd98fb774", "bytes": 418}, {"path": "precheck.json", "sha256": "8133b6312c630928a2b9f128e59caf1e3b3609e5d5e3b9360cbc507221357214", "bytes": 3953}, {"path": "run.json", "sha256": "a0b89c7c4d430ae0859a45f59d1eadb51078d9706823a7918e9d1536e4b9562f", "bytes": 632}, {"path": "status.json", "sha256": "6c492323950b9432c620f6e08f97e12e5ed48fa2132e3cbe0fa94086cf0278f9", "bytes": 575}, {"path": "tools.json", "sha256": "bac59f9462caf1cf38d5290b235ff28496be76d2afefebe601c3369f1a7902f3", "bytes": 739}]
