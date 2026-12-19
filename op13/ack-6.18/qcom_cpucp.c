// SPDX-License-Identifier: GPL-2.0-only
/*
 * Copyright (c) 2020-2021, The Linux Foundation. All rights reserved.
 * Copyright (c) 2022-2025 Qualcomm Innovation Center, Inc. All rights reserved.
 *
 * CPUCP v2 AP mailbox for OnePlus 13. Register layout and doorbell
 * semantics from OnePlusOSS SM8850 drivers/soc/qcom/qcom_cpucp.c
 * at fc30e54174d254ff7f33622a9278e4435f6718d2 (the Sun reference
 * used by palazik/op13_kernel_6.18). Use the standard mailbox core
 * on ACK 6.18. Do not bind the shared PDP mailbox instances.
 */

#include <linux/bitops.h>
#include <linux/err.h>
#include <linux/kernel.h>
#include <linux/limits.h>
#include <linux/spinlock.h>
#include <linux/interrupt.h>
#include <linux/io.h>
#include <linux/mailbox_controller.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/slab.h>

#define CPUCP_NCHANS		8
#define CPUCP_RX_CMD(n)		(0x100 + (n) * 8)
#define CPUCP_TX_CMD(n)		(0x104 + (n) * 8)
#define CPUCP_RX_MAP		0x4000
#define CPUCP_RX_STATUS		0x4400
#define CPUCP_RX_CLEAR		0x4800
#define CPUCP_RX_ENABLE		0x4c00
#define CPUCP_CHANNEL_MASK	GENMASK_ULL(CPUCP_NCHANS - 1, 0)

struct dodge_cpucp {
	struct mbox_controller mbox;
	struct mbox_chan chans[CPUCP_NCHANS];
	void __iomem *rx;
	void __iomem *tx;
	spinlock_t enable_lock;
};

static struct dodge_cpucp *to_cpucp(struct mbox_chan *chan)
{
	return container_of(chan->mbox, struct dodge_cpucp, mbox);
}

static unsigned int cpucp_chan_id(struct mbox_chan *chan)
{
	return chan - chan->mbox->chans;
}

static irqreturn_t dodge_cpucp_irq(int irq, void *data)
{
	struct dodge_cpucp *cpucp = data;
	u64 status;
	unsigned int i;

	status = readq(cpucp->rx + CPUCP_RX_STATUS);
	status &= readq(cpucp->rx + CPUCP_RX_ENABLE) & CPUCP_CHANNEL_MASK;
	if (!status)
		return IRQ_NONE;

	for (i = 0; i < CPUCP_NCHANS; i++) {
		struct mbox_chan *chan = &cpucp->chans[i];
		unsigned long flags;
		u64 payload;

		if (!(status & BIT_ULL(i)))
			continue;
		payload = readq(cpucp->rx + CPUCP_RX_CMD(i));
		/* Acknowledge only the channel just read. */
		writeq(BIT_ULL(i), cpucp->rx + CPUCP_RX_CLEAR);
		mb();
		spin_lock_irqsave(&chan->lock, flags);
		if (chan->cl)
			mbox_chan_received_data(chan, &payload);
		spin_unlock_irqrestore(&chan->lock, flags);
	}

	return IRQ_HANDLED;
}

static void dodge_cpucp_set_enable(struct mbox_chan *chan, bool enable)
{
	struct dodge_cpucp *cpucp = to_cpucp(chan);
	unsigned long flags;
	u64 value, mask = BIT_ULL(cpucp_chan_id(chan));

	spin_lock_irqsave(&cpucp->enable_lock, flags);
	value = readq(cpucp->rx + CPUCP_RX_ENABLE);
	if (enable)
		value |= mask;
	else
		value &= ~mask;
	writeq(value, cpucp->rx + CPUCP_RX_ENABLE);
	spin_unlock_irqrestore(&cpucp->enable_lock, flags);
}

static int dodge_cpucp_startup(struct mbox_chan *chan)
{
	dodge_cpucp_set_enable(chan, true);
	return 0;
}

static void dodge_cpucp_shutdown(struct mbox_chan *chan)
{
	dodge_cpucp_set_enable(chan, false);
}

static int dodge_cpucp_send(struct mbox_chan *chan, void *data)
{
	struct dodge_cpucp *cpucp = to_cpucp(chan);

	/* The Sun v2 provider uses the first u32 of the mailbox message. */
	if (data)
		writel(*(u32 *)data, cpucp->tx + CPUCP_TX_CMD(cpucp_chan_id(chan)));
	return 0;
}

static const struct mbox_chan_ops dodge_cpucp_ops = {
	.startup = dodge_cpucp_startup,
	.shutdown = dodge_cpucp_shutdown,
	.send_data = dodge_cpucp_send,
};

static int dodge_cpucp_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct resource *rx, *tx;
	struct dodge_cpucp *cpucp;
	int irq, ret;

	/* The two PDP instances share an RX bank; do not use this AP-only driver. */
	if (of_property_present(dev->of_node, "qcom,rx-chans"))
		return dev_err_probe(dev, -EINVAL, "shared CPUCP RX bank unsupported\n");

	rx = platform_get_resource_byname(pdev, IORESOURCE_MEM, "rx");
	tx = platform_get_resource_byname(pdev, IORESOURCE_MEM, "tx");
	if (!rx || !tx || resource_size(rx) < CPUCP_RX_ENABLE + sizeof(u64) ||
	    resource_size(tx) < CPUCP_TX_CMD(CPUCP_NCHANS - 1) + sizeof(u32))
		return dev_err_probe(dev, -EINVAL, "invalid CPUCP register windows\n");

	cpucp = devm_kzalloc(dev, sizeof(*cpucp), GFP_KERNEL);
	if (!cpucp)
		return -ENOMEM;
	cpucp->rx = devm_ioremap_resource(dev, rx);
	if (IS_ERR(cpucp->rx))
		return PTR_ERR(cpucp->rx);
	cpucp->tx = devm_ioremap_resource(dev, tx);
	if (IS_ERR(cpucp->tx))
		return PTR_ERR(cpucp->tx);

	irq = platform_get_irq(pdev, 0);
	if (irq < 0)
		return irq;

	spin_lock_init(&cpucp->enable_lock);
	writeq(0, cpucp->rx + CPUCP_RX_ENABLE);
	writeq(0, cpucp->rx + CPUCP_RX_CLEAR);
	writeq(0, cpucp->rx + CPUCP_RX_MAP);

	cpucp->mbox.dev = dev;
	cpucp->mbox.chans = cpucp->chans;
	cpucp->mbox.num_chans = ARRAY_SIZE(cpucp->chans);
	cpucp->mbox.ops = &dodge_cpucp_ops;
	ret = devm_mbox_controller_register(dev, &cpucp->mbox);
	if (ret)
		return dev_err_probe(dev, ret, "cannot register CPUCP mailbox\n");

	/* The mailbox core has now initialized each channel lock. */
	ret = devm_request_irq(dev, irq, dodge_cpucp_irq, IRQF_NO_SUSPEND,
			       "dodge_cpucp", cpucp);
	if (ret)
		return dev_err_probe(dev, ret, "cannot register CPUCP IRQ\n");

	/* Match the downstream AP routing mask. */
	writeq(U64_MAX, cpucp->rx + CPUCP_RX_MAP);
	return 0;
}

static const struct of_device_id dodge_cpucp_match[] = {
	{ .compatible = "oneplus,dodge-cpucp-v2" },
	{ }
};
MODULE_DEVICE_TABLE(of, dodge_cpucp_match);

static struct platform_driver dodge_cpucp_driver = {
	.probe = dodge_cpucp_probe,
	.driver = {
		.name = "qcom_cpucp",
		.of_match_table = dodge_cpucp_match,
		.suppress_bind_attrs = true,
	},
};
module_platform_driver(dodge_cpucp_driver);

MODULE_DESCRIPTION("OnePlus 13 CPUCP v2 AP mailbox");
MODULE_LICENSE("GPL");
