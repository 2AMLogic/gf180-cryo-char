# 20261129-013754-fea37fc-north-analog

**Status**: pass

## Created (UTC)

- "2026-11-29T01:37:54+00:00"

## Repo commit

- "fea37fc5211bfabb31b8df61480314fc9a5c7fe7"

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
- **klt_required_commands**: ["drc", "stats", "cells", "diff", "artifact"]
- **nix**:
  - **sha256**: 06016b9166b4461c331969df803d86a0f9781d783c443adfd2067560c8a2bab5
  - **url**: https://releases.nixos.org/nix/nix-2.28.4/nix-2.28.4-x86_64-linux.tar.xz
  - **version**: 2.28.4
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

- "3c436b1679e548b2de664c7e9cb453348053b54230a458cdc9ac79dfe6e3a508"

## Job

- **group**: cryo4-north-analog-20261128
- **shard**: s00
- **state**: done
- **ok**: true
- **exit_code**: 0
- **failure_reason**: null
- **wall_seconds**: 5682
- **instance_type**: m7i.4xlarge
- **image_id**: ami-08688417b66e0c74d
- **retry_count**: 2
- **started_at**: 2026-11-29T00:00:02Z
- **outputs**:
  - **found**: ["build/out"]
  - **missing**: []

## Make

- **PAD**: gf180mcu_fd_io
- **SCL**: gf180mcu_fd_sc_mcu7t5v0
- **SLOT**: 1x1
- **SRAM**: gf180mcu_fd_ip_sram

## Pad plan

- "north-analog"

## Pad plan patch sha256

- "4860b0ca092258071814a25288ec9fed27368c4b5de6cdd18cdbf09a7067b7c7"

## Target

- "librelane-condensed"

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

- **antenna__violating__nets**: 0
- **antenna__violating__pins**: 0
- **antenna_diodes_count**: 0
- **clock__skew__worst_hold**: -0.5300077193809085
- **clock__skew__worst_hold__corner:max_ff_n40C_5v50**: -0.5691505206002443
- **clock__skew__worst_hold__corner:max_ss_125C_4v50**: -1.0280607767187113
- **clock__skew__worst_hold__corner:max_tt_025C_5v00**: -0.7151344163707275
- **clock__skew__worst_hold__corner:min_ff_n40C_5v50**: -0.5300077193809085
- **clock__skew__worst_hold__corner:min_ss_125C_4v50**: -0.9470946517335744
- **clock__skew__worst_hold__corner:min_tt_025C_5v00**: -0.6616631874126463
- **clock__skew__worst_hold__corner:nom_ff_n40C_5v50**: -0.5475258179596121
- **clock__skew__worst_hold__corner:nom_ss_125C_4v50**: -0.984341636062443
- **clock__skew__worst_hold__corner:nom_tt_025C_5v00**: -0.6861746920435532
- **clock__skew__worst_setup**: 0.44378937891790776
- **clock__skew__worst_setup__corner:max_ff_n40C_5v50**: 0.47508520684399225
- **clock__skew__worst_setup__corner:max_ss_125C_4v50**: 0.7917897672739328
- **clock__skew__worst_setup__corner:max_tt_025C_5v00**: 0.5778936381887422
- **clock__skew__worst_setup__corner:min_ff_n40C_5v50**: 0.44378937891790776
- **clock__skew__worst_setup__corner:min_ss_125C_4v50**: 0.7221234925530123
- **clock__skew__worst_setup__corner:min_tt_025C_5v00**: 0.532725323377445
- **clock__skew__worst_setup__corner:nom_ff_n40C_5v50**: 0.4579037556514517
- **clock__skew__worst_setup__corner:nom_ss_125C_4v50**: 0.7542834348391769
- **clock__skew__worst_setup__corner:nom_tt_025C_5v00**: 0.5534830528336279
- **design__core__area**: 12902000
- **design__core__bbox**: 442.4 442.96 3489.92 4676.56
- **design__critical_disconnected_pin__count**: 0
- **design__die__area**: 20139700
- **design__die__bbox**: 0.0 0.0 3932.0 5122.0
- **design__disconnected_pin__count**: 0
- **design__inferred_latch__count**: 0
- **design__instance__area**: 18761600
- **design__instance__area__class:buffer**: 575.142
- **design__instance__area__class:clock_buffer**: 1238.09
- **design__instance__area__class:endcap_cell**: 515735
- **design__instance__area__class:fill_cell**: 12057800
- **design__instance__area__class:input_output_pad**: 1102500
- **design__instance__area__class:input_pad**: 367500
- **design__instance__area__class:inverter**: 136.102
- **design__instance__area__class:macro**: 543002
- **design__instance__area__class:multi_input_combinational_cell**: 4530.89
- **design__instance__area__class:pad_spacer**: 3328500
- **design__instance__area__class:power_pad**: 472500
- **design__instance__area__class:sequential_cell**: 2153.49
- **design__instance__area__class:tap_cell**: 355798
- **design__instance__area__class:tie_cell**: 2458.62
- **design__instance__area__class:timing_repair_buffer**: 7180.5
- **design__instance__area__cover**: 0
- **design__instance__area__macros**: 543002
- **design__instance__area__padcells**: 5271000
- **design__instance__area__stdcell**: 889805
- **design__instance__count**: 251508
- **design__instance__count__class:buffer**: 24
- **design__instance__count__class:clock_buffer**: 15
- **design__instance__count__class:endcap_cell**: 2654
- **design__instance__count__class:fill_cell**: 166017
- **design__instance__count__class:input_output_pad**: 42
- **design__instance__count__class:input_pad**: 14
- **design__instance__count__class:inverter**: 14
- **design__instance__count__class:macro**: 7
- **design__instance__count__class:multi_input_combinational_cell**: 145
- **design__instance__count__class:pad_spacer**: 1062
- **design__instance__count__class:power_pad**: 18
- **design__instance__count__class:sequential_cell**: 33
- **design__instance__count__class:tap_cell**: 81040
- **design__instance__count__class:tie_cell**: 280
- **design__instance__count__class:timing_repair_buffer**: 143
- **design__instance__count__cover**: 0
- **design__instance__count__hold_buffer**: 3
- **design__instance__count__macros**: 7
- **design__instance__count__padcells**: 1136
- **design__instance__count__setup_buffer**: 0
- **design__instance__count__stdcell**: 84348
- **design__instance__displacement__max**: 34.8325
- **design__instance__displacement__mean**: 0
- **design__instance__displacement__total**: 41.2365
- **design__instance__utilization**: 0.111053
- **design__instance__utilization__stdcell**: 0.0719967
- **design__instance_unmapped__count**: 0
- **design__io**: 58
- **design__lint_error__count**: 0
- **design__lint_timing_construct__count**: 0
- **design__lint_warning__count**: 2
- **design__lvs_device_difference__count**: 0
- **design__lvs_error__count**: 0
- **design__lvs_net_difference__count**: 0
- **design__lvs_property_fail__count**: 0
- **design__lvs_unmatched_device__count**: 0
- **design__lvs_unmatched_net__count**: 0
- **design__lvs_unmatched_pin__count**: 0
- **design__max_cap_violation__count**: 85
- **design__max_cap_violation__count__corner:max_ff_n40C_5v50**: 85
- **design__max_cap_violation__count__corner:max_ss_125C_4v50**: 85
- **design__max_cap_violation__count__corner:max_tt_025C_5v00**: 85
- **design__max_cap_violation__count__corner:min_ff_n40C_5v50**: 84
- **design__max_cap_violation__count__corner:min_ss_125C_4v50**: 84
- **design__max_cap_violation__count__corner:min_tt_025C_5v00**: 84
- **design__max_cap_violation__count__corner:nom_ff_n40C_5v50**: 84
- **design__max_cap_violation__count__corner:nom_ss_125C_4v50**: 84
- **design__max_cap_violation__count__corner:nom_tt_025C_5v00**: 84
- **design__max_fanout_violation__count**: 1
- **design__max_fanout_violation__count__corner:max_ff_n40C_5v50**: 1
- **design__max_fanout_violation__count__corner:max_ss_125C_4v50**: 1
- **design__max_fanout_violation__count__corner:max_tt_025C_5v00**: 1
- **design__max_fanout_violation__count__corner:min_ff_n40C_5v50**: 1
- **design__max_fanout_violation__count__corner:min_ss_125C_4v50**: 1
- **design__max_fanout_violation__count__corner:min_tt_025C_5v00**: 1
- **design__max_fanout_violation__count__corner:nom_ff_n40C_5v50**: 1
- **design__max_fanout_violation__count__corner:nom_ss_125C_4v50**: 1
- **design__max_fanout_violation__count__corner:nom_tt_025C_5v00**: 1
- **design__max_slew_violation__count**: 7
- **design__max_slew_violation__count__corner:max_ff_n40C_5v50**: 0
- **design__max_slew_violation__count__corner:max_ss_125C_4v50**: 7
- **design__max_slew_violation__count__corner:max_tt_025C_5v00**: 0
- **design__max_slew_violation__count__corner:min_ff_n40C_5v50**: 0
- **design__max_slew_violation__count__corner:min_ss_125C_4v50**: 5
- **design__max_slew_violation__count__corner:min_tt_025C_5v00**: 0
- **design__max_slew_violation__count__corner:nom_ff_n40C_5v50**: 0
- **design__max_slew_violation__count__corner:nom_ss_125C_4v50**: 5
- **design__max_slew_violation__count__corner:nom_tt_025C_5v00**: 0
- **design__power_grid_violation__count**: 0
- **design__power_grid_violation__count__net:VDD**: 0
- **design__power_grid_violation__count__net:VSS**: 0
- **design__rows**: 1325
- **design__rows:GF018hv5v_mcu_sc7**: 1325
- **design__sites**: 5668496
- **design__sites:GF018hv5v_mcu_sc7**: 5668496
- **design__violations**: 0
- **design__xor_difference__count**: 0
- **design_powergrid__drop__average__net:VDD__corner:nom_tt_025C_5v00**: 5
- **design_powergrid__drop__average__net:VSS__corner:nom_tt_025C_5v00**: 1.83668e-06
- **design_powergrid__drop__worst**: 2.6669e-05
- **design_powergrid__drop__worst__net:VDD**: 2.6669e-05
- **design_powergrid__drop__worst__net:VDD__corner:nom_tt_025C_5v00**: 2.6669e-05
- **design_powergrid__drop__worst__net:VSS**: 2.12702e-05
- **design_powergrid__drop__worst__net:VSS__corner:nom_tt_025C_5v00**: 2.12702e-05
- **design_powergrid__voltage__worst**: 2.12702e-05
- **design_powergrid__voltage__worst__net:VDD**: 4.99997
- **design_powergrid__voltage__worst__net:VDD__corner:nom_tt_025C_5v00**: 4.99997
- **design_powergrid__voltage__worst__net:VSS**: 2.12702e-05
- **design_powergrid__voltage__worst__net:VSS__corner:nom_tt_025C_5v00**: 2.12702e-05
- **flow__errors__count**: 0
- **flow__warnings__count**: 0
- **flow__warnings__count:DRT-0349**: 8
- **flow__warnings__count:IFP-0028**: 1
- **flow__warnings__count:ODB-0220**: 22
- **flow__warnings__count:ORD-0039**: 1
- **flow__warnings__count:PAD-0033**: 2
- **flow__warnings__count:PDN-0110**: 14
- **flow__warnings__count:STA-1140**: 58
- **flow__warnings__type_count**: 0
- **global_route__vias**: 3203
- **global_route__wirelength**: 151048
- **ir__drop__avg**: 2.46e-06
- **ir__drop__worst**: 2.67e-05
- **ir__voltage__worst**: 5
- **klayout__antenna_error__count**: 0
- **klayout__density_error__count**: 0
- **klayout__drc_error__count**: 0
- **magic__drc_error__count**: 0
- **magic__illegal_overlap__count**: 0
- **power__internal__total**: 0.03165104240179062
- **power__leakage__total**: 1.7063272025552578e-05
- **power__switching__total**: 0.002406798070296645
- **power__total**: 0.03407490253448486
- **route__antenna_violation__count**: 0
- **route__drc_errors**: 0
- **route__drc_errors__iter:0**: 81
- **route__drc_errors__iter:1**: 17
- **route__drc_errors__iter:2**: 10
- **route__drc_errors__iter:3**: 1
- **route__drc_errors__iter:4**: 1
- **route__drc_errors__iter:5**: 0
- **route__net**: 716
- **route__net__special**: 58
- **route__vias**: 2541
- **route__vias__multicut**: 0
- **route__vias__singlecut**: 2541
- **route__wirelength**: 138744
- **route__wirelength__estimated**: 144985
- **route__wirelength__iter:0**: 138841
- **route__wirelength__iter:1**: 138720
- **route__wirelength__iter:2**: 138725
- **route__wirelength__iter:3**: 138741
- **route__wirelength__iter:4**: 138741
- **route__wirelength__iter:5**: 138744
- **route__wirelength__max**: 2718.04
- **synthesis__check_error__count**: 0
- **timing__drv__floating__nets**: 0
- **timing__drv__floating__pins**: 0
- **timing__hold__tns**: 0
- **timing__hold__tns__corner:max_ff_n40C_5v50**: 0
- **timing__hold__tns__corner:max_ss_125C_4v50**: 0
- **timing__hold__tns__corner:max_tt_025C_5v00**: 0
- **timing__hold__tns__corner:min_ff_n40C_5v50**: 0
- **timing__hold__tns__corner:min_ss_125C_4v50**: 0
- **timing__hold__tns__corner:min_tt_025C_5v00**: 0
- **timing__hold__tns__corner:nom_ff_n40C_5v50**: 0
- **timing__hold__tns__corner:nom_ss_125C_4v50**: 0
- **timing__hold__tns__corner:nom_tt_025C_5v00**: 0
- **timing__hold__wns**: 0
- **timing__hold__wns__corner:max_ff_n40C_5v50**: 0
- **timing__hold__wns__corner:max_ss_125C_4v50**: 0
- **timing__hold__wns__corner:max_tt_025C_5v00**: 0
- **timing__hold__wns__corner:min_ff_n40C_5v50**: 0
- **timing__hold__wns__corner:min_ss_125C_4v50**: 0
- **timing__hold__wns__corner:min_tt_025C_5v00**: 0
- **timing__hold__wns__corner:nom_ff_n40C_5v50**: 0
- **timing__hold__wns__corner:nom_ss_125C_4v50**: 0
- **timing__hold__wns__corner:nom_tt_025C_5v00**: 0
- **timing__hold__ws**: 0.34716575041808223
- **timing__hold__ws__corner:max_ff_n40C_5v50**: 0.35347892280385945
- **timing__hold__ws__corner:max_ss_125C_4v50**: 1.5971515673185415
- **timing__hold__ws__corner:max_tt_025C_5v00**: 0.7357554773687136
- **timing__hold__ws__corner:min_ff_n40C_5v50**: 0.34716575041808223
- **timing__hold__ws__corner:min_ss_125C_4v50**: 1.582057418738056
- **timing__hold__ws__corner:min_tt_025C_5v00**: 0.7276254249517525
- **timing__hold__ws__corner:nom_ff_n40C_5v50**: 0.3500154709582857
- **timing__hold__ws__corner:nom_ss_125C_4v50**: 1.5888140142124094
- **timing__hold__ws__corner:nom_tt_025C_5v00**: 0.7314042911675428
- **timing__hold_r2r__ws**: 0.347166
- **timing__hold_r2r__ws__corner:max_ff_n40C_5v50**: 0.353479
- **timing__hold_r2r__ws__corner:max_ss_125C_4v50**: 1.597152
- **timing__hold_r2r__ws__corner:max_tt_025C_5v00**: 0.735756
- **timing__hold_r2r__ws__corner:min_ff_n40C_5v50**: 0.347166
- **timing__hold_r2r__ws__corner:min_ss_125C_4v50**: 1.582057
- **timing__hold_r2r__ws__corner:min_tt_025C_5v00**: 0.727625
- **timing__hold_r2r__ws__corner:nom_ff_n40C_5v50**: 0.350015
- **timing__hold_r2r__ws__corner:nom_ss_125C_4v50**: 1.588814
- **timing__hold_r2r__ws__corner:nom_tt_025C_5v00**: 0.731404
- **timing__hold_r2r_vio__count**: 0
- **timing__hold_r2r_vio__count__corner:max_ff_n40C_5v50**: 0
- **timing__hold_r2r_vio__count__corner:max_ss_125C_4v50**: 0
- **timing__hold_r2r_vio__count__corner:max_tt_025C_5v00**: 0
- **timing__hold_r2r_vio__count__corner:min_ff_n40C_5v50**: 0
- **timing__hold_r2r_vio__count__corner:min_ss_125C_4v50**: 0
- **timing__hold_r2r_vio__count__corner:min_tt_025C_5v00**: 0
- **timing__hold_r2r_vio__count__corner:nom_ff_n40C_5v50**: 0
- **timing__hold_r2r_vio__count__corner:nom_ss_125C_4v50**: 0
- **timing__hold_r2r_vio__count__corner:nom_tt_025C_5v00**: 0
- **timing__hold_vio__count**: 0
- **timing__hold_vio__count__corner:max_ff_n40C_5v50**: 0
- **timing__hold_vio__count__corner:max_ss_125C_4v50**: 0
- **timing__hold_vio__count__corner:max_tt_025C_5v00**: 0
- **timing__hold_vio__count__corner:min_ff_n40C_5v50**: 0
- **timing__hold_vio__count__corner:min_ss_125C_4v50**: 0
- **timing__hold_vio__count__corner:min_tt_025C_5v00**: 0
- **timing__hold_vio__count__corner:nom_ff_n40C_5v50**: 0
- **timing__hold_vio__count__corner:nom_ss_125C_4v50**: 0
- **timing__hold_vio__count__corner:nom_tt_025C_5v00**: 0
- **timing__setup__tns**: 0
- **timing__setup__tns__corner:max_ff_n40C_5v50**: 0
- **timing__setup__tns__corner:max_ss_125C_4v50**: 0
- **timing__setup__tns__corner:max_tt_025C_5v00**: 0
- **timing__setup__tns__corner:min_ff_n40C_5v50**: 0
- **timing__setup__tns__corner:min_ss_125C_4v50**: 0
- **timing__setup__tns__corner:min_tt_025C_5v00**: 0
- **timing__setup__tns__corner:nom_ff_n40C_5v50**: 0
- **timing__setup__tns__corner:nom_ss_125C_4v50**: 0
- **timing__setup__tns__corner:nom_tt_025C_5v00**: 0
- **timing__setup__wns**: 0
- **timing__setup__wns__corner:max_ff_n40C_5v50**: 0
- **timing__setup__wns__corner:max_ss_125C_4v50**: 0
- **timing__setup__wns__corner:max_tt_025C_5v00**: 0
- **timing__setup__wns__corner:min_ff_n40C_5v50**: 0
- **timing__setup__wns__corner:min_ss_125C_4v50**: 0
- **timing__setup__wns__corner:min_tt_025C_5v00**: 0
- **timing__setup__wns__corner:nom_ff_n40C_5v50**: 0
- **timing__setup__wns__corner:nom_ss_125C_4v50**: 0
- **timing__setup__wns__corner:nom_tt_025C_5v00**: 0
- **timing__setup__ws**: 16.363277418429416
- **timing__setup__ws__corner:max_ff_n40C_5v50**: 26.721985380804842
- **timing__setup__ws__corner:max_ss_125C_4v50**: 16.363277418429416
- **timing__setup__ws__corner:max_tt_025C_5v00**: 23.576551156469396
- **timing__setup__ws__corner:min_ff_n40C_5v50**: 26.810295187216358
- **timing__setup__ws__corner:min_ss_125C_4v50**: 16.594321053637206
- **timing__setup__ws__corner:min_tt_025C_5v00**: 23.692996679655906
- **timing__setup__ws__corner:nom_ff_n40C_5v50**: 26.782370856911232
- **timing__setup__ws__corner:nom_ss_125C_4v50**: 16.489308163392415
- **timing__setup__ws__corner:nom_tt_025C_5v00**: 23.640301052524762
- **timing__setup_r2r__ws**: Infinity
- **timing__setup_r2r__ws__corner:max_ff_n40C_5v50**: Infinity
- **timing__setup_r2r__ws__corner:max_ss_125C_4v50**: Infinity
- **timing__setup_r2r__ws__corner:max_tt_025C_5v00**: Infinity
- **timing__setup_r2r__ws__corner:min_ff_n40C_5v50**: Infinity
- **timing__setup_r2r__ws__corner:min_ss_125C_4v50**: Infinity
- **timing__setup_r2r__ws__corner:min_tt_025C_5v00**: Infinity
- **timing__setup_r2r__ws__corner:nom_ff_n40C_5v50**: Infinity
- **timing__setup_r2r__ws__corner:nom_ss_125C_4v50**: Infinity
- **timing__setup_r2r__ws__corner:nom_tt_025C_5v00**: Infinity
- **timing__setup_r2r_vio__count**: 0
- **timing__setup_r2r_vio__count__corner:max_ff_n40C_5v50**: 0
- **timing__setup_r2r_vio__count__corner:max_ss_125C_4v50**: 0
- **timing__setup_r2r_vio__count__corner:max_tt_025C_5v00**: 0
- **timing__setup_r2r_vio__count__corner:min_ff_n40C_5v50**: 0
- **timing__setup_r2r_vio__count__corner:min_ss_125C_4v50**: 0
- **timing__setup_r2r_vio__count__corner:min_tt_025C_5v00**: 0
- **timing__setup_r2r_vio__count__corner:nom_ff_n40C_5v50**: 0
- **timing__setup_r2r_vio__count__corner:nom_ss_125C_4v50**: 0
- **timing__setup_r2r_vio__count__corner:nom_tt_025C_5v00**: 0
- **timing__setup_vio__count**: 0
- **timing__setup_vio__count__corner:max_ff_n40C_5v50**: 0
- **timing__setup_vio__count__corner:max_ss_125C_4v50**: 0
- **timing__setup_vio__count__corner:max_tt_025C_5v00**: 0
- **timing__setup_vio__count__corner:min_ff_n40C_5v50**: 0
- **timing__setup_vio__count__corner:min_ss_125C_4v50**: 0
- **timing__setup_vio__count__corner:min_tt_025C_5v00**: 0
- **timing__setup_vio__count__corner:nom_ff_n40C_5v50**: 0
- **timing__setup_vio__count__corner:nom_ss_125C_4v50**: 0
- **timing__setup_vio__count__corner:nom_tt_025C_5v00**: 0
- **timing__unannotated_net__count**: 4674
- **timing__unannotated_net__count__corner:max_ff_n40C_5v50**: 4674
- **timing__unannotated_net__count__corner:max_ss_125C_4v50**: 4674
- **timing__unannotated_net__count__corner:max_tt_025C_5v00**: 4674
- **timing__unannotated_net__count__corner:min_ff_n40C_5v50**: 4674
- **timing__unannotated_net__count__corner:min_ss_125C_4v50**: 4674
- **timing__unannotated_net__count__corner:min_tt_025C_5v00**: 4674
- **timing__unannotated_net__count__corner:nom_ff_n40C_5v50**: 4674
- **timing__unannotated_net__count__corner:nom_ss_125C_4v50**: 4674
- **timing__unannotated_net__count__corner:nom_tt_025C_5v00**: 4674
- **timing__unannotated_net_filtered__count**: 0
- **timing__unannotated_net_filtered__count__corner:max_ff_n40C_5v50**: 0
- **timing__unannotated_net_filtered__count__corner:max_ss_125C_4v50**: 0
- **timing__unannotated_net_filtered__count__corner:max_tt_025C_5v00**: 0
- **timing__unannotated_net_filtered__count__corner:min_ff_n40C_5v50**: 0
- **timing__unannotated_net_filtered__count__corner:min_ss_125C_4v50**: 0
- **timing__unannotated_net_filtered__count__corner:min_tt_025C_5v00**: 0
- **timing__unannotated_net_filtered__count__corner:nom_ff_n40C_5v50**: 0
- **timing__unannotated_net_filtered__count__corner:nom_ss_125C_4v50**: 0
- **timing__unannotated_net_filtered__count__corner:nom_tt_025C_5v00**: 0

## Gds

- **name**: chip_top.gds
- **sha256**: eae682f00f45abff127fb1c2fafa6141a230b74d5e0eb133efb1b53ddd904bcc
- **bytes**: 175351346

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
- **geometry_digest**: sha256:86f6055063a1e6c5749a637be2a592e2eba900e98d9f4bad9eb9b1aef134c43f
- **pad_plan_matches_pin**: true

## Artifact

- **sha256**: eae682f00f45abff127fb1c2fafa6141a230b74d5e0eb133efb1b53ddd904bcc
- **size**: 175351346
- **kind**: evidence
- **producer**:
  - **tool**: librelane
  - **version**: 0.9.3.dev5655+g31430c389781
  - **loom.repo**: 2AMLogic/gf180-cryo-char
  - **commit**: e210793de415d7e5604ab8334589a3730acea7df
- **uri**: artifact:evidence/2AMLogic__gf180-cryo-char/ea/eae682f00f45abff127fb1c2fafa6141a230b74d5e0eb133efb1b53ddd904bcc
- **name**: build/20261129-013754-fea37fc-north-analog/chip_top.gds

## Evidence

- [{"path": "build.json", "sha256": "4e7f95ee4055144fc74be4a7d298d74e279ffe323bad23853e9a6b54b7ee0814", "bytes": 22313}, {"path": "console.log", "sha256": "da5eb98e15bc9bd90f49fb90baddc916a016e4a60fd083a940f138538ae0496a", "bytes": 226170}, {"path": "harness.log", "sha256": "ae7ad13458b589c6ff80b6ce94fe93fc5d0bde4bac4f6bae05cdf8e1cd701f6b", "bytes": 2772}, {"path": "metrics.json", "sha256": "474deb478782d8ac40c9b31bfd9d20e5bfd59eee7e921f268f4e9716a7901816", "bytes": 18327}, {"path": "phases.txt", "sha256": "bfc88fd3472c36eb103b46cc207ab2e2406e689fb8f9c3f5eb34d8f1994d54ef", "bytes": 641}, {"path": "run.json", "sha256": "8692c95809e093ab28b26bf603d8c392f25f05cc6ae23bbb7817ae16e8cc7ae3", "bytes": 626}, {"path": "status.json", "sha256": "6d36fd306c2a9c725b59dba7894a7eacf2225f3c0816988b6e6363293e961a50", "bytes": 546}, {"path": "tools.json", "sha256": "0270ef58eca80921e8826b7507367f94f13ba1d8f0a37be77551323ecd57f668", "bytes": 739}]
