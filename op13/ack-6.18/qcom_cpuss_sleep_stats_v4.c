// SPDX-License-Identifier: GPL-2.0-only
/*
 * Copyright (c) 2024 Qualcomm Innovation Center, Inc. All rights reserved.
 *
 * CPUSS sleep statistics v4 register descriptions from the pinned
 * LineageOS SM8750 driver. Keep the original read-only debugfs interface.
 */
#include <linux/debugfs.h>
#include <linux/device.h>
#include <linux/io.h>
#include <linux/minmax.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/seq_file.h>
#include <linux/slab.h>

struct cpuss_counter_desc {
	const char *name;
	u32 low;
	u32 high;
};

static const struct cpuss_counter_desc cpuss_counters[] = {
	{ "CL0_CL5_Count", 0x1220 },
	{ "CL1_CL5_Count", 0x1224 },
	{ "SS3_Count", 0x1018 },
	{ "CL0_CL5_Residency", 0x1320, 0x1330 },
	{ "CL1_CL5_Residency", 0x1324, 0x1334 },
	{ "SS3_Residency", 0x1118, 0x111c },
};

struct cpuss_counter {
	void __iomem *base;
	const struct cpuss_counter_desc *desc;
};

static int cpuss_counter_show(struct seq_file *s, void *unused)
{
	const struct cpuss_counter *counter = s->private;
	const struct cpuss_counter_desc *desc = counter->desc;
	u32 high, low;
	int retry;

	if (!desc->high) {
		seq_printf(s, "%u\n", readl_relaxed(counter->base + desc->low));
		return 0;
	}

	/* Avoid a torn 64-bit count if the low register rolls over. */
	for (retry = 0; retry < 5; retry++) {
		high = readl_relaxed(counter->base + desc->high);
		low = readl_relaxed(counter->base + desc->low);
		if (high == readl_relaxed(counter->base + desc->high)) {
			seq_printf(s, "%llu\n", ((u64)high << 32) | low);
			return 0;
		}
	}

	return -EAGAIN;
}
DEFINE_SHOW_ATTRIBUTE(cpuss_counter);

static void cpuss_remove_debugfs(void *data)
{
	debugfs_remove_recursive(data);
}

static int qcom_cpuss_sleep_stats_v4_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct cpuss_counter *counters;
	struct resource *res;
	struct dentry *root, *file;
	void __iomem *base;
	int i, ret;

	res = platform_get_resource(pdev, IORESOURCE_MEM, 0);
	if (!res)
		return -EINVAL;

	for (i = 0; i < ARRAY_SIZE(cpuss_counters); i++) {
		const struct cpuss_counter_desc *desc = &cpuss_counters[i];

		if (resource_size(res) < max(desc->low, desc->high) + sizeof(u32))
			return dev_err_probe(dev, -EINVAL, "short CPUSS register window\n");
	}

	base = devm_ioremap_resource(dev, res);
	if (IS_ERR(base))
		return PTR_ERR(base);

	counters = devm_kcalloc(dev, ARRAY_SIZE(cpuss_counters),
				sizeof(*counters), GFP_KERNEL);
	if (!counters)
		return -ENOMEM;

	root = debugfs_create_dir("qcom_cpuss_sleep_stats", NULL);
	if (IS_ERR(root))
		return PTR_ERR(root);
	if (!root)
		return -ENOMEM;

	/* Remove protected debugfs files before releasing counters or MMIO. */
	ret = devm_add_action_or_reset(dev, cpuss_remove_debugfs, root);
	if (ret)
		return ret;

	for (i = 0; i < ARRAY_SIZE(cpuss_counters); i++) {
		counters[i].base = base;
		counters[i].desc = &cpuss_counters[i];
		file = debugfs_create_file(cpuss_counters[i].name, 0400, root,
					   &counters[i], &cpuss_counter_fops);
		if (IS_ERR(file))
			return PTR_ERR(file);
		if (!file)
			return -ENOMEM;
	}

	return 0;
}

static const struct of_device_id qcom_cpuss_stats_v4_table[] = {
	{ .compatible = "qcom,cpuss-sleep-stats-v4" },
	{ }
};
MODULE_DEVICE_TABLE(of, qcom_cpuss_stats_v4_table);

static struct platform_driver qcom_cpuss_sleep_stats_v4 = {
	.probe = qcom_cpuss_sleep_stats_v4_probe,
	.driver = {
		.name = "qcom_cpuss_sleep_stats_v4",
		.of_match_table = qcom_cpuss_stats_v4_table,
	},
};
module_platform_driver(qcom_cpuss_sleep_stats_v4);

MODULE_DESCRIPTION("Qualcomm CPUSS sleep statistics v4");
MODULE_LICENSE("GPL");
