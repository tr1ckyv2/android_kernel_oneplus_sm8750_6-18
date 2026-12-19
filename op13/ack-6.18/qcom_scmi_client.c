// SPDX-License-Identifier: GPL-2.0-only
/*
 * Copyright (c) 2022-2023 Qualcomm Innovation Center, Inc. All rights reserved.
 */

#include <linux/scmi_protocol.h>
#include <linux/qcom_scmi_vendor.h>
#include <linux/kernel.h>
#include <linux/module.h>
#include <linux/init.h>
#include <linux/err.h>
#include <linux/errno.h>
#include <linux/mutex.h>
#include <linux/platform_device.h>

static DEFINE_MUTEX(scmi_client_lock);
static struct scmi_device *scmi_dev;
static const struct qcom_scmi_vendor_ops *scmi_ops;
static struct scmi_protocol_handle *scmi_ph;

/* Existing downstream lookup ABI. New clients must not retain this pointer. */
struct scmi_device *get_qcom_scmi_device(void)
{
	struct scmi_device *sdev;

	mutex_lock(&scmi_client_lock);
	sdev = scmi_dev ? scmi_dev : ERR_PTR(-EPROBE_DEFER);
	mutex_unlock(&scmi_client_lock);
	return sdev;
}
EXPORT_SYMBOL_GPL(get_qcom_scmi_device);

/* The supplier stays bound throughout the synchronous firmware query. */
int qcom_scmi_read_param(u64 algo_str, u32 param_id, void *buf, size_t size)
{
	int ret;

	if (!buf || !size)
		return -EINVAL;

	mutex_lock(&scmi_client_lock);
	if (!scmi_dev)
		ret = -EPROBE_DEFER;
	else if (!scmi_ops || !scmi_ops->get_param_exact)
		ret = -EOPNOTSUPP;
	else
		ret = scmi_ops->get_param_exact(scmi_ph, buf, algo_str,
						param_id, size);
	mutex_unlock(&scmi_client_lock);
	return ret;
}
EXPORT_SYMBOL_GPL(qcom_scmi_read_param);

static int scmi_client_probe(struct scmi_device *sdev)
{
	const struct qcom_scmi_vendor_ops *ops;
	struct scmi_protocol_handle *ph;
	int ret = 0;

	if (!sdev || !sdev->handle)
		return -ENODEV;
	ops = sdev->handle->devm_protocol_get(sdev, QCOM_SCMI_VENDOR_PROTOCOL,
					     &ph);
	if (IS_ERR(ops))
		return PTR_ERR(ops);

	mutex_lock(&scmi_client_lock);
	if (scmi_dev) {
		ret = -EBUSY;
	} else {
		scmi_ph = ph;
		scmi_ops = ops;
		scmi_dev = sdev;
	}
	mutex_unlock(&scmi_client_lock);
	return ret;
}

static void scmi_client_remove(struct scmi_device *sdev)
{
	mutex_lock(&scmi_client_lock);
	if (scmi_dev == sdev) {
		scmi_dev = NULL;
		scmi_ops = NULL;
		scmi_ph = NULL;
	}
	mutex_unlock(&scmi_client_lock);
}

static const struct scmi_device_id scmi_id_table[] = {
	{ .protocol_id = QCOM_SCMI_VENDOR_PROTOCOL,
	  .name = "qcom_scmi_vendor_protocol" },
	{ }
};
MODULE_DEVICE_TABLE(scmi, scmi_id_table);

static struct scmi_driver qcom_scmi_client_drv = {
	.name		= "qcom-scmi-driver",
	.probe		= scmi_client_probe,
	.remove		= scmi_client_remove,
	.id_table	= scmi_id_table,
};
module_scmi_driver(qcom_scmi_client_drv);

MODULE_SOFTDEP("pre: qcom_scmi_vendor");
MODULE_DESCRIPTION("QCOM SCMI client driver");
MODULE_LICENSE("GPL");
