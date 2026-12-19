// SPDX-License-Identifier: GPL-2.0-only
/*
 * Copyright (c) 2014-2022,2024 Qualcomm Innovation Center, Inc. All rights reserved.
 *
 * SM8750 SMP2P sleep-state client based on the pinned LineageOS source.
 */
#include <linux/bits.h>
#include <linux/device.h>
#include <linux/interrupt.h>
#include <linux/limits.h>
#include <linux/module.h>
#include <linux/notifier.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/pm_wakeup.h>
#include <linux/slab.h>
#include <linux/soc/qcom/smem_state.h>
#include <linux/suspend.h>

/*
 * The Sun downstream binding selects the sleepstate entry with phandle
 * argument 0; the actual protocol's AP-awake flag is bit 12 of that
 * entry. Do not treat unrelated phandle arguments as this protocol.
 */
#define AP_AWAKE_BIT	BIT(12)
#define WAKE_EVENT_MS	200

struct smp2p_sleepstate {
	struct device *dev;
	struct qcom_smem_state *state;
	struct wakeup_source *wake;
	struct notifier_block pm;
};

static int sleepstate_notify(struct notifier_block *nb, unsigned long event,
			     void *unused)
{
	struct smp2p_sleepstate *data =
		container_of(nb, struct smp2p_sleepstate, pm);
	u32 value;
	int ret;

	switch (event) {
	case PM_SUSPEND_PREPARE:
		value = 0;
		break;
	case PM_POST_SUSPEND:
		value = AP_AWAKE_BIT;
		break;
	default:
		return NOTIFY_DONE;
	}

	ret = qcom_smem_state_update_bits(data->state, AP_AWAKE_BIT, value);
	if (ret)
		dev_warn_ratelimited(data->dev, "sleep-state notification failed: %d\n", ret);

	return NOTIFY_DONE;
}

static irqreturn_t sleepstate_irq(int irq, void *context)
{
	struct smp2p_sleepstate *data = context;

	__pm_wakeup_event(data->wake, WAKE_EVENT_MS);
	return IRQ_HANDLED;
}

static void sleepstate_unregister_wake(void *context)
{
	wakeup_source_unregister(context);
}

static void sleepstate_unregister_pm(void *context)
{
	struct smp2p_sleepstate *data = context;

	unregister_pm_notifier(&data->pm);
}

static int smp2p_sleepstate_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct smp2p_sleepstate *data;
	unsigned int bit;
	int irq, ret;

	data = devm_kzalloc(dev, sizeof(*data), GFP_KERNEL);
	if (!data)
		return -ENOMEM;
	data->dev = dev;

	/* Native provider manages the state reference for the client. */
	data->state = devm_qcom_smem_state_get(dev, NULL, &bit);
	if (IS_ERR(data->state))
		return dev_err_probe(dev, PTR_ERR(data->state), "sleepstate provider unavailable\n");
	if (bit != 0)
		return dev_err_probe(dev, -EINVAL, "unsupported sleepstate binding argument\n");

	irq = platform_get_irq_byname(pdev, "smp2p-sleepstate-in");
	if (irq < 0)
		return irq;

	data->wake = wakeup_source_register(dev, "smp2p-sleepstate");
	if (!data->wake)
		return -ENOMEM;
	ret = devm_add_action_or_reset(dev, sleepstate_unregister_wake, data->wake);
	if (ret)
		return ret;

	/* Devres releases the IRQ before the wakeup source it references. */
	ret = devm_request_threaded_irq(dev, irq, NULL, sleepstate_irq,
				       IRQF_ONESHOT | IRQF_TRIGGER_RISING |
				       IRQF_TRIGGER_FALLING | IRQF_NO_SUSPEND,
				       "smp2p_sleepstate", data);
	if (ret)
		return dev_err_probe(dev, ret, "sleepstate IRQ unavailable\n");

	data->pm.notifier_call = sleepstate_notify;
	data->pm.priority = INT_MAX;
	ret = register_pm_notifier(&data->pm);
	if (ret)
		return ret;
	ret = devm_add_action_or_reset(dev, sleepstate_unregister_pm, data);
	if (ret)
		return ret;

	/* Keep the original AP-awake notification; do not modify other bits. */
	ret = qcom_smem_state_update_bits(data->state, AP_AWAKE_BIT, AP_AWAKE_BIT);
	if (ret)
		return dev_err_probe(dev, ret, "initial sleepstate notification failed\n");

	return 0;
}

static const struct of_device_id smp2p_sleepstate_of_match[] = {
	{ .compatible = "qcom,smp2p-sleepstate" },
	{ }
};
MODULE_DEVICE_TABLE(of, smp2p_sleepstate_of_match);

static struct platform_driver smp2p_sleepstate_driver = {
	.probe = smp2p_sleepstate_probe,
	.driver = {
		.name = "smp2p_sleepstate",
		.of_match_table = smp2p_sleepstate_of_match,
	},
};
module_platform_driver(smp2p_sleepstate_driver);

MODULE_DESCRIPTION("Qualcomm SM8750 SMP2P AP sleep-state notifier");
MODULE_LICENSE("GPL");
