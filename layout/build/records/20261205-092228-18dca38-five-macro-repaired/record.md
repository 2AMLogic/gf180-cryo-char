# 20261205-092228-18dca38-five-macro-repaired

**Status**: pass

## Created (UTC)

- "2026-12-05T09:22:28+00:00"

## Repo commit

- "18dca38feb9c6ce92a5308859f1c2ffe4b8ab638"

## Pins

- **die**:
  - **dbu_um**: 0.001
  - **height_um**: 5122
  - **slot**: 1x1
  - **top**: chip_top
  - **width_um**: 3932
- **diecheck**:
  - **cup_census**:
    - **flat_markers**: 6438
    - **flat_sha256**: 803c831b32bf0bc1ceb02767f942ec900f17f42022569f286c55a5ba02de5417
    - **report_items**: 696
    - **rule**: CUP.3
  - **decks**:
    - **antenna**: antenna
    - **cup**: cup
    - **density**: density
    - **drc**: all,-antenna,-density,-cup
- **klayout_package_min**: 0.30
- **klt_install**: git+https://github.com/2AMLogic/klayout-tools@7ccd868794371c038f08a74a40a7c06de809e774
- **klt_last_verified_commit**: 7ccd868794371c038f08a74a40a7c06de809e774
- **klt_required_commands**: ["drc", "stats", "cells", "diff", "artifact", "gen", "extract", "lvs", "socket-check", "lef-abstract"]
- **macro**:
  - **glayout_commit**: 97276267411c193037f9844716f376fcb126c3e6
  - **glayout_source**: https://github.com/ReaLLMASIC/gLayout
  - **klt_required_commands**: ["drc", "extract", "lvs", "sim"]
  - **open_pdks_commit**: f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7
  - **openroad_image**: openroad/orfs@sha256:bb7f31697fb8466ab61852fc796376cc16d9df38f762ccb733218b8a5e55824b
  - **openroad_version**: 26Q3-1510-g6cb3f2b704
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

- "64c4c1c7897a4720a939c3090abe10c0bbdc6b84af4d1ac62aaa782d35ea0e82"

## Job

- **group**: cryo93-fill-20261205T090400Z
- **shard**: s00
- **state**: done
- **ok**: true
- **exit_code**: 0
- **failure_reason**: null
- **wall_seconds**: 90
- **instance_type**: m7i.4xlarge
- **image_id**: EC2_IMAGE_1
- **retry_count**: 0
- **started_at**: 2026-12-05T09:05:22Z
- **outputs**:
  - **found**: ["fill/out"]
  - **missing**: []

## Target

- "gf180mcuD-dummy-fill"

## Input

- **bytes**: 96798482
- **label**: five-macro-repaired
- **name**: five-macro-repaired.gds
- **sha256**: 4ed40ed07629f190ba20d074a55e6ed705542640a98634695c5f7bb7967f66fc

## Tools

- **klayout**: KLayout 0.30.12
- **librelane**: 3.1.0.dev3
- **magic**: 8.3.677
- **nix**: nix (Nix) 2.28.4
- **openroad**: dcf36133a369abc8f3c5e5738cd4d82e4903c0e0
- **paths**:
  - **klayout**: /nix/store/3r0gkdjijcs04pg5rlz2wmfz0j3xpfp9-devshell-dir/bin/klayout
  - **magic**: /nix/store/3r0gkdjijcs04pg5rlz2wmfz0j3xpfp9-devshell-dir/bin/magic
  - **openroad**: /nix/store/3r0gkdjijcs04pg5rlz2wmfz0j3xpfp9-devshell-dir/bin/openroad
  - **yosys**: /nix/store/3r0gkdjijcs04pg5rlz2wmfz0j3xpfp9-devshell-dir/bin/yosys
- **python**: Python 3.13.13
- **yosys**: Yosys 0.69 (git sha1 9f75ca1f9834a39a863915b5dae0c7b1e33533bc, Release, Clang /nix/store/874j5xydsj6nr6i1zdrjvhln5gmxvvrr-clang-wrapper-21.1.8/bin/clang++ 21.1.8)

## Metrics

- **fill_polygons**:
  - **COMP_FILL**: 223742
  - **POLY2_FILL**: 216581
  - **METAL1_FILL**: 1201090
  - **METAL2_FILL**: 1218885
  - **METAL3_FILL**: 909164
  - **METAL4_FILL**: 708246
  - **METAL5_FILL**: 455687

## Gds

- **name**: chip_top.gds
- **sha256**: b7d9956a6028427a4d05a774179bfd4df812e250bf9fabf51ecbcfc21eeae125
- **bytes**: 169841162

## Checks

- **single_top_cell**: true
- **top_cell_is_pinned**: true
- **origin_at_zero**: true
- **size_matches_slot**: true
- **dbu_matches**: true
- **die_matches_pin**: true
- **top_cell**: chip_top
- **dbu_um**: 0.001
- **bbox_um**:
  - **left**: 0.0
  - **bottom**: 0.0
  - **right**: 3932.0
  - **top**: 5122.0
  - **width**: 3932.0
  - **height**: 5122.0
- **geometry_digest**: sha256:7ba9cde2b6f6790ce2c3a0f841a9add00c07e30d74e55eadbf3567940b1891a0
- **fill_readback**: true
- **job_output_is_the_stored_geometry**: true

## Job gds

- **sha256**: 3ef344687a323124d88dfcff1c86915320e88037569be01817450e2480ea30b4
- **bytes**: 169841162

## Artifact

- **sha256**: b7d9956a6028427a4d05a774179bfd4df812e250bf9fabf51ecbcfc21eeae125
- **size**: 169841162
- **kind**: evidence
- **producer**:
  - **tool**: KLayout 0.30.12
  - **version**: 0.10.1.dev342+gb7ed48814506
  - **loom.repo**: 2AMLogic/gf180-cryo-char
  - **commit**: 25b640d0931a88842bdc176bb487d59e8e8788bf
- **uri**: artifact:evidence/2AMLogic__gf180-cryo-char/b7/b7d9956a6028427a4d05a774179bfd4df812e250bf9fabf51ecbcfc21eeae125
- **name**: build/20261205-092228-18dca38-five-macro-repaired/chip_top.gds

## Evidence

- [{"path": "console.log", "sha256": "1428748c8cbaa1a70d48a19dbd015a18b11d8d98c0c2ed15f506bb8abc9975e0", "bytes": 72151}, {"path": "fill-scripts.sha256", "sha256": "c61c8a669c297fa54d669488a3730c6310ab20b4f6fe10efafcc570819e04cbc", "bytes": 317}, {"path": "harness.log", "sha256": "7909242f11d045363be547f397abd19c584232670331d206c8920f04b058b84a", "bytes": 2384}, {"path": "input.sha256", "sha256": "4583deae42ca6332720f7d9246426bd90723b2e94c0c5297dc3667e0dcb695c5", "bytes": 159}, {"path": "output.sha256", "sha256": "b4de2d316ec1495ea84e98b2252bdb3d013013e87e9883ca797d7d12c6c7e579", "bytes": 142}, {"path": "phases.txt", "sha256": "d992fe0f576aab91772d74b69b35554f9aebc58736de5e918d7b5727493cf89d", "bytes": 482}, {"path": "readback-stored.json", "sha256": "3a13a334d144377ef8dde72d4b906e0cda253156607f5685e9d0593f26a0a436", "bytes": 762}, {"path": "readback.json", "sha256": "f6a86471fa184e1299e02aad2912235107e2661a20dfb2fc76b2bf4dc660de0c", "bytes": 762}, {"path": "run.json", "sha256": "2695f93155db1763f01d5746c08e3524c70ee3721bbc0a9447af88724dca83a7", "bytes": 612}, {"path": "status.json", "sha256": "4068756c35efb1047523adf00c0913e26256be844354dcff491ca0552ec69a67", "bytes": 531}, {"path": "tools.json", "sha256": "0270ef58eca80921e8826b7507367f94f13ba1d8f0a37be77551323ecd57f668", "bytes": 739}]
