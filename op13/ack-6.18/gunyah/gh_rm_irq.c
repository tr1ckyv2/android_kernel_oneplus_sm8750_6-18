// SPDX-License-Identifier: GPL-2.0-only
/*
 * Copyright (c) 2021, The Linux Foundation. All rights reserved.
 * Copyright (c) 2023-2024 Qualcomm Innovation Center, Inc. All rights reserved.
 *
 * vIRQ mapping helpers for the ACK 6.18 gh_rm_drv compatibility module.
 * Uses the ACK native GIC interrupt domains instead of asm/gunyah.h.
 */
#include <linux/idr.h>
#include <linux/irq.h>
#include <linux/irqdomain.h>
#include <linux/of.h>
#include <linux/of_irq.h>
#include <linux/module.h>

#include <dt-bindings/interrupt-controller/arm-gic.h>
#include <linux/gunyah/gh_common.h>
#include "gh_rm_drv_private.h"

#define GIC_V3_SPI_MAX		1019
#define IRQ_OFFSET		32

static DEFINE_IDR(gh_rm_free_virq_idr);

static int dodge_gunyah_fill_irq_fwspec_params(u32 virq,
					       struct irq_fwspec *fwspec)
{
	/* Assume that Gunyah gave us an SPI or ESPI; defensively check it */
	if (WARN(virq < 32, "Unexpected virq: %d\n", virq))
		return -EINVAL;
	if (virq <= 1019) {
		fwspec->param_count = 3;
		fwspec->param[0] = GIC_SPI;
		fwspec->param[1] = virq - 32; /* virq 32 -> SPI 0 */
		fwspec->param[2] = IRQ_TYPE_EDGE_RISING;
	} else if (WARN(virq < 4096, "Unexpected virq: %d\n", virq)) {
		return -EINVAL;
	} else if (virq < 5120) {
		fwspec->param_count = 3;
		fwspec->param[0] = GIC_ESPI;
		fwspec->param[1] = virq - 4096; /* virq 4096 -> ESPI 0 */
		fwspec->param[2] = IRQ_TYPE_EDGE_RISING;
	} else {
		WARN(1, "Unexpected virq: %d\n", virq);
		return -EINVAL;
	}
	return 0;
}

int gh_get_irq(u32 virq, u32 type, struct fwnode_handle *fw_handle)
{
	struct irq_fwspec fwspec = {};
	int ret;

	ret = dodge_gunyah_fill_irq_fwspec_params(virq, &fwspec);
	if (ret) {
		pr_err("Failed to translate interrupt: type: %d virq: %d: ret: %d\n",
		       type, virq, ret);
		return ret;
	}

	fwspec.fwnode = fw_handle;
	fwspec.param[2] = type;

	return irq_create_fwspec_mapping(&fwspec);
}

int gh_get_virq(int base_virq, int virq)
{
	int ret;

	ret = idr_alloc(&gh_rm_free_virq_idr, &gh_rm_free_virq_idr,
			base_virq - IRQ_OFFSET, GIC_V3_SPI_MAX, GFP_KERNEL);
	if (ret < 0)
		return ret;

	ret += IRQ_OFFSET;
	return ret;
}

int gh_put_virq(int virq)
{
	void *idr_ptr;
	int virq_num;

	virq_num = virq - IRQ_OFFSET;
	idr_ptr = idr_find(&gh_rm_free_virq_idr, virq_num);
	if (idr_ptr) {
		idr_remove(&gh_rm_free_virq_idr, virq_num);
		return 0;
	}

	return -EINVAL;
}

int gh_put_irq(int irq)
{
	struct irq_data *irq_data;
	unsigned long virq;

	if (irq <= 0)
		return -EINVAL;

	irq_data = irq_get_irq_data(irq);
	if (!irq_data)
		return -EINVAL;

	virq = irq_data->hwirq;

	irq_dispose_mapping(irq);

	return gh_put_virq(virq);
}
