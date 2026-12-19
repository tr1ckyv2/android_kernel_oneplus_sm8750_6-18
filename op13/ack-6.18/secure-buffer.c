// SPDX-License-Identifier: GPL-2.0-only
/*
 * Copyright (C) 2011 Google, Inc
 * Copyright (c) 2011-2021, The Linux Foundation. All rights reserved.
 * Copyright (c) 2023-2024 Qualcomm Innovation Center, Inc. All rights reserved.
 *
 * ACK 6.18 adaptation: the downstream batched SCM memory map interface is
 * not present in the upstream qcom_scm driver. Each scatter-gather entry is
 * assigned through qcom_scm_assign_mem() with the same source and
 * destination permission tuples. A failed assignment rolls back entries
 * already assigned when the source is HLOS only. Backing page markers,
 * VMID permission policy and the original DT binding stay unchanged.
 */

#include <linux/bitops.h>
#include <linux/dma-mapping.h>
#include <linux/firmware/qcom/qcom_scm.h>
#include <linux/gunyah/gh_rm_drv.h>
#include <linux/ktime.h>
#include <linux/kernel.h>
#include <linux/mm.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/scatterlist.h>
#include <linux/slab.h>
#include <soc/qcom/secure_buffer.h>

#define CREATE_TRACE_POINTS
#include "trace_secure_buffer.h"

#define SECURE_PAGE_MAGIC 0xEEEEEEEE

static struct device *qcom_secure_buffer_dev;
static bool vmid_cp_camera_preview_ro;

static void set_each_page_of_sg(struct sg_table *table, u64 flag)
{
	struct scatterlist *sg;
	int i = 0;

	for_each_sg(table->sgl, sg, table->nents, i) {
		int npages = sg->length / PAGE_SIZE;

		if (sg->length % PAGE_SIZE)
			npages++;
		while (npages--)
			set_page_private(pfn_to_page(page_to_pfn(sg_page(sg)) + npages), flag);
	}
}

int page_accessible(unsigned long pfn)
{
	struct page *page = pfn_to_page(pfn);

	if (page->private == SECURE_PAGE_MAGIC)
		return 0;
	return 1;
}
EXPORT_SYMBOL_GPL(page_accessible);

static int rollback_assigned(struct sg_table *table, unsigned int nents,
			     const int *dest_vmids, int dest_nelems)
{
	struct qcom_scm_vmperm hlos = {
		.vmid = VMID_HLOS,
		.perm = PERM_READ | PERM_WRITE | PERM_EXEC,
	};
	struct scatterlist *sg;
	u64 owners = 0;
	int i, ret = 0;

	for (i = 0; i < dest_nelems; i++) {
		if (dest_vmids[i] < 0 || dest_vmids[i] >= 64)
			return -EINVAL;
		owners |= BIT_ULL(dest_vmids[i]);
	}

	for_each_sg(table->sgl, sg, nents, i) {
		u64 src = owners;

		ret = qcom_scm_assign_mem(page_to_phys(sg_page(sg)), sg->length,
					  &src, &hlos, 1);
		if (ret)
			break;
	}
	return ret;
}

/*
 * _hyp_assign_table() - assign memory permissions for one scatter-gather table
 *
 * The caller keeps the source and destination arrays. rollback_on_assign_failure
 * is set for the exported entry and clear for the rollback itself.
 */
static int _hyp_assign_table(struct sg_table *table, unsigned int sg_nents,
			     u32 *source_vm_list, int source_nelems,
			     int *dest_vmids, int *dest_perms,
			     int dest_nelems,
			     bool rollback_on_assign_failure)
{
	struct qcom_scm_vmperm *newvm;
	struct scatterlist *sg;
	ktime_t start;
	u64 source_bits = 0;
	unsigned int assigned = 0;
	bool dest_hlos = false;
	int i, ret = 0;

	if (!qcom_secure_buffer_dev)
		return -EPROBE_DEFER;
	if (!table || !table->sgl || !source_vm_list || !source_nelems ||
	    !dest_vmids || !dest_perms || !dest_nelems || !table->nents)
		return -EINVAL;
	if (!sg_nents || sg_nents > table->nents)
		return -EINVAL;
	if (source_nelems > 64)
		return -EINVAL;

	for (i = 0; i < source_nelems; i++) {
		if (source_vm_list[i] >= 64)
			return -EINVAL;
		source_bits |= BIT_ULL(source_vm_list[i]);
	}

	newvm = kcalloc(dest_nelems, sizeof(*newvm), GFP_KERNEL);
	if (!newvm)
		return -ENOMEM;
	for (i = 0; i < dest_nelems; i++) {
		newvm[i].vmid = dest_vmids[i];
		newvm[i].perm = dest_perms[i];
		if (dest_vmids[i] == VMID_HLOS)
			dest_hlos = true;
	}

	trace_hyp_assign_info(source_vm_list, source_nelems, dest_vmids,
			      dest_perms, dest_nelems);
	start = ktime_get();
	for_each_sg(table->sgl, sg, sg_nents, i) {
		u64 src = source_bits;

		ret = qcom_scm_assign_mem(page_to_phys(sg_page(sg)), sg->length,
					  &src, newvm, dest_nelems);
		if (ret) {
			pr_err("%s: assign failed ret=%d entry=%d\n", __func__, ret, i);
			break;
		}
		assigned++;
	}

	if (ret && rollback_on_assign_failure && assigned) {
		int reclaim_ret;

		if (source_nelems != 1 || source_vm_list[0] != VMID_HLOS) {
			pr_err("%s: can only reclaim memory from HLOS\n", __func__);
			ret = -EADDRNOTAVAIL;
		} else {
			reclaim_ret = rollback_assigned(table, assigned, dest_vmids,
							dest_nelems);
			if (reclaim_ret) {
				pr_err("%s: rollback failed ret=%d\n", __func__,
				       reclaim_ret);
				ret = -EADDRNOTAVAIL;
			} else {
				pr_err("%s: reclaimed %u entries\n", __func__, assigned);
			}
		}
	}
	trace_hyp_assign_end(ktime_us_delta(ktime_get(), start), assigned);
	kfree(newvm);

	if (!ret) {
		if (dest_hlos)
			set_each_page_of_sg(table, 0);
		else
			set_each_page_of_sg(table, SECURE_PAGE_MAGIC);
	}
	return ret;
}

int hyp_assign_table(struct sg_table *table,
		     u32 *source_vm_list, int source_nelems,
		     int *dest_vmids, int *dest_perms,
		     int dest_nelems)
{
	if (!table)
		return -EINVAL;
	if (!gh_rm_needs_hyp_assign(source_vm_list, source_nelems,
				    dest_vmids, dest_nelems))
		return 0;

	return _hyp_assign_table(table, table->nents, source_vm_list, source_nelems,
				 dest_vmids, dest_perms, dest_nelems, true);
}
EXPORT_SYMBOL_GPL(hyp_assign_table);

const char *msm_secure_vmid_to_string(int secure_vmid)
{
	switch (secure_vmid) {
	case VMID_TZ:
		return "VMID_TZ";
	case VMID_HLOS:
		return "VMID_HLOS";
	case VMID_CP_TOUCH:
		return "VMID_CP_TOUCH";
	case VMID_CP_BITSTREAM:
		return "VMID_CP_BITSTREAM";
	case VMID_CP_PIXEL:
		return "VMID_CP_PIXEL";
	case VMID_CP_NON_PIXEL:
		return "VMID_CP_NON_PIXEL";
	case VMID_CP_CAMERA:
		return "VMID_CP_CAMERA";
	case VMID_HLOS_FREE:
		return "VMID_HLOS_FREE";
	case VMID_MSS_MSA:
		return "VMID_MSS_MSA";
	case VMID_MSS_NONMSA:
		return "VMID_MSS_NONMSA";
	case VMID_CP_SEC_DISPLAY:
		return "VMID_CP_SEC_DISPLAY";
	case VMID_CP_APP:
		return "VMID_CP_APP";
	case VMID_LPASS:
		return "VMID_LPASS";
	case VMID_WLAN:
		return "VMID_WLAN";
	case VMID_WLAN_CE:
		return "VMID_WLAN_CE";
	case VMID_CP_CAMERA_PREVIEW:
		return "VMID_CP_CAMERA_PREVIEW";
	case VMID_CP_SPSS_SP:
		return "VMID_CP_SPSS_SP";
	case VMID_CP_SPSS_SP_SHARED:
		return "VMID_CP_SPSS_SP_SHARED";
	case VMID_CP_SPSS_HLOS_SHARED:
		return "VMID_CP_SPSS_HLOS_SHARED";
	case VMID_ADSP_HEAP:
		return "VMID_ADSP_HEAP";
	case VMID_CP_CDSP:
		return "VMID_CP_CDSP";
	case VMID_NAV:
		return "VMID_NAV";
	case VMID_TVM:
		return "VMID_TVM";
	case VMID_OEMVM:
		return "VMID_OEMVM";
	case VMID_INVAL:
		return "VMID_INVAL";
	default:
		return "Unknown VMID";
	}
}
EXPORT_SYMBOL_GPL(msm_secure_vmid_to_string);

u32 msm_secure_get_vmid_perms(u32 vmid)
{
	if (vmid == VMID_CP_SEC_DISPLAY || (vmid == VMID_CP_CAMERA_PREVIEW &&
					    vmid_cp_camera_preview_ro))
		return PERM_READ;
	else if (vmid == VMID_CP_CDSP)
		return PERM_READ | PERM_WRITE | PERM_EXEC;
	else
		return PERM_READ | PERM_WRITE;
}
EXPORT_SYMBOL_GPL(msm_secure_get_vmid_perms);

static int qcom_secure_buffer_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	int ret;

	if (IS_ENABLED(CONFIG_ARM64)) {
		ret = dma_set_mask(dev, DMA_BIT_MASK(64));
		if (ret)
			return ret;
	}

	qcom_secure_buffer_dev = dev;
	vmid_cp_camera_preview_ro = of_property_read_bool(dev->of_node,
							  "qcom,vmid-cp-camera-preview-ro");
	return 0;
}

static const struct of_device_id qcom_secure_buffer_of_match[] = {
	{ .compatible = "qcom,secure-buffer" },
	{}
};
MODULE_DEVICE_TABLE(of, qcom_secure_buffer_of_match);

static struct platform_driver qcom_secure_buffer_driver = {
	.probe = qcom_secure_buffer_probe,
	.driver = {
		.name = "qcom_secure_buffer",
		.of_match_table = qcom_secure_buffer_of_match,
	},
};

static int __init qcom_secure_buffer_init(void)
{
	return platform_driver_register(&qcom_secure_buffer_driver);
}
subsys_initcall(qcom_secure_buffer_init);

static void __exit qcom_secure_buffer_exit(void)
{
	platform_driver_unregister(&qcom_secure_buffer_driver);
}
module_exit(qcom_secure_buffer_exit);

MODULE_DESCRIPTION("Qualcomm Technologies, Inc. Secure Buffer driver (ACK 6.18 port)");
MODULE_LICENSE("GPL");
