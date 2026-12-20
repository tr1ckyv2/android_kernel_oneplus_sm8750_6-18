// SPDX-License-Identifier: GPL-2.0-only
/*
 * Remaining temporary stubs for OnePlus/Qualcomm services that are not
 * ported to this kernel yet. The touchpanel notifier, FPGA services,
 * boot/project data and trackpoint report now come from their real
 * modules; the QTEE/SCM/TLMM/SPMI/LLCC/clock hooks, device_info and the
 * panel event notifier still need their kernel-side ports.
 */
#include <linux/module.h>
#include <linux/notifier.h>
#include <linux/types.h>
#include <linux/clk/qcom.h>
#include <linux/firmware/qcom/qcom_scm.h>
#include <linux/pinctrl/qcom-pinctrl.h>
#include <linux/qtee_shmbridge.h>
#include <linux/soc/qcom/llcc-qcom.h>
#include <linux/soc/qcom/spmi-pmic-arb.h>
#include <linux/soc/qcom/panel_event_notifier.h>
#include <soc/oplus/device_info.h>

bool qtee_shmbridge_is_enabled(void)
{
	return false;
}

int32_t qtee_shmbridge_allocate_shm(size_t size, struct qtee_shm *shm)
{
	return -EOPNOTSUPP;
}

void qtee_shmbridge_free_shm(struct qtee_shm *shm)
{
}

int qcom_scm_mem_protect_sd_ctrl(u32 devid, phys_addr_t mem_addr, u64 mem_size,
				 u32 vmid)
{
	return 0;
}

int llcc_configure_staling_mode(struct llcc_slice_desc *desc,
				struct llcc_staling_mode_params *p)
{
	return -EINVAL;
}

int llcc_notif_staling_inc_counter(struct llcc_slice_desc *desc)
{
	return -EINVAL;
}

bool msm_gpio_get_pin_address(unsigned int gpio, struct resource *res)
{
	return false;
}

int spmi_pmic_arb_map_address(const struct device *dev, u32 spmi_address,
			      struct resource *res_out)
{
	return -ENODEV;
}

int qcom_clk_set_flags(struct clk *clk, unsigned long flags)
{
	return 0;
}

int register_device_proc(char *name, char *version, char *vendor)
{
	return 0;
}

void panel_event_notification_trigger(enum panel_event_notifier_tag tag,
				      struct panel_event_notification *notification)
{
}
