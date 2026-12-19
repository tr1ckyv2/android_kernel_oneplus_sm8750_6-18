// SPDX-License-Identifier: GPL-2.0-only
/*
 * Copyright (c) 2022-2024 Qualcomm Innovation Center, Inc. All rights reserved.
 */

#include "common.h"
#include <linux/string.h>
#include <linux/qcom_scmi_vendor.h>

#define EXTENDED_MSG_ID			0
#define SCMI_MAX_TX_RX_SIZE		128
#define PROTOCOL_PAYLOAD_SIZE		16
#define SET_PARAM			0x10
#define GET_PARAM			0x11
#define START_ACTIVITY			0x12
#define STOP_ACTIVITY			0x13

/* Qualcomm firmware reports this vendor string in the SCMI base protocol. */
#define QCOM_SCMI_VENDOR_ID		"Qualcomm"
#define QCOM_SCMI_SUPPORTED_VERSION	0x10000

static int qcom_scmi_send_cmd(const struct scmi_protocol_handle *ph,
			      u8 msg_id, void *buf, size_t tx_size,
			      u64 algo_str, u32 param_id, size_t rx_size,
			      bool exact_rx)
{
	struct scmi_xfer *t;
	u32 *msg;
	int ret;

	if (!ph || !ph->xops)
		return -EINVAL;
	if (tx_size > SCMI_MAX_TX_RX_SIZE - PROTOCOL_PAYLOAD_SIZE)
		return -EINVAL;
	if (rx_size > SCMI_MAX_TX_RX_SIZE)
		return -EINVAL;

	ret = ph->xops->xfer_get_init(ph, msg_id,
				      tx_size + PROTOCOL_PAYLOAD_SIZE,
				      rx_size ? rx_size : SCMI_MAX_TX_RX_SIZE, &t);
	if (ret)
		return ret;

	msg = t->tx.buf;
	*msg++ = cpu_to_le32(EXTENDED_MSG_ID);
	*msg++ = cpu_to_le32(lower_32_bits(algo_str));
	*msg++ = cpu_to_le32(upper_32_bits(algo_str));
	*msg++ = cpu_to_le32(param_id);
	if (tx_size)
		memcpy(msg, buf, tx_size);

	ret = ph->xops->do_xfer(ph, t);
	if (!ret && rx_size) {
		if (t->rx.len > rx_size || (exact_rx && t->rx.len != rx_size)) {
			pr_err_ratelimited("SCMI response size %zu does not match expected size %zu\n",
					   t->rx.len, rx_size);
			ret = -EMSGSIZE;
		} else {
			memcpy(buf, t->rx.buf, t->rx.len);
		}
	}
	ph->xops->xfer_put(ph, t);

	return ret;
}

static int qcom_scmi_set_param(const struct scmi_protocol_handle *ph,
			       void *buf, u64 algo_str, u32 param_id,
			       size_t size)
{
	if (!buf && size)
		return -EINVAL;

	return qcom_scmi_send_cmd(ph, SET_PARAM, buf, size, algo_str,
				  param_id, 0, false);
}

static int qcom_scmi_get_param(const struct scmi_protocol_handle *ph,
			       void *buf, u64 algo_str, u32 param_id,
			       size_t tx_size, size_t rx_size)
{
	if (!buf)
		return -EINVAL;

	return qcom_scmi_send_cmd(ph, GET_PARAM, buf, tx_size, algo_str,
				  param_id, rx_size, false);
}

static int qcom_scmi_get_param_exact(const struct scmi_protocol_handle *ph,
				     void *buf, u64 algo_str, u32 param_id,
				     size_t size)
{
	if (!buf || !size)
		return -EINVAL;

	return qcom_scmi_send_cmd(ph, GET_PARAM, buf, 0, algo_str,
				  param_id, size, true);
}

static int qcom_scmi_start_activity(const struct scmi_protocol_handle *ph,
				    void *buf, u64 algo_str, u32 param_id,
				    size_t size)
{
	if (!buf && size)
		return -EINVAL;

	return qcom_scmi_send_cmd(ph, START_ACTIVITY, buf, size, algo_str,
				  param_id, 0, false);
}

static int qcom_scmi_stop_activity(const struct scmi_protocol_handle *ph,
				   void *buf, u64 algo_str, u32 param_id,
				   size_t size)
{
	if (!buf && size)
		return -EINVAL;

	return qcom_scmi_send_cmd(ph, STOP_ACTIVITY, buf, size, algo_str,
				  param_id, 0, false);
}

static struct qcom_scmi_vendor_ops qcom_proto_ops = {
	.set_param = qcom_scmi_set_param,
	.get_param = qcom_scmi_get_param,
	.get_param_exact = qcom_scmi_get_param_exact,
	.start_activity = qcom_scmi_start_activity,
	.stop_activity = qcom_scmi_stop_activity,
};

static int qcom_scmi_vendor_protocol_init(const struct scmi_protocol_handle *ph)
{
	u32 version;
	int ret;

	ret = ph->xops->version_get(ph, &version);
	if (ret == -ETIMEDOUT)
		ret = -EPROBE_DEFER;
	if (ret)
		return dev_err_probe(ph->dev, ret, "Unable to get version\n");

	dev_dbg(ph->dev, "qcom scmi version %d.%d\n",
		PROTOCOL_REV_MAJOR(version), PROTOCOL_REV_MINOR(version));
	return 0;
}

static const struct scmi_protocol qcom_scmi_vendor = {
	.id = QCOM_SCMI_VENDOR_PROTOCOL,
	.owner = THIS_MODULE,
	.instance_init = &qcom_scmi_vendor_protocol_init,
	.ops = &qcom_proto_ops,
	.vendor_id = QCOM_SCMI_VENDOR_ID,
	.supported_version = QCOM_SCMI_SUPPORTED_VERSION,
};
module_scmi_protocol(qcom_scmi_vendor);

MODULE_ALIAS("scmi-protocol-0x80-" QCOM_SCMI_VENDOR_ID);
MODULE_SOFTDEP("pre: qcom_cpucp");
MODULE_DESCRIPTION("qcom scmi vendor Protocol");
MODULE_LICENSE("GPL");
