// SPDX-License-Identifier: GPL-2.0-only
/*
 * Copyright (c) 2013-2019, 2021 The Linux Foundation. All rights reserved.
 * Copyright (c) 2022-2023 Qualcomm Innovation Center, Inc. All rights reserved.
 *
 * Based on the pinned LineageOS SM8750 boot_stats driver. This is a
 * read-only, one-shot diagnostic for the two original DT bindings.
 */
#include <linux/err.h>
#include <linux/errno.h>
#include <linux/init.h>
#include <linux/io.h>
#include <linux/ioport.h>
#include <linux/math64.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/of_address.h>

struct dodge_boot_stats {
	u32 bootloader_start;
	u32 bootloader_end;
	u32 bootloader_load_boot_start;
	u32 bootloader_load_boot_end;
	u32 bootloader_load_vendor_boot_start;
	u32 bootloader_load_vendor_boot_end;
	u32 bootloader_load_init_boot_start;
	u32 bootloader_load_init_boot_end;
};

static void __iomem *boot_stats_map(const char *compatible, size_t need,
				    u32 *frequency)
{
	struct device_node *node;
	struct resource res;
	void __iomem *base;
	int ret;

	node = of_find_compatible_node(NULL, NULL, compatible);
	if (!node)
		return ERR_PTR(-ENODEV);

	if (!of_device_is_available(node)) {
		ret = -ENODEV;
		goto out;
	}
	ret = of_address_to_resource(node, 0, &res);
	if (ret)
		goto out;
	if (resource_type(&res) != IORESOURCE_MEM || resource_size(&res) < need) {
		ret = -EINVAL;
		goto out;
	}

	if (frequency) {
		ret = of_property_read_u32(node, "clock-frequency", frequency);
		if (ret)
			goto out;
		if (!*frequency) {
			ret = -EINVAL;
			goto out;
		}
	}

	/* Map only the declared diagnostic fields, not adjacent IMEM data. */
	base = ioremap(res.start, need);
	of_node_put(node);
	return base ? base : ERR_PTR(-ENOMEM);

out:
	of_node_put(node);
	return ERR_PTR(ret);
}

static void boot_stats_duration(const char *name, u32 start, u32 end, u32 freq)
{
	/* MPM is a wrapping 32-bit counter; skip unavailable zero pairs. */
	if (!start && !end)
		return;
	pr_info("boot_stats: %s elapsed=%llu ms (firmware counters)\n",
		name, div_u64((u64)(u32)(end - start) * 1000, freq));
}

static int __init dodge_boot_stats_init(void)
{
	struct dodge_boot_stats __iomem *stats;
	void __iomem *counter;
	u32 freq;
	int ret;

	stats = boot_stats_map("qcom,msm-imem-boot_stats", sizeof(*stats), NULL);
	if (IS_ERR(stats))
		return PTR_ERR(stats);

	counter = boot_stats_map("qcom,mpm2-sleep-counter", sizeof(u32), &freq);
	if (IS_ERR(counter)) {
		ret = PTR_ERR(counter);
		goto unmap_stats;
	}

	boot_stats_duration("bootloader", readl(&stats->bootloader_start),
			    readl(&stats->bootloader_end), freq);
	boot_stats_duration("boot image", readl(&stats->bootloader_load_boot_start),
			    readl(&stats->bootloader_load_boot_end), freq);
	boot_stats_duration("vendor_boot image",
			    readl(&stats->bootloader_load_vendor_boot_start),
			    readl(&stats->bootloader_load_vendor_boot_end), freq);
	boot_stats_duration("init_boot image",
			    readl(&stats->bootloader_load_init_boot_start),
			    readl(&stats->bootloader_load_init_boot_end), freq);
	pr_info("boot_stats: MPM counter=%u Hz=%u\n", readl(counter), freq);

	iounmap(counter);
	ret = 0;
unmap_stats:
	iounmap(stats);
	return ret;
}
module_init(dodge_boot_stats_init);

static void __exit dodge_boot_stats_exit(void)
{
}
module_exit(dodge_boot_stats_exit);

MODULE_DESCRIPTION("OnePlus 13 read-only firmware boot statistics");
MODULE_LICENSE("GPL");
