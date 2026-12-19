# Observed LineageOS 24 module audit

- Same-build kernel release: `6.18.39-4k-dodge-dev-g17b650a4e41b-dirty`
- Observed modules in source list: **572**
- Stock vendor_boot evidence: 399 ramdisk modules, 123 first-stage entries, 13 DTBs, 6 DTBOs
- Device probe verified: **no**; LineageOS 24 boot verified: **no**

## Status counts

| Status | Count |
|---|---|
| `built-and-packaged` | 78 |
| `built-in` | 1 |
| `built-not-packaged` | 89 |
| `missing` | 385 |
| `partial` | 12 |
| `renamed-candidate` | 7 |

## Package placement

| Placement | Count |
|---|---|
| `aosp-first-stage+storage-modules` | 66 |
| `not-packaged` | 475 |
| `storage-modules` | 31 |

## Boot-essential modules: 29 met of 36

Boot-essential means the module is in the stock vendor_boot first-stage
list and supplies the AP boot, storage, IOMMU, clock, regulator or
interconnect path. A met status is only build and package evidence.

| Observed | Status | Candidate | Boot reason | Next step |
|---|---|---|---|---|
| `gcc_sun.ko` | `renamed-candidate` | `gcc_sm8750` | Sun GCC clocks (candidate gcc-sm8750) | verify ABI and binding |
| `phy_qcom_ufs.ko` | `renamed-candidate` | `phy_qcom_qmp_ufs` | UFS PHY (candidate phy-qcom-qmp-ufs) | verify ABI and binding |
| `phy_qcom_ufs_qmp_v4_sun.ko` | `renamed-candidate` | `phy_qcom_qmp_ufs` | UFS PHY (candidate phy-qcom-qmp-ufs) | verify ABI and binding |
| `qnoc_sun.ko` | `renamed-candidate` | `qnoc_sm8750` | Sun AP interconnect (candidate qnoc-sm8750) | verify ABI and binding |
| `rpmh_regulator.ko` | `renamed-candidate` | `qcom_rpmh_regulator` | RPMh regulators (candidate qcom-rpmh-regulator) | verify ABI and binding |
| `secure_buffer.ko` | `partial` | `-` | Secure buffer VM permission helper (first-stage reference) | verify ABI and binding |
| `ufshcd_crypto_qti.ko` | `missing` | `-` | UFS ICE glue (ACK SCSI_UFS_CRYPTO is built-in) | port real driver |

## Renamed candidates

| Observed | 6.18 module | Placement | Release check |
|---|---|---|---|
| `gcc_sun.ko` | `gcc_sm8750` | `aosp-first-stage+storage-modules` | `yes` |
| `phy_qcom_ufs.ko` | `phy_qcom_qmp_ufs` | `aosp-first-stage+storage-modules` | `yes` |
| `phy_qcom_ufs_qmp_v4_sun.ko` | `phy_qcom_qmp_ufs` | `aosp-first-stage+storage-modules` | `yes` |
| `qcom_stats.ko` | `qcom_rpmh_stats_v4` | `storage-modules` | `yes` |
| `qnoc_sun.ko` | `qnoc_sm8750` | `aosp-first-stage+storage-modules` | `yes` |
| `rpmh_regulator.ko` | `qcom_rpmh_regulator` | `aosp-first-stage+storage-modules` | `yes` |
| `rproc_qcom_common.ko` | `qcom_common` | `storage-modules` | `yes` |

## Limits

- A built or packaged module is not proof of probe or runtime success.
- The vendor_dlkm comparison uses the pinned LineageOS list, not a partition image.
- Other SoC variants are present in the shared reference lists.
