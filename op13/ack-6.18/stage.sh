#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Stage the downstream drivers in a dedicated, cached ACK checkout.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
lineage="$(cd "$here/../.." && pwd)"
ack="$(cd "${1:?Pass the dedicated android17-6.18 checkout}" && pwd)"
[[ "$ack" != "$lineage" ]]
grep -qx 'VERSION = 6' "$ack/Makefile"
grep -qx 'PATCHLEVEL = 18' "$ack/Makefile"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT

# Always start from the original sources. Keep unchanged mtimes for Kbuild.
clk=drivers/clk/qcom
pins=drivers/pinctrl/qcom
dt=arch/arm64/boot/dts/dodge
header=include/dt-bindings/clock/qcom,tcsrcc-sun.h
gpucc_header=include/dt-bindings/clock/qcom,gpucc-sun.h
gxclkctl_header=include/dt-bindings/clock/qcom,gxclkctl-sun.h
dispcc_header=include/dt-bindings/clock/qcom,dispcc-sun.h
camcc_header=include/dt-bindings/clock/qcom,camcc-sun.h
cambist_header=include/dt-bindings/clock/qcom,cambistmclkcc-sun.h
video_header=include/dt-bindings/clock/qcom,videocc-sun.h
eva_header=include/dt-bindings/clock/qcom,evacc-sun.h
mkdir -p "$tmp/$clk" "$tmp/$pins" "$tmp/$dt" "$tmp/$(dirname "$header")"
cp "$lineage/$clk/tcsrcc-sun.c" "$tmp/$clk/"
cp "$lineage/$clk/gpucc-sun.c" "$tmp/$clk/"
cp "$lineage/$clk/dispcc-sun.c" "$tmp/$clk/"
cp "$lineage/$clk/camcc-sun.c" "$tmp/$clk/"
cp "$lineage/$clk/cambistmclkcc-sun.c" "$tmp/$clk/"
cp "$lineage/$clk/videocc-sun.c" "$tmp/$clk/"
cp "$lineage/$clk/evacc-sun.c" "$tmp/$clk/"
cp "$lineage/$clk/debugcc-sun.c" "$tmp/$clk/"
cp "$here/clk-debug.c" "$tmp/$clk/clk-debug.c"
cp "$here/clk-debug.h" "$tmp/$clk/clk-debug.h"
cp "$lineage/$pins/pinctrl-sun.c" "$tmp/$pins/"
cp "$lineage/$header" "$tmp/$header"
cp "$lineage/$gpucc_header" "$tmp/$gpucc_header"
cp "$lineage/$gxclkctl_header" "$tmp/$gxclkctl_header"
cp "$lineage/$dispcc_header" "$tmp/$dispcc_header"
cp "$lineage/$camcc_header" "$tmp/$camcc_header"
cp "$lineage/$cambist_header" "$tmp/$cambist_header"
cp "$lineage/$video_header" "$tmp/$video_header"
cp "$lineage/$eva_header" "$tmp/$eva_header"
for path in clk-rpmh.c clk-branch.c clk-branch.h clk-alpha-pll.c clk-alpha-pll.h gcc-sm8750.c; do
    git -C "$ack" show "HEAD:$clk/$path" > "$tmp/$clk/$path"
done
git -C "$tmp" apply --whitespace=error "$here/gcc-sm8750-rpm.patch"
git -C "$tmp" apply --whitespace=error "$here/tcsrcc-sun.patch" "$here/pinctrl-sun.patch" \
    "$here/clk-rpmh-sun.patch" "$here/clk-branch-sun.patch" "$here/gpucc-sun.patch" "$here/dispcc-sun.patch" \
    "$here/camcc-sun.patch" "$here/cambistmclkcc-sun.patch" \
    "$here/videocc-sun.patch" "$here/evacc-sun.patch" \
    "$here/clk-alpha-pll-sun.patch"
git -C "$tmp" apply --whitespace=error "$here/clock-pm-sun.patch"
mkdir -p "$tmp/drivers/mailbox"
cp "$here/qcom_cpucp.c" "$tmp/drivers/mailbox/"
for path in drivers/Kconfig "$clk/Makefile" "$pins/Makefile" drivers/mailbox/Makefile; do
    git -C "$ack" show "HEAD:$path" > "$tmp/$path"
done
cat "$here/Kconfig" "$here/dlkm-wave1.kconfig" > "$tmp/drivers/Kconfig.dodge"
printf '\nsource "drivers/Kconfig.dodge"\n' >> "$tmp/drivers/Kconfig"
printf '\nobj-$(CONFIG_SM_TCSRCC_SUN) += tcsrcc-sun.o\n' >> "$tmp/$clk/Makefile"
printf '\nobj-$(CONFIG_SM_GPUCC_SUN) += gpucc-sun.o\n' >> "$tmp/$clk/Makefile"
printf '\nobj-$(CONFIG_SM_DISPCC_SUN) += dispcc-sun.o\n' >> "$tmp/$clk/Makefile"
printf '\nobj-$(CONFIG_SM_CAMCC_SUN) += camcc-sun.o\n' >> "$tmp/$clk/Makefile"
printf '\nobj-$(CONFIG_SM_CAMBISTMCLKCC_SUN) += cambistmclkcc-sun.o\n' >> "$tmp/$clk/Makefile"
printf '\nobj-$(CONFIG_SM_VIDEOCC_SUN) += videocc-sun.o\n' >> "$tmp/$clk/Makefile"
printf '\nobj-$(CONFIG_SM_EVACC_SUN) += evacc-sun.o\n' >> "$tmp/$clk/Makefile"
printf '\nobj-$(CONFIG_QCOM_CLK_DEBUG) += clk-debug.o\n' >> "$tmp/$clk/Makefile"
printf '\nobj-$(CONFIG_SM_DEBUGCC_SUN) += debugcc-sun.o\n' >> "$tmp/$clk/Makefile"
printf '\nobj-$(CONFIG_PINCTRL_SUN) += pinctrl-sun.o\n' >> "$tmp/$pins/Makefile"
printf '\nobj-$(CONFIG_DODGE_CPUCP) += qcom_cpucp.o\n' >> "$tmp/drivers/mailbox/Makefile"

# ACK builds .dtbo from .dtso. Keep Lineage's vendor repo unchanged.
vendor="$lineage/arch/arm64/boot/dts/vendor"
cp -a "$vendor/qcom" "$vendor/oplus" "$tmp/$dt/"
python3 "$here/qup.py" "$tmp/$dt"
git -C "$tmp" apply --whitespace=error "$here/sun-mtp.patch"
spmi=drivers/spmi/spmi-pmic-arb.c
mkdir -p "$tmp/$(dirname "$spmi")"
git -C "$ack" show "HEAD:$spmi" > "$tmp/$spmi"
git -C "$tmp" apply --whitespace=error "$here/spmi-dodge.patch"
python3 "$here/map-dt.py" "$ack" "$tmp/$dt"
python3 "$here/rpmh-dt.py" "$tmp/$dt"
cp "$here"/dodge-*.dtsi "$tmp/$dt/"
for path in qcom/display/display/sun-sde-display-mtp.dtsi \
    qcom/display/oplus/dodge-23821-display-sun-overlay.dtsi; do
    test -f "$tmp/$dt/$path" || { echo "Missing vendor display DT source: $path" >&2; exit 1; }
done
repeater=drivers/phy/qualcomm/phy-qcom-eusb2-repeater.c
mkdir -p "$tmp/$(dirname "$repeater")"
git -C "$ack" show "HEAD:$repeater" > "$tmp/$repeater"
git -C "$tmp" apply --whitespace=error "$here/pmih010x.patch"
for path in drivers/phy/qualcomm/phy-qcom-qmp-ufs.c drivers/ufs/host/ufs-qcom.c drivers/soc/qcom/ice.c; do
    mkdir -p "$tmp/$(dirname "$path")"
    git -C "$ack" show "HEAD:$path" > "$tmp/$path"
done
git -C "$tmp" apply --whitespace=error "$here/dodge-ufs.patch" "$here/dodge-ice-hwkm.patch"
mkdir -p "$tmp/drivers/power/reset"
cp "$here/qcom-reboot-reason.c" "$tmp/drivers/power/reset/"
git -C "$ack" show "HEAD:drivers/power/reset/Makefile" > "$tmp/drivers/power/reset/Makefile"
printf '\nobj-$(CONFIG_POWER_RESET_QCOM_REBOOT_REASON) += qcom-reboot-reason.o\n' >> "$tmp/drivers/power/reset/Makefile"
socq=drivers/soc/qcom
mkdir -p "$tmp/$socq"
cp "$here/pmic-pon-log.c" "$here/boot_stats.c" "$tmp/$socq/"
git -C "$ack" show "HEAD:$socq/Makefile" > "$tmp/$socq/Makefile"
printf '\nobj-$(CONFIG_QTI_PMIC_PON_LOG) += pmic-pon-log.o\n' >> "$tmp/$socq/Makefile"
printf 'obj-$(CONFIG_DODGE_BOOT_STATS) += boot_stats.o\n' >> "$tmp/$socq/Makefile"
cp "$here/qcom_cpuss_sleep_stats_v4.c" "$here/qcom_rpmh_stats_v4.c" "$tmp/$socq/"
cp "$here/qcom_rpmh_stats_layout.h" "$tmp/$socq/"
mkdir -p "$tmp/include/soc/qcom"
cp "$here/qcom_stats.h" "$tmp/include/soc/qcom/"
printf 'obj-$(CONFIG_QCOM_CPUSS_SLEEP_STATS_V4) += qcom_cpuss_sleep_stats_v4.o\n' >> "$tmp/$socq/Makefile"
printf 'obj-$(CONFIG_DODGE_RPMH_STATS_V4) += qcom_rpmh_stats_v4.o\n' >> "$tmp/$socq/Makefile"
cp "$here/smp2p_sleepstate.c" "$tmp/$socq/"
printf 'obj-$(CONFIG_DODGE_SMP2P_SLEEPSTATE) += smp2p_sleepstate.o\n' >> "$tmp/$socq/Makefile"
cp "$here/secure-buffer.c" "$tmp/$socq/secure_buffer.c"
cp "$here/trace-secure-buffer.h" "$tmp/$socq/trace_secure_buffer.h"
printf 'obj-$(CONFIG_QCOM_SECURE_BUFFER) += secure_buffer.o\n' >> "$tmp/$socq/Makefile"
# Legacy RPMh proxy consumer support used by the Sun regulator bindings.
reg=drivers/regulator
mkdir -p "$tmp/$reg" "$tmp/include/linux/regulator"
cp "$lineage/$reg/proxy-consumer.c" "$tmp/$reg/proxy-consumer.c"
cp "$lineage/include/linux/regulator/proxy-consumer.h" "$tmp/include/linux/regulator/proxy-consumer.h"
mkdir -p "$tmp/include/dt-bindings/regulator"
cp "$lineage/include/dt-bindings/regulator/qcom,rpmh-regulator-levels.h" "$tmp/include/dt-bindings/regulator/qcom,rpmh-regulator-levels.h"
cp "$here/qcom-rpmh-regulator-legacy.c" "$tmp/$reg/qcom-rpmh-regulator-legacy.c"
for path in "$reg/Kconfig" "$reg/Makefile"; do
    git -C "$ack" show "HEAD:$path" > "$tmp/$path"
done
cat >> "$tmp/$reg/Kconfig" <<'EOF'

config REGULATOR_PROXY_CONSUMER
	tristate "Boot time regulator proxy consumer support"
	help
	  This library provides support for boot time regulator proxy requests.
	  It can enforce a specified voltage range, set a minimum current,
	  and/or keep a regulator enabled.  It is needed in circumstances where
	  reducing one or more of these three quantities will cause hardware to
	  stop working if performed before the driver managing the hardware has
	  probed.

config REGULATOR_PROXY_CONSUMER_LEGACY
	bool "Legacy proxy consumer unvoting support"
	depends on REGULATOR_PROXY_CONSUMER
	help
	  By default, the proxy consumer library unvotes the proxy requests made
	  for a given device when the sync_state() callback of the device is
	  called after all of its consumers have probed.  When this legacy
	  unvoting feature is enabled, unvoting happens unconditionally at
	  late_initcall_sync() instead of per-device via sync_state()
	  callback calls.
EOF
printf '\nobj-$(CONFIG_REGULATOR_PROXY_CONSUMER) += proxy-consumer.o\n' >> "$tmp/$reg/Makefile"
printf 'obj-$(CONFIG_REGULATOR_QCOM_RPMH) += qcom-rpmh-regulator-legacy.o\n' >> "$tmp/$reg/Makefile"
# Downstream mem_buf sharing and message queue drivers adapted to ACK 6.18.
mb=drivers/soc/qcom/mem_buf
mkdir -p "$tmp/$mb" "$tmp/include/linux" "$tmp/include/uapi/linux"
cp "$here"/mem-buf/*.c "$here"/mem-buf/*.h "$here"/mem-buf/Makefile "$tmp/$mb/"
cp "$here"/mem-buf/include/linux/*.h "$tmp/include/linux/"
cp "$here"/mem-buf/include/uapi/linux/mem-buf.h "$tmp/include/uapi/linux/"
printf 'obj-$(CONFIG_QCOM_MEM_BUF) += mem_buf/\n' >> "$tmp/$socq/Makefile"
heaps=drivers/dma-buf/heaps
mkdir -p "$tmp/$heaps" "$tmp/include/linux" "$tmp/include/dt-bindings/arm/msm"
for file in qcom_dma_heap.c qcom_dt_parser.c qcom_dt_parser.h qcom_sg_ops.c qcom_sg_ops.h qcom_dma_heap_priv.h qcom_system_heap.c qcom_system_heap.h qcom_dynamic_page_pool.c qcom_dynamic_page_pool.h qcom_cma_heap.c qcom_cma_heap.h; do
    cp "$here/dmaheaps/$file" "$tmp/$heaps/"
done
cp "$here/dmaheaps/qcom_dma_heap.h" "$here/dmaheaps/qcom_dma_heap_dt_constants.h" "$tmp/include/linux/"
cp "$here/dmaheaps/qcom_dma_heap_dt_constants.h" "$tmp/include/dt-bindings/arm/msm/"
git -C "$ack" show "HEAD:$heaps/Makefile" > "$tmp/$heaps/Makefile"
cat >> "$tmp/$heaps/Makefile" <<'EOF'
obj-$(CONFIG_QCOM_DMABUF_HEAPS) += qcom_dma_heaps.o
qcom_dma_heaps-y := qcom_dma_heap.o qcom_dt_parser.o qcom_sg_ops.o
qcom_dma_heaps-$(CONFIG_QCOM_DMABUF_HEAPS_SYSTEM) += qcom_system_heap.o qcom_dynamic_page_pool.o
qcom_dma_heaps-$(CONFIG_QCOM_DMABUF_HEAPS_CMA) += qcom_cma_heap.o
EOF
iommu=drivers/iommu
mkdir -p "$tmp/$iommu"
cp "$here/iommu-logger.c" "$here/iommu-logger.h" "$tmp/$iommu/"
cp "$here/iommu-logger.h" "$tmp/include/linux/iommu-logger.h"
git -C "$ack" show "HEAD:$iommu/Makefile" > "$tmp/$iommu/Makefile"
printf '\nobj-$(CONFIG_QTI_IOMMU_SUPPORT) += iommu-logger.o\n' >> "$tmp/$iommu/Makefile"
cp "$here/qcom-iommu-util.c" "$here/qcom-iommu-ranges.h" "$tmp/$iommu/"
cp "$here/qcom-iommu-util.h" "$tmp/include/linux/"
printf 'obj-$(CONFIG_DODGE_IOMMU_UTIL) += qcom_iommu_util.o\n' >> "$tmp/$iommu/Makefile"
printf 'qcom_iommu_util-y := qcom-iommu-util.o\n' >> "$tmp/$iommu/Makefile"
# Preserve bootloader SMR/S2CR mappings and delay stage-1 translation for
# clients with qcom,handoff-smrs / qcom,iommu-earlymap.
smmu=drivers/iommu/arm/arm-smmu
mkdir -p "$tmp/$smmu"
for file in arm-smmu.c arm-smmu.h; do
    git -C "$ack" show "HEAD:$smmu/$file" > "$tmp/$smmu/$file"
done
git -C "$tmp" apply --whitespace=error "$here/arm-smmu-handoff.patch"
gh=drivers/virt/gunyah
mkdir -p "$tmp/$gh" "$tmp/include/linux/gunyah" "$tmp/include/trace/events" "$tmp/include/soc/qcom" "$tmp/arch/arm64/gunyah"
git -C "$ack" show "HEAD:$gh/Makefile" > "$tmp/$gh/Makefile"
cp "$here/gh_ctrl.c" "$tmp/$gh/"
# Downstream Gunyah RM/doorbell/msgq compatibility modules built on the ACK
# native hypercall layer. The ACK hypercall file gains bell recv/reset.
cp "$here"/gunyah/include/linux/gunyah/*.h "$tmp/include/linux/gunyah/"
cp "$here"/gunyah/include/linux/gunyah/hcall_dbl.h "$here"/gunyah/include/linux/gunyah/hcall_msgq.h "$tmp/$gh/"
cp "$here/gunyah/gh_dbl.c" "$here/gunyah/gh_msgq.c" "$here/gunyah/gh_guest_pops.c" "$here/gunyah/gh_guest_pops.h" "$here/gunyah/gh_rm_core.c" "$here/gunyah/gh_rm_iface.c" "$here/gunyah/gh_rm_irq.c" "$here/gunyah/gh_rm_drv_private.h" "$tmp/$gh/"
cp "$here/gunyah/include/trace/events/gunyah.h" "$tmp/include/trace/events/"
cp "$here/gunyah/include/soc/qcom/secure_buffer.h" "$tmp/include/soc/qcom/"
git -C "$ack" show "HEAD:arch/arm64/gunyah/gunyah_hypercall.c" > "$tmp/arch/arm64/gunyah/gunyah_hypercall.c"
git -C "$ack" show "HEAD:include/linux/gunyah.h" > "$tmp/include/linux/gunyah.h"
git -C "$tmp" apply --whitespace=error "$here/dodge-gunyah.patch"
printf '\nobj-$(CONFIG_DODGE_GUNYAH_CTRL) += gh_ctrl.o\n' >> "$tmp/$gh/Makefile"
printf 'obj-$(CONFIG_GH_DBL) += gh_dbl.o\n' >> "$tmp/$gh/Makefile"
printf 'obj-$(CONFIG_GH_MSGQ) += gh_msgq.o\n' >> "$tmp/$gh/Makefile"
printf 'obj-$(CONFIG_GH_RM_DRV) += gh_rm_drv.o\n' >> "$tmp/$gh/Makefile"
printf 'gh_rm_drv-y := gh_rm_core.o gh_rm_iface.o gh_rm_irq.o gh_guest_pops.o\n' >> "$tmp/$gh/Makefile"
# QRTR Gunyah transport adapted to the ACK net/qrtr endpoint API.
qr=net/qrtr
mkdir -p "$tmp/$qr"
cp "$here/qrtr-gunyah.c" "$tmp/$qr/gunyah.c"
git -C "$ack" show "HEAD:$qr/Makefile" > "$tmp/$qr/Makefile"
git -C "$ack" show "HEAD:$qr/Kconfig" > "$tmp/$qr/Kconfig"
printf '\nobj-$(CONFIG_QRTR_GUNYAH) += qrtr-gunyah.o\nqrtr-gunyah-y := gunyah.o\n' >> "$tmp/$qr/Makefile"
printf '\nconfig QRTR_GUNYAH\n\ttristate "Gunyah IPC Router transport"\n\tdepends on QRTR && GH_RM_DRV && GH_DBL\n\thelp\n\t  QRTR transport over Gunyah doorbells and shared memory.\n' >> "$tmp/$qr/Kconfig"
for path in fs/pstore/{ram.c,ram_core.c,ram_internal.h} init/main.c \
    arch/arm64/kernel/setup.c drivers/firmware/psci/psci.c; do
    mkdir -p "$tmp/$(dirname "$path")"
    git -C "$ack" show "HEAD:$path" > "$tmp/$path"
done
mkdir -p "$tmp/include/linux"
cp "$here/dodge-progress.h" "$tmp/include/linux/dodge-progress.h"
git -C "$tmp" apply --whitespace=error "$here/dodge-progress.patch"
scmi=drivers/firmware/arm_scmi
mkdir -p "$tmp/$scmi"
cp "$here/qcom_scmi_vendor.c" "$here/qcom_scmi_client.c" "$tmp/$scmi/"
cp "$here/qcom_scmi_vendor.h" "$tmp/include/linux/"
git -C "$ack" show "HEAD:$scmi/Makefile" > "$tmp/$scmi/Makefile"
printf '\nobj-$(CONFIG_QCOM_SCMI_VENDOR) += qcom_scmi_vendor.o\n' >> "$tmp/$scmi/Makefile"
printf 'obj-$(CONFIG_QCOM_SCMI_CLIENT) += qcom_scmi_client.o\n' >> "$tmp/$scmi/Makefile"
cp "$here/c1dcvs_scmi_v2.c" "$tmp/$socq/"
printf 'obj-$(CONFIG_QTI_C1DCVS_SCMI_V2) += c1dcvs_scmi_v2.o\n' >> "$tmp/$socq/Makefile"
for base in sun sun-v2 sun-tp sun-tp-v2 sunp sunp-v2 sunp-tp sunp-tp-v2; do
    printf '#include "dodge-bindings.h"\n#include "qcom/%s.dts"\n#include "dodge-soc.dtsi"\n' "$base" > "$tmp/$dt/$base.dts"
    printf 'dtb-y += %s.dtb\n' "$base" >> "$tmp/$dt/Makefile"
done
for overlay in dodge-{23821,23893}-sun-overlay{,-T0}; do
    printf '#include "dodge-bindings.h"\n#include "oplus/%s.dts"\n#include "dodge-display.dtsi"\n' "$overlay" > "$tmp/$dt/$overlay.dtso"
    printf 'dtb-y += %s.dtbo\n' "$overlay" >> "$tmp/$dt/Makefile"
done

# First DLKM wave: stage downstream drivers missing from the ACK tree.
wave1_src=(
    kernel/msm_sysstats.c
    drivers/irqchip/msm_show_resume_irq.c
    drivers/soc/qcom/qcom_cpuss_sleep_stats.c
    drivers/cpuidle/governors/qcom-lpm.c
    drivers/cpuidle/governors/qcom-cluster-lpm.c
    drivers/cpuidle/governors/qcom-lpm-sysfs.c
    drivers/input/misc/qpnp-power-on.c
    drivers/input/misc/qcom-hv-haptics.c
    drivers/input/misc/qcom-hv-haptics-debugfs.c
    drivers/iio/adc/qcom-spmi-adc5-gen3.c
    drivers/iio/adc/qcom-vadc-common.c
    drivers/iio/adc/qti-glink-adc.c
    drivers/mfd/qcom-i2c-pmic.c
    drivers/tty/serial/msm_geni_serial.c
    drivers/i2c/busses/i2c-msm-geni.c
    drivers/spi/spi-msm-geni.c
    drivers/i3c/master/i3c-master-msm-geni.c
    drivers/dma/qcom/msm_gpi.c
    drivers/soc/qcom/crm-v2.c
    drivers/soc/qcom/pcie-pdc.c
    drivers/usb/phy/phy-msm-ssusb-qmp.c
    drivers/usb/phy/phy-msm-snps-eusb2.c
    drivers/usb/phy/phy-msm-m31-eusb2.c
    drivers/usb/repeater/repeater.c
    drivers/usb/repeater/repeater-qti-pmic-eusb2.c
    drivers/usb/redriver/redriver.c
    drivers/usb/typec/ucsi/ucsi_qti_glink.c
    drivers/soc/qcom/altmode-glink.c
    drivers/soc/qcom/qti_pmic_glink.c
    drivers/regulator/qti-fixed-regulator.c
    drivers/regulator/qcom-amoled-regulator.c
    drivers/leds/leds-qti-flash.c
    drivers/leds/leds-qpnp-vibrator-ldo.c
)
wave1_hdr=(
    drivers/cpuidle/governors/qcom-lpm.h
    drivers/cpuidle/governors/trace-qcom-lpm.h
    drivers/cpuidle/governors/trace-cluster-lpm.h
    drivers/dma/qcom/msm_gpi_mmio.h
    drivers/i2c/busses/i2c-qup-trace.h
    drivers/i3c/master/i3c-qup-trace.h
    drivers/soc/qcom/trace-crm.h
    drivers/spi/spi-qup-trace.h
    drivers/tty/serial/serial_trace.h
    include/dt-bindings/iio/qcom,spmi-vadc.h
    include/dt-bindings/input/qcom,qpnp-power-on.h
    include/linux/adc-tm-clients.h
    include/linux/iio/adc/qcom-vadc-common.h
    include/linux/input/qpnp-power-on.h
    include/linux/ipc_logging.h
    include/linux/leds-qti-flash.h
    include/linux/msm_gpi.h
    include/linux/msm_sysstats.h
    include/linux/pinctrl/qcom-pinctrl.h
    include/linux/pogo_common.h
    include/linux/qcom-geni-se-common.h
    include/linux/qpnp/qpnp-pbs.h
    include/linux/qti-regmap-debugfs.h
    include/linux/regulator/debug-regulator.h
    include/linux/sched/walt.h
    include/linux/soc/qcom/altmode-glink.h
    include/linux/soc/qcom/battery_charger.h
    include/linux/soc/qcom/qcom_hv_haptics.h
    include/linux/soc/qcom/qti_pmic_glink.h
    include/linux/usb/dwc3-msm.h
    include/linux/usb/redriver.h
    include/linux/usb/repeater.h
    include/linux/usb/ucsi_glink.h
    include/soc/oplus/system/boot_mode.h
    include/soc/qcom/crm.h
    include/soc/qcom/pcie-pdc.h
    include/trace/events/qcom_haptics.h
    include/uapi/linux/msm_geni_serial.h
    include/uapi/linux/msm_sysstats.h
)
for path in "${wave1_src[@]}" "${wave1_hdr[@]}"; do
    mkdir -p "$tmp/$(dirname "$path")"
    cp "$lineage/$path" "$tmp/$path"
done
mkdir -p "$tmp/drivers/misc/vibrator/haptic_feedback"
cp "$here/haptic_feedback.h" "$tmp/drivers/misc/vibrator/haptic_feedback/haptic_feedback.h"
wave1_makefile() {
    local path="$1"; shift
    mkdir -p "$tmp/$(dirname "$path")"
    git -C "$ack" show "HEAD:$path" > "$tmp/$path"
    printf '\n' >> "$tmp/$path"
    for line in "$@"; do printf '%s\n' "$line" >> "$tmp/$path"; done
}
wave1_makefile kernel/Makefile \
    'obj-$(CONFIG_MSM_SYSSTATS) += msm_sysstats.o'
wave1_makefile drivers/irqchip/Makefile \
    'obj-$(CONFIG_QCOM_SHOW_RESUME_IRQ) += msm_show_resume_irq.o'
printf '\nobj-$(CONFIG_QCOM_CPUSS_SLEEP_STATS) += qcom_cpuss_sleep_stats.o\n' >> "$tmp/$socq/Makefile"
printf 'obj-$(CONFIG_QCOM_CRM_V2) += crm-v2.o\n' >> "$tmp/$socq/Makefile"
printf 'obj-$(CONFIG_QCOM_PCIE_PDC) += pcie-pdc.o\n' >> "$tmp/$socq/Makefile"
printf 'obj-$(CONFIG_QTI_ALTMODE_GLINK) += altmode-glink.o\n' >> "$tmp/$socq/Makefile"
printf 'obj-$(CONFIG_QTI_PMIC_GLINK) += qti_pmic_glink.o\n' >> "$tmp/$socq/Makefile"
wave1_makefile drivers/cpuidle/governors/Makefile \
    'CFLAGS_qcom_lpm.o := -I$(src)' \
    'obj-$(CONFIG_CPU_IDLE_GOV_QCOM_LPM) += qcom_lpm.o' \
    'qcom_lpm-y += qcom-lpm.o' \
    'qcom_lpm-y += qcom-cluster-lpm.o' \
    'qcom_lpm-y += qcom-lpm-sysfs.o'
wave1_makefile drivers/input/misc/Makefile \
    'obj-$(CONFIG_INPUT_QPNP_POWER_ON) += qpnp-power-on.o' \
    'obj-$(CONFIG_INPUT_QCOM_HV_HAPTICS) += qcom-hv-haptics.o'
wave1_makefile drivers/iio/adc/Makefile \
    'obj-$(CONFIG_QCOM_SPMI_ADC5_GEN3) += qcom-spmi-adc5-gen3.o' \
    'obj-$(CONFIG_QTI_GLINK_ADC) += qti-glink-adc.o'
wave1_makefile drivers/mfd/Makefile \
    'obj-$(CONFIG_MFD_I2C_PMIC) += qcom-i2c-pmic.o'
wave1_makefile drivers/tty/serial/Makefile \
    'CFLAGS_msm_geni_serial.o := -D__DISABLE_TRACE_MMIO__' \
    'obj-$(CONFIG_SERIAL_MSM_GENI) += msm_geni_serial.o'
wave1_makefile drivers/i2c/busses/Makefile \
    'obj-$(CONFIG_I2C_MSM_GENI) += i2c-msm-geni.o'
wave1_makefile drivers/spi/Makefile \
    'obj-$(CONFIG_SPI_MSM_GENI) += spi-msm-geni.o'
wave1_makefile drivers/i3c/master/Makefile \
    'obj-$(CONFIG_I3C_MASTER_MSM_GENI) += i3c-master-msm-geni.o'
wave1_makefile drivers/dma/qcom/Makefile \
    'obj-$(CONFIG_MSM_GPI_DMA) += msm_gpi.o'
wave1_makefile drivers/usb/Makefile \
    'obj-$(CONFIG_USB_REPEATER) += repeater/' \
    'obj-$(CONFIG_USB_REDRIVER) += redriver/'
mkdir -p "$tmp/drivers/usb/repeater" "$tmp/drivers/usb/redriver"
printf 'obj-$(CONFIG_USB_REPEATER) += repeater.o\nobj-$(CONFIG_QTI_PMIC_EUSB2_REPEATER) += repeater-qti-pmic-eusb2.o\n' > "$tmp/drivers/usb/repeater/Makefile"
printf 'obj-$(CONFIG_USB_REDRIVER) += redriver.o\n' > "$tmp/drivers/usb/redriver/Makefile"
wave1_makefile drivers/usb/phy/Makefile \
    'obj-$(CONFIG_USB_MSM_SSPHY_QMP) += phy-msm-ssusb-qmp.o' \
    'obj-$(CONFIG_USB_MSM_EUSB2_PHY) += phy-msm-snps-eusb2.o' \
    'obj-$(CONFIG_USB_M31_MSM_EUSB2_PHY) += phy-msm-m31-eusb2.o'
wave1_makefile drivers/usb/typec/ucsi/Makefile \
    'obj-$(CONFIG_UCSI_QTI_GLINK) += ucsi_qti_glink.o'
wave1_makefile drivers/regulator/Makefile \
    'obj-$(CONFIG_REGULATOR_QCOM_RPMH) += qcom-rpmh-regulator-legacy.o' \
    'obj-$(CONFIG_REGULATOR_PROXY_CONSUMER) += proxy-consumer.o' \
    'obj-$(CONFIG_REGULATOR_QTI_FIXED_VOLTAGE) += qti-fixed-regulator.o' \
    'obj-$(CONFIG_REGULATOR_QCOM_AMOLED) += qcom-amoled-regulator.o'
wave1_makefile drivers/leds/Makefile \
    'obj-$(CONFIG_LEDS_QTI_FLASH) += leds-qti-flash.o' \
    'obj-$(CONFIG_LEDS_QPNP_VIBRATOR_LDO) += leds-qpnp-vibrator-ldo.o'
git -C "$tmp" apply --whitespace=error "$here/dlkm-wave1.patch"

# TEE/KeyMint stack: QTEE shared memory bridge, QSEECOM proxy, SI-CORE and
# the SMC Invoke compatibility driver. The ACK SCM driver is extended with
# the downstream SMC Invoke and shm bridge entry points.
tee_fw=drivers/firmware/qcom
mkdir -p "$tmp/$tee_fw/si_core/xts" \
    "$tmp/drivers/misc/smcinvoke/compat" "$tmp/drivers/misc/smcinvoke/misc" \
    "$tmp/include/linux/firmware/qcom" "$tmp/include/linux" \
    "$tmp/include/soc/qcom" "$tmp/include/uapi/linux"
cp "$here/tee/si_core/"*.c "$here/tee/si_core/"*.h \
   "$here/tee/si_core/Makefile" "$here/tee/si_core/Kconfig" "$tmp/$tee_fw/si_core/"
cp "$here/tee/si_core/xts/"*.c "$tmp/$tee_fw/si_core/xts/"
cp "$here/tee/qtee_shmbridge.c" "$here/tee/qtee_shmbridge_internal.h" "$tmp/$tee_fw/"
cp "$here/tee/qseecom_proxy.c" "$tmp/drivers/misc/"
cp "$here/tee/headers/include/linux/firmware/qcom/"*.h "$tmp/include/linux/firmware/qcom/"
cp "$here/tee/headers/include/linux/"*.h "$tmp/include/linux/"
cp "$here/tee/headers/include/soc/qcom/"*.h "$tmp/include/soc/qcom/"
cp "$here/tee/headers/include/uapi/linux/"*.h "$tmp/include/uapi/linux/"
cp "$here/tee/smcinvoke/"*.h "$tmp/drivers/misc/smcinvoke/"
cp "$here/tee/smcinvoke/misc/"*.h "$tmp/drivers/misc/smcinvoke/misc/"
cp "$here/tee/smcinvoke/compat/"*.c "$here/tee/smcinvoke/compat/"*.h \
   "$tmp/drivers/misc/smcinvoke/compat/"
cp "$here/tee/smcinvoke/Makefile" "$tmp/drivers/misc/smcinvoke/"
for path in $tee_fw/qcom_scm.c $tee_fw/qcom_scm-smc.c \
            include/linux/firmware/qcom/qcom_scm.h \
            $tee_fw/Makefile $tee_fw/Kconfig drivers/misc/Makefile; do
    git -C "$ack" show "HEAD:$path" > "$tmp/$path"
    sed -i 's/\r$//' "$tmp/$path"
done
git -C "$tmp" apply --whitespace=error "$here/tee-port.patch"

while IFS= read -r -d '' path; do
    dest="$ack/${path#"$tmp"/}"
    if ! cmp -s "$path" "$dest"; then
        install -Dm644 "$path" "$dest"
    fi
done < <(find "$tmp" -type f -print0)

# Stage the pinned OnePlus 13 display techpack and service modules.
reference="${OP13_CACHE:-$HOME/.cache/op13-618}/reference-sources"
vendor_src="$reference/sm8750-vendor-d50b305f7da9e14715a25120a4ac7b1a4b8b97c3"
display_src="$vendor_src/vendor/qcom/opensource/display-drivers"
display="$ack/vendor/qcom/opensource/display-drivers"
modules="$ack/vendor/oplus/op13-modules"
rm -rf "$display" "$modules"
if [[ -d "$vendor_src" ]]; then
    # Shared OnePlus headers used by both the display and service modules.
    mkdir -p "$ack/include/soc/oplus/boot" "$ack/include/soc/oplus/system"
    cp "$vendor_src/vendor/oplus/kernel/boot/include/"*.h "$ack/include/soc/oplus/boot/"
    cp "$vendor_src/vendor/oplus/kernel/boot/include/"*.h "$ack/include/soc/oplus/system/"
    cp "$vendor_src/vendor/oplus/kernel/device_info/device_info/device_info.h" \
        "$vendor_src/vendor/oplus/kernel/touchpanel/touchpanel_notify/touchpanel_event_notify.h" \
        "$vendor_src/vendor/oplus/kernel/device_info/oplus_fpga/fpga_notify/fpga_notify.h" \
        "$ack/include/soc/oplus/"
    cp "$vendor_src/vendor/oplus/kernel/multimedia/feedback/common/oplus_mm_kevent_fb.h" \
        "$ack/include/soc/oplus/system/"
    cp "$display_src/oplus/common/trackpoint/oplus_trackpoint_report.h" \
        "$ack/include/soc/oplus/"

    if [[ -d "$display_src" ]]; then
        mkdir -p "$(dirname "$display")"
        cp -a "$display_src" "$display"
        git -C "$display" apply --whitespace=error "$here/display/display.patch"
        cp "$here/display/dodge_display_stubs.c" "$display/oplus/SM8750/dodge_display_stubs.c"
        overlay="$display/display-include"
        mkdir -p "$overlay/soc/oplus/system"
        ln -s "$ack/include/soc/oplus/device_info.h" "$overlay/soc/oplus/device_info.h"
        ln -s "$ack/include/soc/oplus/touchpanel_event_notify.h" "$overlay/soc/oplus/touchpanel_event_notify.h"
        cp -a "$ack/include/soc/oplus/system/." "$overlay/soc/oplus/system/"
        ln -s "$ack/include/soc/oplus/boot" "$overlay/soc/oplus/boot"
        ln -s "$ack/include/soc/oplus/oplus_trackpoint_report.h" "$overlay/soc/oplus/oplus_trackpoint_report.h"
        ln -s "$ack/include/soc/oplus/fpga_notify.h" "$overlay/soc/oplus/fpga_notify.h"
    else
        echo "Display techpack reference is not cached; skipping display staging"
    fi

    mkdir -p "$modules"/{buildvariant,cdt_integrity,oplusboot,oplus_charger_present,oplus_ftm_mode,boot_mode,projectinfo,trackpoint,tp_notify,fpga_notify,fpga_monitor}
    cmdline="$vendor_src/vendor/oplus/kernel/boot/cmdline_parser"
    cp "$cmdline/buildvariant.c" "$modules/buildvariant/"
    cp "$cmdline/cdt_integrity.c" "$modules/cdt_integrity/"
    cp "$cmdline/oplusboot.c" "$modules/oplusboot/"
    cp "$cmdline/oplus_charger_present.c" "$modules/oplus_charger_present/"
    cp "$cmdline/oplus_ftm_mode.c" "$modules/oplus_ftm_mode/"
    cp "$vendor_src/vendor/oplus/kernel/boot/bootmode/boot_mode.c" "$modules/boot_mode/"
    cp "$vendor_src/vendor/oplus/kernel/boot/oplus_projectinfo/qcom/oplus_project.c" "$modules/projectinfo/"
    cp "$display_src/oplus/common/trackpoint/oplus_trackpoint_report.c" "$modules/trackpoint/"
    cp "$vendor_src/vendor/oplus/kernel/touchpanel/touchpanel_notify/touchpanel_event_notify.c" \
       "$vendor_src/vendor/oplus/kernel/touchpanel/touchpanel_notify/touchpanel_event_notify.h" \
       "$modules/tp_notify/"
    cp "$vendor_src/vendor/oplus/kernel/device_info/oplus_fpga/fpga_notify/fpga_notify.c" \
       "$vendor_src/vendor/oplus/kernel/device_info/oplus_fpga/fpga_notify/fpga_notify.h" \
       "$modules/fpga_notify/"
    cp "$vendor_src/vendor/oplus/kernel/device_info/oplus_fpga/fpga_monitor/"*.c \
       "$vendor_src/vendor/oplus/kernel/device_info/oplus_fpga/fpga_monitor/"*.h \
       "$modules/fpga_monitor/"
    find "$modules" -type f \( -name '*.c' -o -name '*.h' \) -exec sed -i 's/\r$//' {} +
    git -C "$modules" apply --whitespace=error "$here/oplus-vendor.patch"

    # Keep each cmdline provider as its own module so the buildvariant.*,
    # oplusboot.*, oplus_ftm_mode.* and charger module parameter names match.
    for name in buildvariant cdt_integrity oplusboot oplus_charger_present oplus_ftm_mode; do
        printf 'obj-m += %s.o\n' "$name" > "$modules/$name/Makefile"
    done
    printf 'obj-m += boot_mode.o\n' > "$modules/boot_mode/Makefile"
    cat > "$modules/projectinfo/Makefile" <<'EOF'
obj-m += oplus_bsp_boot_projectinfo.o
oplus_bsp_boot_projectinfo-y := oplus_project.o
ccflags-y += -DCONFIG_OPLUS_SYSTEM_KERNEL_QCOM=1
EOF
    printf 'obj-m += oplus_trackpoint_report.o\n' > "$modules/trackpoint/Makefile"
    cat > "$modules/tp_notify/Makefile" <<'EOF'
obj-m += oplus_bsp_tp_notify.o
oplus_bsp_tp_notify-y := touchpanel_event_notify.o
EOF
    cat > "$modules/fpga_notify/Makefile" <<'EOF'
obj-m += oplus_bsp_fpga_notify.o
oplus_bsp_fpga_notify-y := fpga_notify.o
EOF
    cat > "$modules/fpga_monitor/Makefile" <<'EOF'
obj-m += oplus_bsp_fpga_monitor.o
oplus_bsp_fpga_monitor-y := fpga_monitor.o fpga_exception.o fpga_mid.o fpga_proc.o
ccflags-y += -DCONFIG_OPLUS_FPGA_NOTIFY=1 -I$(src)
EOF
else
    echo "OnePlus reference sources are not cached; skipping display and service module staging"
fi
