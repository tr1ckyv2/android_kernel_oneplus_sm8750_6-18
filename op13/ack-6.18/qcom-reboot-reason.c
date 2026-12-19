// SPDX-License-Identifier: GPL-2.0-only
/*
 * Copyright (c) 2019, 2021 The Linux Foundation. All rights reserved.
 * Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
 */

#include <linux/err.h>
#include <linux/init.h>
#include <linux/kernel.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/module.h>
#include <linux/reboot.h>
#include <linux/nvmem-consumer.h>

struct qcom_reboot_reason {
	struct device *dev;
	struct notifier_block reboot_nb;
	struct nvmem_cell *nvmem_cell;
};

struct poweroff_reason {
	const char *cmd;
	unsigned char pon_reason;
};

static const struct poweroff_reason reasons[] = {
	{ "recovery",			0x01 },
	{ "bootloader",			0x02 },
	{ "rtc",			0x03 },
	{ "dm-verity device corrupted",	0x04 },
	{ "dm-verity enforcing",	0x05 },
	{ "keys clear",			0x06 },
	/* OnePlus OEM boot mode restart reasons. */
	{ "silence",			0x21 },
	{ "sau",			0x22 },
	{ "rf",				0x23 },
	{ "wlan",			0x24 },
	{ "mos",			0x25 },
	{ "ftm",			0x26 },
	{ "kernel",			0x27 },
	{ "modem",			0x28 },
	{ "android",			0x29 },
	{ "safe",			0x2a },
	{ "sbllowmemtest",		0x2b },
	{ "sblmemtest",			0x2c },
	{ "usermemaging",		0x2d },
	/* 0x2e is SBL test failure and is written by XBL. */
	{ "other",			0x3e },
	{}
};

static int qcom_reboot_reason_reboot(struct notifier_block *this,
				     unsigned long event, void *ptr)
{
	char *cmd = ptr;
	struct qcom_reboot_reason *reboot = container_of(this,
		struct qcom_reboot_reason, reboot_nb);
	const struct poweroff_reason *reason;
	int ret;

	if (!cmd)
		return NOTIFY_OK;

	for (reason = reasons; reason->cmd; reason++) {
		if (!strcmp(cmd, reason->cmd) ||
		    !strcmp("other", reason->cmd)) {
			unsigned char value = reason->pon_reason;

			ret = nvmem_cell_write(reboot->nvmem_cell, &value,
					       sizeof(value));
			if (ret < 0)
				dev_warn(reboot->dev,
					 "failed to store restart reason %s: %d\n",
					 reason->cmd, ret);
			break;
		}
	}

	return NOTIFY_OK;
}

static int qcom_reboot_reason_probe(struct platform_device *pdev)
{
	struct qcom_reboot_reason *reboot;
	int ret;

	reboot = devm_kzalloc(&pdev->dev, sizeof(*reboot), GFP_KERNEL);
	if (!reboot)
		return -ENOMEM;

	reboot->dev = &pdev->dev;

	reboot->nvmem_cell = nvmem_cell_get(reboot->dev, "restart_reason");
	if (IS_ERR(reboot->nvmem_cell))
		return dev_err_probe(reboot->dev, PTR_ERR(reboot->nvmem_cell),
				     "failed to get restart_reason nvmem cell\n");

	reboot->reboot_nb.notifier_call = qcom_reboot_reason_reboot;
	reboot->reboot_nb.priority = 255;
	ret = register_reboot_notifier(&reboot->reboot_nb);
	if (ret)
		goto err_cell;

	platform_set_drvdata(pdev, reboot);

	return 0;

err_cell:
	nvmem_cell_put(reboot->nvmem_cell);
	return ret;
}

static void qcom_reboot_reason_remove(struct platform_device *pdev)
{
	struct qcom_reboot_reason *reboot = platform_get_drvdata(pdev);

	unregister_reboot_notifier(&reboot->reboot_nb);
	nvmem_cell_put(reboot->nvmem_cell);
}

static const struct of_device_id of_qcom_reboot_reason_match[] = {
	{ .compatible = "qcom,reboot-reason", },
	{},
};
MODULE_DEVICE_TABLE(of, of_qcom_reboot_reason_match);

static struct platform_driver qcom_reboot_reason_driver = {
	.probe = qcom_reboot_reason_probe,
	.remove = qcom_reboot_reason_remove,
	.driver = {
		.name = "qcom-reboot-reason",
		.of_match_table = of_match_ptr(of_qcom_reboot_reason_match),
	},
};

module_platform_driver(qcom_reboot_reason_driver);

MODULE_DESCRIPTION("MSM Reboot Reason Driver");
MODULE_LICENSE("GPL");
