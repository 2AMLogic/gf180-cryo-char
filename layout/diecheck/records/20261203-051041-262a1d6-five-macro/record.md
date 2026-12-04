# 20261203-051041-262a1d6-five-macro

**Status**: error

## Created (UTC)

- "2026-12-03T05:10:41+00:00"

## Repo commit

- "262a1d63bed2768a52d4a89834f6b0b9cbc49ed6"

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

## Source tarball SHA-256

- "7b6121c6ffb3d7667e06da9870f7550fbd29a2702e27ccfedd114acd56e899af"

## Job

- **group**: cryo4-diecheck-five-macro-20261201b
- **shard**: s00
- **state**: failed
- **ok**: false
- **exit_code**: 1
- **failure_reason**: null
- **wall_seconds**: 1902
- **instance_type**: c7i.8xlarge
- **image_id**: ami-08688417b66e0c74d
- **retry_count**: 0
- **started_at**: 2026-12-01T13:48:20Z
- **outputs**:
  - **found**: ["diecheck/out"]
  - **missing**: []

## Input

- **label**: five-macro
- **gds**:
  - **name**: five-macro.gds
  - **sha256**: cf71b5a88c972dd31daca20fd0979a25c8c78a58e2e2784453f4d4db7f1e116c

## Evidence

- [{"path": "chip_top.spice", "sha256": "bff511608cb899e706ad7b722d4df7554d95e225a98e9b77c16ff2393c39cc19", "bytes": 83351}, {"path": "console.log", "sha256": "7cbba9b167d7e378579377dab27238027c94a76e947faefa16554730ddbb3e83", "bytes": 74312}, {"path": "drc.categories.txt", "sha256": "a3fa33db3c5f82d2846bb645abba231411e346cc3ab291e152632c11e13970c2", "bytes": 7342}, {"path": "harness.log", "sha256": "2534c2409d89547f99b0885c97774ba23d77ca86c95133fc65882e3a6c463405", "bytes": 7809}, {"path": "lvs.req.json", "sha256": "2b528fae551ebd84fb4b6aa6fccac145cebc97045cb517a35b3cb2715e08a9b2", "bytes": 1046}, {"path": "phases.txt", "sha256": "efaca0d415c8dfe4dee33ed5731e7315e8b50592f166d7f91e8bbd4804379111", "bytes": 1131}, {"path": "pins.json", "sha256": "209d91988adb33a368f8ad5b0995b04c67e48b0713ffb5270a257305530efbb0", "bytes": 212813}, {"path": "run.json", "sha256": "e6fc99c95f21ff24c4e0564b5bd2326a67d42e3a093b9298ee67800534216cd7", "bytes": 632}, {"path": "status.json", "sha256": "af9b6becb90d453593d9767138994171ee2d2d192fa1b58a2342eaceeac3ea40", "bytes": 578}, {"path": "tools.json", "sha256": "bac59f9462caf1cf38d5290b235ff28496be76d2afefebe601c3369f1a7902f3", "bytes": 739}]
