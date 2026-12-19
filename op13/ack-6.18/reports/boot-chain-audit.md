# First boot chain audit

- Kernel release: `6.18.39-4k-dodge-dev-g17b650a4e41b-dirty`
- Revisions: ack 17b650a4e41bcd55cf8ae2502bf4cb410fd0452c; lineage 1eaffd01aeeea503f5d96c85906d1162e57fa28f; device-tree d77b6851f0db0d2dcf8cae500489316353ee51d6
- Device boot verified: **no**

| Check | Status | Actual |
|---|---|---|
| kernel release | `ok` | 6.18.39-4k-dodge-dev-g17b650a4e41b-dirty |
| base DTBs | `ok` | 8 files; 8 msm-id matches |
| DTBO overlays | `ok` | 4 translated dodge overlays |
| first-stage load order | `ok` | 79 modules, 0 order errors |
| first-stage closure | `ok` | 0 absent |
| stock first-stage entries | `warn` | candidate:gcc_sm8750=1, candidate:phy_qcom_qmp_ufs=2, candidate:qcom_rpmh_regulator=1, candidate:qnoc_sm8750=1, missing=69, packaged=49 |
| stock vendor_boot ramdisk | `ok` | 123 listed in first-stage load |
| vendor-dlkm reference coverage | `ok` | 40 built or built-in |
| system-dlkm reference coverage | `ok` | 75 built or built-in |
| recovery reference coverage | `ok` | 87 built or built-in |
| required built-in config | `ok` | 12 set |
| module signature policy | `ok` | MODULE_SIG_FORCE=not-set MODULE_SIG_ALL=y |

## Stock first-stage gaps

Stock `modules.load` has 123 entries and the ramdisk holds 399 modules. Missing exact or candidate entries: **69**.

`gic_intr_routing`, `phy-qcom-ufs-qmp-v4-niobe`, `phy-qcom-ufs-qrbtc-sdm845`, `cpu_phys_log_map`, `mem_buf`, `mem_buf_dev`, `mem_buf_msgq`, `msm_dma_iommu_mapping`, `device_info`, `ufs-oplus-dbg`, `dcc_v2`, `debug_symbol`, `minidump`, `qcom_logbuf_vendor_hooks`, `qcom_logbuf_boot_log`, `memory_dump_v2`, `qcom-dload-mode`, `qti_thermal_vendor_hooks`, `pinctrl-tuna`, `pinctrl-kera`, `clk-dummy`, `qcom_cpu_vendor_hooks`, `sched-walt`, `thermal_pause`, `cpu_hotplug`, `debug-regulator`, `proxy-consumer`, `qti-regmap-debugfs`, `gcc-tuna`, `gcc-kera`, `gpucc-kera`, `gpucc-tuna`, `dispcc-tuna`, `camcc-kera`, `camcc-tuna`, `stub-regulator`, `tcsrcc-tuna`, `gdsc-regulator`, `icc-debug`, `cpucp_fast`, `dcvs_fp`, `qcom-dcvs`, `qcom_llcc_pmu`, `qcom-pmu-lib`, `qnoc-kera`, `qnoc-qos`, `qnoc-tuna`, `qcom_ipc_logging`, `msm_qmp`, `ufshcd-crypto-qti`, `gh_arm_drv`, `gunyah_loader`, `cambistmclkcc-tuna`, `crm-v2`, `qcom_wdt_core`, `qcom-cpufreq-thermal`, `gh_virt_wdt`, `oplusboot`, `oplus_ftm_mode`, `buildvariant`, `oplus_bsp_boot_projectinfo`, `boot_mode`, `bootloader_log`, `oplus_charger_present`, `bcl_pmic5`, `oplus_mdmrst`, `olc`, `kernel_fb`, `qcom-cpufreq-hw`

## DTB and DTBO evidence

| File | Model | msm-id |
|---|---|---|
| `sun-tp-v2.dtb` | Qualcomm Technologies, Inc. Sun Alt. Thermal Profile v2 SoC | `0100026a00020000` |
| `sun-tp.dtb` | Qualcomm Technologies, Inc. Sun Alt. Thermal Profile SoC | `0100026a00010000` |
| `sun-v2.dtb` | Qualcomm Technologies, Inc. Sun v2 SoC | `0000026a00020000` |
| `sun.dtb` | Qualcomm Technologies, Inc. Sun SoC | `0000026a00010000` |
| `sunp-tp-v2.dtb` | Qualcomm Technologies, Inc. SunP v2 Alt. Thermal Profile SoC | `0100027f00020000` |
| `sunp-tp.dtb` | Qualcomm Technologies, Inc. SunP Alt. Thermal Profile SoC | `0100027f00010000` |
| `sunp-v2.dtb` | Qualcomm Technologies, Inc. SunP v2 SoC | `0000027f00020000` |
| `sunp.dtb` | Qualcomm Technologies, Inc. SunP SoC | `0000027f00010000` |

Stock vendor_boot contains 13 DTBs and 6 DTBO entries. The dodge
overlays are translated from the pinned LineageOS device tree.

## Limits

- A built and ordered module can still fail to probe.
- The vendor_dlkm partition itself was not read; only pinned lists are compared.
- Bootloader selection of DTB and DTBO is not exercised without a device.
