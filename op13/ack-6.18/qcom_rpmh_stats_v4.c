// SPDX-License-Identifier: GPL-2.0-only
/*
 * Copyright (c) 2011-2021, The Linux Foundation. All rights reserved.
 * Copyright (c) 2022-2025, Qualcomm Innovation Center, Inc. All rights reserved.
 *
 * Read-only RPMh v4 SoC sleep counters, based on the pinned SM8750
 * LineageOS qcom_stats layout. This is not the vendor ioctl, vote,
 * DDR synchronization or island-statistics driver.
 */
#include <linux/build_bug.h>
#include <linux/debugfs.h>
#include <linux/device.h>
#include <linux/io.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/seq_file.h>
#include <linux/slab.h>
#include <linux/string.h>

#define RPMH_V4_RECORD_OFFSET	0x48
#define RPMH_V4_RECORDS		3

struct rpmh_v4_record {
	__le32 type;
	__le32 count;
	__le64 entered;
	__le64 exited;
	__le64 accumulated;
};

static_assert(sizeof(struct rpmh_v4_record) == 0x20);

struct rpmh_v4_data {
	void __iomem *base;
};

static int rpmh_v4_sleep_show(struct seq_file *s, void *unused)
{
	const struct rpmh_v4_data *data = s->private;
	struct rpmh_v4_record record, verify;
	void __iomem *reg;
	int i, retry;

	for (i = 0; i < RPMH_V4_RECORDS; i++) {
		reg = data->base + RPMH_V4_RECORD_OFFSET + i * sizeof(record);

		/* Firmware owns these counters; retry a changing snapshot. */
		for (retry = 0; retry < 5; retry++) {
			memcpy_fromio(&record, reg, sizeof(record));
			memcpy_fromio(&verify, reg, sizeof(verify));
			if (!memcmp(&record, &verify, sizeof(record)))
				break;
		}
		if (retry == 5)
			return -EAGAIN;

		/* Read raw firmware ticks, without synthesizing elapsed time. */
		seq_printf(s, "Record %d: type=%08x count=%u entered=%llu "
			   "exited=%llu accumulated=%llu\n",
			   i, le32_to_cpu(record.type), le32_to_cpu(record.count),
			   le64_to_cpu(record.entered), le64_to_cpu(record.exited),
			   le64_to_cpu(record.accumulated));
	}

	return 0;
}
DEFINE_SHOW_ATTRIBUTE(rpmh_v4_sleep);

static void rpmh_v4_remove_debugfs(void *data)
{
	debugfs_remove_recursive(data);
}

static int rpmh_v4_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct rpmh_v4_data *data;
	struct resource *res;
	struct dentry *root, *file;
	int ret;

	res = platform_get_resource(pdev, IORESOURCE_MEM, 0);
	if (!res || resource_size(res) < RPMH_V4_RECORD_OFFSET +
					RPMH_V4_RECORDS * sizeof(struct rpmh_v4_record))
		return dev_err_probe(dev, -EINVAL, "short RPMh statistics window\n");

	data = devm_kzalloc(dev, sizeof(*data), GFP_KERNEL);
	if (!data)
		return -ENOMEM;

	data->base = devm_ioremap_resource(dev, res);
	if (IS_ERR(data->base))
		return PTR_ERR(data->base);

	root = debugfs_create_dir("qcom_rpmh_stats_v4", NULL);
	if (IS_ERR(root))
		return PTR_ERR(root);
	if (!root)
		return -ENOMEM;

	ret = devm_add_action_or_reset(dev, rpmh_v4_remove_debugfs, root);
	if (ret)
		return ret;

	file = debugfs_create_file("soc_sleep_stats", 0400, root, data,
				   &rpmh_v4_sleep_fops);
	if (IS_ERR(file))
		return PTR_ERR(file);
	if (!file)
		return -ENOMEM;

	return 0;
}

static const struct of_device_id rpmh_v4_table[] = {
	{ .compatible = "qcom,rpmh-stats-v4" },
	{ }
};
MODULE_DEVICE_TABLE(of, rpmh_v4_table);

static struct platform_driver rpmh_v4_driver = {
	.probe = rpmh_v4_probe,
	.driver = {
		.name = "qcom_rpmh_stats_v4",
		.of_match_table = rpmh_v4_table,
	},
};
module_platform_driver(rpmh_v4_driver);

MODULE_DESCRIPTION("Qualcomm RPMh v4 read-only SoC sleep statistics");
MODULE_LICENSE("GPL");
