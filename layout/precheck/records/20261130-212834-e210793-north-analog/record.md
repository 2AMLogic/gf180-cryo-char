# 20261130-212834-e210793-north-analog

**Status**: pass

## Created (UTC)

- "2026-11-30T21:28:34+00:00"

## Repo commit

- "e210793de415d7e5604ab8334589a3730acea7df"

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

- "8d970bd291197e43085bbf87877e79942167dc5d5e27dc72f635e6269a760b13"

## Job

- **group**: cryo4-north-analog-precheck-20261128
- **shard**: s00
- **state**: done
- **ok**: true
- **exit_code**: 0
- **failure_reason**: null
- **wall_seconds**: 5238
- **instance_type**: m7i.4xlarge
- **image_id**: ami-08688417b66e0c74d
- **retry_count**: 2
- **started_at**: 2026-11-29T02:53:39Z
- **outputs**:
  - **found**: ["precheck/out"]
  - **missing**: []

## Input

- **bytes**: 175351346
- **name**: north-analog.gds
- **sha256**: eae682f00f45abff127fb1c2fafa6141a230b74d5e0eb133efb1b53ddd904bcc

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
- **fetch the PDK (open_pdks 792ef67037d74c8c51811eab3ce23cf793491296)**: 75
- **install nix 2.28.4**: 12
- **precheck north-analog.gds id=FFFFFFFF threads=2 workers=8 cob=0**: 5149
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

- "RUN_2026-11-29_02-55-09"

## Evidence

- [{"path": "console.log", "sha256": "721e72b1d8a1eb64bc36f57c839fd744d434755187a3c21abb50cc53d8c5fb89", "bytes": 12236236}, {"path": "flow/01-klayout-readlayout/config.json", "sha256": "dfb25f7b8256f780f087d6f42b447deaaa7a6c7d24eee638e93c547b1635d194", "bytes": 11921}, {"path": "flow/01-klayout-readlayout/klayout-readlayout.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/01-klayout-readlayout/klayout-readlayout.process_stats.json", "sha256": "8c1eebacd86b84eda787a060394cb9971f2016bda7bf970c05ea6904df081197", "bytes": 503}, {"path": "flow/01-klayout-readlayout/runtime.txt", "sha256": "2014a09459eddf9862762dc0afd408dc335005f8f372571074f991f2be2d240e", "bytes": 12}, {"path": "flow/01-klayout-readlayout/state_in.json", "sha256": "8bbbb272fcbae1f9f875f02f7fae97bb73751ce58d1f651e21b7928aaf9cee9d", "bytes": 21}, {"path": "flow/01-klayout-readlayout/state_out.json", "sha256": "51a409a4485662fe258ae0ab565810065435025bb00b2042f3e651a8d65749fe", "bytes": 175}, {"path": "flow/02-klayout-checktoplevel/config.json", "sha256": "c6d7d82e4707e1cad12a3697c9ab35f89cf10dcd2cc9aa3a3d75b40c4bbaad7a", "bytes": 12272}, {"path": "flow/02-klayout-checktoplevel/klayout-checktoplevel.log", "sha256": "71e6e3c506f7ae396790e5ee7c7711645b662fb609232e8ce0de796a749f141e", "bytes": 190}, {"path": "flow/02-klayout-checktoplevel/klayout-checktoplevel.process_stats.json", "sha256": "24fa18daf146174458cd75ebb778513d9ab5fef0651b2aca66e2ff609eea966e", "bytes": 504}, {"path": "flow/02-klayout-checktoplevel/runtime.txt", "sha256": "4bf8705810c60d4829e427fe7e03fe5092a3cbeafd4f0f477460a0ed481ad34c", "bytes": 12}, {"path": "flow/02-klayout-checktoplevel/state_in.json", "sha256": "51a409a4485662fe258ae0ab565810065435025bb00b2042f3e651a8d65749fe", "bytes": 175}, {"path": "flow/02-klayout-checktoplevel/state_out.json", "sha256": "51a409a4485662fe258ae0ab565810065435025bb00b2042f3e651a8d65749fe", "bytes": 175}, {"path": "flow/03-klayout-checksize/config.json", "sha256": "eea2ec903e53cb7fd043fd83e9afc440612e32195ccf579a4576e82758c3fae5", "bytes": 11860}, {"path": "flow/03-klayout-checksize/klayout-checksize.log", "sha256": "044bfe1854e73877262598d84a95b90f126f0377f375e28c96c221ce497e7154", "bytes": 170}, {"path": "flow/03-klayout-checksize/klayout-checksize.process_stats.json", "sha256": "101708c70767f4e1682cfd01a8b13ec2ee396d7630b76e963678cee1f894e05c", "bytes": 504}, {"path": "flow/03-klayout-checksize/runtime.txt", "sha256": "07ce2b935acd2833d53832332e54a3b2d50fe97e86b0c4ade1eb2210564ea459", "bytes": 12}, {"path": "flow/03-klayout-checksize/state_in.json", "sha256": "51a409a4485662fe258ae0ab565810065435025bb00b2042f3e651a8d65749fe", "bytes": 175}, {"path": "flow/03-klayout-checksize/state_out.json", "sha256": "51a409a4485662fe258ae0ab565810065435025bb00b2042f3e651a8d65749fe", "bytes": 175}, {"path": "flow/04-klayout-generateid/config.json", "sha256": "ec3e6eefea36a3bab778c61c216c1cadc4b90b97bddf576b251e45a248d6d5b1", "bytes": 11861}, {"path": "flow/04-klayout-generateid/klayout-generateid.log", "sha256": "79fd3dc1f0c441ee253d170b1ec798196baf6ac31c67d0f95b98ab80a6da2824", "bytes": 1835}, {"path": "flow/04-klayout-generateid/klayout-generateid.process_stats.json", "sha256": "b843ee262846f4dd27943feafe99a9517c039173919f630bc1a62990b1a61916", "bytes": 502}, {"path": "flow/04-klayout-generateid/runtime.txt", "sha256": "7dbe24bf113025ed97044ddec9fc7cca5a699b29c1ada7b01da48d09e690d422", "bytes": 12}, {"path": "flow/04-klayout-generateid/state_in.json", "sha256": "51a409a4485662fe258ae0ab565810065435025bb00b2042f3e651a8d65749fe", "bytes": 175}, {"path": "flow/04-klayout-generateid/state_out.json", "sha256": "88cfa22e9ffdd744456478e241387b97cf6afebb3f0081618ae440bf4657d8e2", "bytes": 175}, {"path": "flow/05-klayout-render/config.json", "sha256": "761c1cf53e2062d05e84cd119140a4810fb852702832cc6a3afb6407f2952e4e", "bytes": 12513}, {"path": "flow/05-klayout-render/klayout-render.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/05-klayout-render/klayout-render.process_stats.json", "sha256": "d3793c26ba71e6d9b9e026b493c3d3bbb32e14e2e7b14e2fdd0f64847390bdb3", "bytes": 495}, {"path": "flow/05-klayout-render/runtime.txt", "sha256": "167c3d8b56a85d66268196f8abe2469a813515d34810ed0b41a880606a04936c", "bytes": 12}, {"path": "flow/05-klayout-render/state_in.json", "sha256": "88cfa22e9ffdd744456478e241387b97cf6afebb3f0081618ae440bf4657d8e2", "bytes": 175}, {"path": "flow/05-klayout-render/state_out.json", "sha256": "90fb529a0de31cbee862708296610636295166b555b0a781bd457d2213720b7a", "bytes": 328}, {"path": "flow/06-klayout-density/config.json", "sha256": "96716fd200ba9439de25195c635b34fbd1875a7d09a128f4285b69d74a81c2c8", "bytes": 12603}, {"path": "flow/06-klayout-density/klayout-density.log", "sha256": "994486088193c4517123718f90ed5861ed5210bc4284149abb12e53153adb893", "bytes": 11409}, {"path": "flow/06-klayout-density/klayout-density.process_stats.json", "sha256": "8ef606f7bd5aa92aa67754787a8e99eb5d6eee9b49b51a269ee065752c8d124a", "bytes": 498}, {"path": "flow/06-klayout-density/reports/density.klayout.json", "sha256": "985cc131e7b4867a77403682d07e0a7345570015cfe8f148b96a80c5d63912f4", "bytes": 35}, {"path": "flow/06-klayout-density/runtime.txt", "sha256": "390b08523ec3687f5441b57467e692ab014d6de9333056fb46e4e58aa3f94b88", "bytes": 12}, {"path": "flow/06-klayout-density/state_in.json", "sha256": "90fb529a0de31cbee862708296610636295166b555b0a781bd457d2213720b7a", "bytes": 328}, {"path": "flow/06-klayout-density/state_out.json", "sha256": "bfee6b2e21ae2beec6e365f1a699e788c70b301a6c1ece4be1596a35f6f9dd9a", "bytes": 376}, {"path": "flow/06-klayout-density/xml_drc_report_to_json.log", "sha256": "3bcf612aebee78620e3adf6ce86d9bf59ea1b2cad857b6b43c50fe1262d405d0", "bytes": 45}, {"path": "flow/06-klayout-density/xml_drc_report_to_json.process_stats.json", "sha256": "a9fa7696326f81abdae0e152bc5447c3d28cf0d81f88ca143d9517067cbab18e", "bytes": 499}, {"path": "flow/07-checker-klayoutdensity/config.json", "sha256": "1218731ddf0050bf5e0ccea637e85e4f268ee60be7db5399cfc3408322ddbc27", "bytes": 11835}, {"path": "flow/07-checker-klayoutdensity/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/07-checker-klayoutdensity/state_in.json", "sha256": "bfee6b2e21ae2beec6e365f1a699e788c70b301a6c1ece4be1596a35f6f9dd9a", "bytes": 376}, {"path": "flow/07-checker-klayoutdensity/state_out.json", "sha256": "bfee6b2e21ae2beec6e365f1a699e788c70b301a6c1ece4be1596a35f6f9dd9a", "bytes": 376}, {"path": "flow/08-klayout-zeroareapolygons/config.json", "sha256": "eed82fc41ab77015da7853a6a79269867746d287e370f15092894ba68477961e", "bytes": 12275}, {"path": "flow/08-klayout-zeroareapolygons/klayout-zeroareapolygons.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/08-klayout-zeroareapolygons/klayout-zeroareapolygons.process_stats.json", "sha256": "cf63e6b0e9c673b19d7e6b2ff859a93fa102253bfbc040a50890c29c6f996566", "bytes": 500}, {"path": "flow/08-klayout-zeroareapolygons/reports/density.klayout.json", "sha256": "cf3efcd1abb0454d48d2c0f722dd8e7367f34dd466cd90cda61a5523cb79ebb9", "bytes": 1113}, {"path": "flow/08-klayout-zeroareapolygons/runtime.txt", "sha256": "d4be1fbe8d6cf20ddffc867281e22cb13ae908f9b18a7ab6463cc38226aa16b4", "bytes": 12}, {"path": "flow/08-klayout-zeroareapolygons/state_in.json", "sha256": "bfee6b2e21ae2beec6e365f1a699e788c70b301a6c1ece4be1596a35f6f9dd9a", "bytes": 376}, {"path": "flow/08-klayout-zeroareapolygons/state_out.json", "sha256": "d57678b6fbac442eb6cabfd5ff2e3b5fff0da866972a94593428f1220138bc60", "bytes": 425}, {"path": "flow/08-klayout-zeroareapolygons/xml_drc_report_to_json.log", "sha256": "c053120105c6f8695d73d28e61f4c1686f5f4e77d76539794f37c740e982f319", "bytes": 50}, {"path": "flow/08-klayout-zeroareapolygons/xml_drc_report_to_json.process_stats.json", "sha256": "b8f66c520f80c76cab197b3a22fa67fbf3af3682014014360205ab835ecb9ea2", "bytes": 500}, {"path": "flow/09-checker-klayoutzeroareapolygons/config.json", "sha256": "cffcb2bcadf4274b42cbe6687c3297a88157b0d30c400cd566e3cc3bf1680392", "bytes": 11855}, {"path": "flow/09-checker-klayoutzeroareapolygons/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/09-checker-klayoutzeroareapolygons/state_in.json", "sha256": "d57678b6fbac442eb6cabfd5ff2e3b5fff0da866972a94593428f1220138bc60", "bytes": 425}, {"path": "flow/09-checker-klayoutzeroareapolygons/state_out.json", "sha256": "d57678b6fbac442eb6cabfd5ff2e3b5fff0da866972a94593428f1220138bc60", "bytes": 425}, {"path": "flow/10-klayout-antenna/config.json", "sha256": "d329d59f57124bc8572d8f325854d42f3db2deac4505770442e8274efad57f15", "bytes": 12566}, {"path": "flow/10-klayout-antenna/klayout-antenna.log", "sha256": "df9fa3ad42287970359ec8fbc6823e2ab7f7567ef209340b06a41d59e4e6d912", "bytes": 14239}, {"path": "flow/10-klayout-antenna/klayout-antenna.process_stats.json", "sha256": "bd2a669279a72f70b5a0b2ad55f015c0a67ea90783fbbdb87e9ce19ed820ec18", "bytes": 495}, {"path": "flow/10-klayout-antenna/reports/antenna.klayout.json", "sha256": "5156c1f39453297d8adcc426452f701e40e506c505782d41e6ff98895fda04e2", "bytes": 659}, {"path": "flow/10-klayout-antenna/runtime.txt", "sha256": "4c6ea976dd2eb87d83268ea7bdffc84157dc74eb48a2c585a2a1ffc90b631401", "bytes": 12}, {"path": "flow/10-klayout-antenna/state_in.json", "sha256": "d57678b6fbac442eb6cabfd5ff2e3b5fff0da866972a94593428f1220138bc60", "bytes": 425}, {"path": "flow/10-klayout-antenna/state_out.json", "sha256": "ecd9888d62065afcd4f7482d09deda3cf30866d1a7c2e24ac77da64d3e48c82d", "bytes": 469}, {"path": "flow/10-klayout-antenna/xml_drc_report_to_json.log", "sha256": "26254726d4a247299fe7d8676612dc18541e96e27fed4de27f9c8eee8bc059cb", "bytes": 45}, {"path": "flow/10-klayout-antenna/xml_drc_report_to_json.process_stats.json", "sha256": "076595b0b5ed82a0a214920745c58886c4f8f8476b9eeb8da4b3d2c580a4cf41", "bytes": 503}, {"path": "flow/11-checker-klayoutantenna/config.json", "sha256": "3febbc2f85de794934e3b5366d35b0ae25d0fa2a2382a82c21e9f1f0a2c7af89", "bytes": 11835}, {"path": "flow/11-checker-klayoutantenna/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/11-checker-klayoutantenna/state_in.json", "sha256": "ecd9888d62065afcd4f7482d09deda3cf30866d1a7c2e24ac77da64d3e48c82d", "bytes": 469}, {"path": "flow/11-checker-klayoutantenna/state_out.json", "sha256": "ecd9888d62065afcd4f7482d09deda3cf30866d1a7c2e24ac77da64d3e48c82d", "bytes": 469}, {"path": "flow/12-magic-drc/config.json", "sha256": "a1cab49c6491d404c915cb28deb51efeb8934eb695012a95ec333db139813bd4", "bytes": 100460}, {"path": "flow/12-magic-drc/magic-drc.process_stats.json", "sha256": "165571d676e35e980b5da5a8d82954d47554bd7174dff2e6e812d91140ce6cea", "bytes": 496}, {"path": "flow/12-magic-drc/reports/drc.magic.rpt", "sha256": "62913411eff229e7d8ebb93848e518efe8a14975beb31ba0a19386d17a8fbff0", "bytes": 102}, {"path": "flow/12-magic-drc/runtime.txt", "sha256": "95566d443d97f4652dfc03b4cdf7d127a28cae652d1ae2fa73c158c76354e160", "bytes": 12}, {"path": "flow/12-magic-drc/state_in.json", "sha256": "ecd9888d62065afcd4f7482d09deda3cf30866d1a7c2e24ac77da64d3e48c82d", "bytes": 469}, {"path": "flow/12-magic-drc/state_out.json", "sha256": "a7106315b22a003662f7ff4b8ea1abbaeac5de7d3598483ca18283c1ea1b2345", "bytes": 507}, {"path": "flow/13-checker-magicdrc/config.json", "sha256": "97cef9f18652766ef65a23bc1a755c7f9de418773f8750cc2487b0fb412727bf", "bytes": 11824}, {"path": "flow/13-checker-magicdrc/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/13-checker-magicdrc/state_in.json", "sha256": "a7106315b22a003662f7ff4b8ea1abbaeac5de7d3598483ca18283c1ea1b2345", "bytes": 507}, {"path": "flow/13-checker-magicdrc/state_out.json", "sha256": "a7106315b22a003662f7ff4b8ea1abbaeac5de7d3598483ca18283c1ea1b2345", "bytes": 507}, {"path": "flow/14-klayout-drc/config.json", "sha256": "74c7185e1fb0e0b9b58a46b7863d8b669f107852a0b9de67fdea4a975f402c79", "bytes": 12603}, {"path": "flow/14-klayout-drc/klayout-drc.log", "sha256": "f748ef3a5acf3b35c04be5d49e5d83f8d08de64832b27bafa04ac50de19b3b57", "bytes": 97343}, {"path": "flow/14-klayout-drc/klayout-drc.process_stats.json", "sha256": "b3206e768dbdb33372a6a0c7f679827885a4438594a5d95419aada6f44f975c3", "bytes": 496}, {"path": "flow/14-klayout-drc/reports/drc.klayout.json", "sha256": "9788a960bd8a8bfb7aadf5b1a66527e3c81c6b20bf31a5fd5747a95b9ecfce1b", "bytes": 14310}, {"path": "flow/14-klayout-drc/runtime.txt", "sha256": "4d7141610996c8870f93dd51b6ae186f8568a399e19b747caaea122d157d0642", "bytes": 12}, {"path": "flow/14-klayout-drc/state_in.json", "sha256": "a7106315b22a003662f7ff4b8ea1abbaeac5de7d3598483ca18283c1ea1b2345", "bytes": 507}, {"path": "flow/14-klayout-drc/state_out.json", "sha256": "364ec77448a99e428454570ce449b88cf457449ec04067724cdf5354008a33a5", "bytes": 547}, {"path": "flow/14-klayout-drc/xml_drc_report_to_json.log", "sha256": "d145c58244c876c4aca168707ecf2096ffe222eb25210e8ed44702961da6082a", "bytes": 41}, {"path": "flow/14-klayout-drc/xml_drc_report_to_json.process_stats.json", "sha256": "9085a3df60ca36c3b849fdae20cb2a8859a488f7a54f2c677940aa6c25981d70", "bytes": 475}, {"path": "flow/15-checker-klayoutdrc/config.json", "sha256": "698b6cbee75538585952d867480ea93ccac5ef6d759ddac54483f8a4e6241efb", "bytes": 11827}, {"path": "flow/15-checker-klayoutdrc/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/15-checker-klayoutdrc/state_in.json", "sha256": "364ec77448a99e428454570ce449b88cf457449ec04067724cdf5354008a33a5", "bytes": 547}, {"path": "flow/15-checker-klayoutdrc/state_out.json", "sha256": "364ec77448a99e428454570ce449b88cf457449ec04067724cdf5354008a33a5", "bytes": 547}, {"path": "flow/16-klayout-writelayout/config.json", "sha256": "3c39d40a7e704e41663254d0e9a422abcdf90d70add131051403a734f997ccbf", "bytes": 11828}, {"path": "flow/16-klayout-writelayout/runtime.txt", "sha256": "5dd108c20c1a7a6c4e3e775791ef6c39feb3e7d3e3b0bfea1d0d3b0ee8ff3cbe", "bytes": 12}, {"path": "flow/16-klayout-writelayout/state_in.json", "sha256": "364ec77448a99e428454570ce449b88cf457449ec04067724cdf5354008a33a5", "bytes": 547}, {"path": "flow/16-klayout-writelayout/state_out.json", "sha256": "364ec77448a99e428454570ce449b88cf457449ec04067724cdf5354008a33a5", "bytes": 547}, {"path": "flow/error.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow/final/metrics.json", "sha256": "6c3a79b2fcd586e74d2ec512994da1d45bf4b676331a2c46a96dbd2ad8c3fbab", "bytes": 197}, {"path": "flow/flow.log", "sha256": "f122ef5c86cb799f872263a2b563a1bf712292a8e1bca605fe1bf70697a77eab", "bytes": 4621}, {"path": "flow/resolved.json", "sha256": "9de3988e0b0734212eda9c70a4dfef7936b603aac31824e3767c557d847b4b0b", "bytes": 102657}, {"path": "flow/warning.log", "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "bytes": 0}, {"path": "flow-files.txt", "sha256": "1cb790ed34cd7ba13abdf932dbce0b5d594900b4667480e464e5a396850e02c9", "bytes": 5539}, {"path": "harness.log", "sha256": "13fda89d4a0404e82f0016ae01968cac16047e55cdf309bcf50323f6aa6fa7ee", "bytes": 2385}, {"path": "phases.txt", "sha256": "bb196785ee642e20b6f9c9dfc68a3211884c46e04b0c824fd55336ef0740c05b", "bytes": 408}, {"path": "precheck.json", "sha256": "6fc05bea3e3e752175514c74bd6c8d605720959db8f94d138490445c84ab2baf", "bytes": 3930}, {"path": "run.json", "sha256": "c0e1a87589a02156fd1bd0375386a7c60a1d234aeb568fd7d4efbf019b91b0c9", "bytes": 632}, {"path": "status.json", "sha256": "80ed37f37397975b9f4ab7f6e518f102e48a16d80eeab7a79a7876eabf4b23a3", "bytes": 555}, {"path": "tools.json", "sha256": "bac59f9462caf1cf38d5290b235ff28496be76d2afefebe601c3369f1a7902f3", "bytes": 739}]
