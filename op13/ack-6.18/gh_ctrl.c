// SPDX-License-Identifier: GPL-2.0-only
/*
 * Copyright (c) 2020-2021, The Linux Foundation. All rights reserved.
 * Copyright (c) 2023 Qualcomm Innovation Center, Inc. All rights reserved.
 *
 * Read-only identity subset of the downstream Gunyah control driver.
 * The native Gunyah API performs the existing guest/identity query.
 * No vendor SMC, trace, UART, memory or VM control is implemented.
 */
#include <linux/bitfield.h>
#include <linux/gunyah.h>
#include <linux/kobject.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/sysfs.h>

static struct gunyah_hypercall_hyp_identify_resp identity;

static ssize_t type_show(struct kobject *kobj, struct kobj_attribute *attr, char *buf)
{
	return sysfs_emit(buf, "gunyah\n");
}

static ssize_t api_show(struct kobject *kobj, struct kobj_attribute *attr, char *buf)
{
	return sysfs_emit(buf, "%u\n", (unsigned int)gunyah_api_version(&identity));
}

static ssize_t variant_show(struct kobject *kobj, struct kobj_attribute *attr, char *buf)
{
	return sysfs_emit(buf, "%u\n",
			  (unsigned int)FIELD_GET(GUNYAH_API_INFO_VARIANT_MASK,
						  identity.api_info));
}

static struct kobj_attribute type_attr = __ATTR_RO(type);
static struct kobj_attribute api_attr = __ATTR_RO(api);
static struct kobj_attribute variant_attr = __ATTR_RO(variant);

static struct attribute *version_attrs[] = {
	&api_attr.attr,
	&variant_attr.attr,
	NULL
};

static const struct attribute_group version_group = {
	.name = "version",
	.attrs = version_attrs,
};

static int __init gh_ctrl_init(void)
{
	struct device_node *node;
	bool supported;
	int ret;

	/*
	 * DT alone is not evidence that the hypervisor is running.
	 * Match the original binding and verify native guest detection.
	 */
	node = of_find_node_by_path("/hypervisor");
	if (!node)
		return -ENODEV;
	supported = of_device_is_available(node) &&
		    (of_device_is_compatible(node, "gunyah-hypervisor") ||
		     of_device_is_compatible(node, "qcom,gunyah-hypervisor") ||
		     of_device_is_compatible(node, "qcom,haven-hypervisor"));
	of_node_put(node);

	if (!supported || !hypervisor_kobj || !arch_is_gunyah_guest())
		return -ENODEV;

	gunyah_hypercall_hyp_identify(&identity);
	if (gunyah_api_version(&identity) != GUNYAH_API_V1)
		return -EPROTONOSUPPORT;

	/* Never replace sysfs entries that are already owned by ACK. */
	ret = sysfs_create_file(hypervisor_kobj, &type_attr.attr);
	if (ret)
		return ret;
	ret = sysfs_create_group(hypervisor_kobj, &version_group);
	if (ret)
		sysfs_remove_file(hypervisor_kobj, &type_attr.attr);
	return ret;
}

static void __exit gh_ctrl_exit(void)
{
	sysfs_remove_group(hypervisor_kobj, &version_group);
	sysfs_remove_file(hypervisor_kobj, &type_attr.attr);
}

module_init(gh_ctrl_init);
module_exit(gh_ctrl_exit);
MODULE_DESCRIPTION("Qualcomm Gunyah read-only hypervisor identity");
MODULE_LICENSE("GPL");
