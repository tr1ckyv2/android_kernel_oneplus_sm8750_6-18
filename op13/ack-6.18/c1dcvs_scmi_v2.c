// SPDX-License-Identifier: GPL-2.0-only
/*
 * Based on the LineageOS SM8750 C1DCVS driver.
 * Copyright (c) 2022-2024 Qualcomm Innovation Center, Inc. All rights reserved.
 *
 * Initial ACK port: firmware-reported scalar settings only. No change to
 * frequency, thermal or power policy is made by probing or reading.
 */
#include <linux/cpu.h>
#include <linux/byteorder/generic.h>
#include <linux/device.h>
#include <linux/errno.h>
#include <linux/kobject.h>
#include <linux/kernel.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/qcom_scmi_vendor.h>
#include <linux/sysfs.h>

#define C1DCVS_ALGO_STR 0x433144435653ULL /* C1DCVS */

enum c1dcvs_param {
	PARAM_ENABLE_C1DCVS = 1,
	PARAM_ENABLE_TRACE,
	PARAM_IPC_THRESH,
	PARAM_EFREQ_THRESH,
	PARAM_HYSTERESIS,
	PARAM_C1DCVS_OPT_MODE,
};

static int c1dcvs_read(enum c1dcvs_param param, u32 *value)
{
	__le32 reply = 0;
	int ret;

	ret = qcom_scmi_read_param(C1DCVS_ALGO_STR, param, &reply, sizeof(reply));
	if (!ret)
		*value = le32_to_cpu(reply);
	return ret;
}

#define C1DCVS_ATTR_RO(_name, _param)					\
static ssize_t _name##_show(struct kobject *kobj,				\
			    struct kobj_attribute *attr, char *buf)		\
{									\
	u32 value;							\
	int ret = c1dcvs_read(_param, &value);				\
									\
	return ret ? ret : sysfs_emit(buf, "%u\n", value);		\
}									\
static struct kobj_attribute _name##_attr = __ATTR_RO(_name)

C1DCVS_ATTR_RO(enable_c1dcvs, PARAM_ENABLE_C1DCVS);
C1DCVS_ATTR_RO(enable_trace, PARAM_ENABLE_TRACE);
C1DCVS_ATTR_RO(hysteresis, PARAM_HYSTERESIS);
C1DCVS_ATTR_RO(c1dcvs_opt_mode, PARAM_C1DCVS_OPT_MODE);

static struct attribute *c1dcvs_attrs[] = {
	&enable_c1dcvs_attr.attr,
	&enable_trace_attr.attr,
	&hysteresis_attr.attr,
	&c1dcvs_opt_mode_attr.attr,
	NULL,
};

static const struct attribute_group c1dcvs_group = {
	.attrs = c1dcvs_attrs,
};

static void c1dcvs_remove_sysfs(void *data)
{
	struct kobject *kobj = data;

	sysfs_remove_group(kobj, &c1dcvs_group);
	kobject_put(kobj);
}

static int c1dcvs_probe(struct platform_device *pdev)
{
	struct device *cpu_root;
	struct kobject *kobj;
	u32 enabled;
	int ret;

	/* Confirm the vendor service is present, without writing defaults. */
	ret = c1dcvs_read(PARAM_ENABLE_C1DCVS, &enabled);
	if (ret)
		return dev_err_probe(&pdev->dev, ret,
				     "C1DCVS firmware query unavailable\n");

	cpu_root = bus_get_dev_root(&cpu_subsys);
	if (!cpu_root)
		return -ENODEV;
	kobj = kobject_create_and_add("c1dcvs", &cpu_root->kobj);
	put_device(cpu_root);
	if (!kobj)
		return -ENOMEM;

	ret = sysfs_create_group(kobj, &c1dcvs_group);
	if (ret) {
		kobject_put(kobj);
		return ret;
	}

	ret = devm_add_action_or_reset(&pdev->dev, c1dcvs_remove_sysfs, kobj);
	if (ret)
		return ret;

	dev_info(&pdev->dev, "C1DCVS read-only firmware settings available\n");
	return 0;
}

static const struct of_device_id c1dcvs_of_match[] = {
	{ .compatible = "qcom,c1dcvs-v2" },
	{}
};
MODULE_DEVICE_TABLE(of, c1dcvs_of_match);

static struct platform_driver c1dcvs_driver = {
	.probe = c1dcvs_probe,
	.driver = {
		.name = "c1dcvs-v2",
		.of_match_table = c1dcvs_of_match,
	},
};
module_platform_driver(c1dcvs_driver);

MODULE_DESCRIPTION("Qualcomm SCMI C1DCVS read-only settings (ACK bring-up)");
MODULE_LICENSE("GPL");
