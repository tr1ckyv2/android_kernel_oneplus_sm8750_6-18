/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * Copyright (c) 2020-2021, The Linux Foundation. All rights reserved.
 * Copyright (c) 2022-2023 Qualcomm Innovation Center, Inc. All rights reserved.
 *
 * Verified range/reservation subset plus the downstream DT group phandle,
 * void reservation callback and fastmap IOVA range query. The vendor
 * domain operations, secure VMID and page-table/fault interfaces need a
 * native arm-smmu hook and are intentionally not provided here.
 */
#ifndef __DODGE_QCOM_IOMMU_UTIL_H
#define __DODGE_QCOM_IOMMU_UTIL_H

#include <linux/iommu.h>
#include <linux/list.h>
#include <linux/types.h>

/*
 * Output lists must initially be empty. Free successful results with
 * iommu_put_resv_regions(). Errors leave output lists unchanged.
 */
struct device_node;

/* Downstream SID switch hooks used by the display SMMU client. Upstream
 * arm-smmu has no SID register handoff, so the port returns success and
 * leaves normal non-secure domain attachment to the generic IOMMU core. */
enum sid_switch_direction {
	SID_ACQUIRE,
	SID_RELEASE,
};

int qcom_iommu_sid_switch(struct device *dev, enum sid_switch_direction dir);
int qcom_iommu_enable_s1_translation(struct iommu_domain *domain);
/* arm-smmu.c: enable stage-1 translation for a qcom,iommu-earlymap domain. */
int arm_smmu_enable_s1_translation(struct iommu_domain *domain);

/* Returns a referenced node; callers must of_node_put() the result. */
struct device_node *qcom_iommu_group_parse_phandle(struct device *dev);

int qcom_iommu_generate_dma_regions(struct device *dev, struct list_head *head);
int qcom_iommu_generate_resv_regions_checked(struct device *dev, struct list_head *head);
void qcom_iommu_generate_resv_regions(struct device *dev, struct list_head *head);
void qcom_iommu_get_resv_regions(struct device *dev, struct list_head *head);

/* Below-4G IOVA aperture used by the downstream fastmap callers. */
int qcom_iommu_get_fast_iova_range(struct device *dev, dma_addr_t *iova_base,
				   dma_addr_t *iova_end);

/*
 * Read exactly one DT geometry tuple, without changing domain->geometry
 * or inferring a fastmap aperture. Missing properties return -ENODEV.
 */
int qcom_iommu_get_dt_geometry(struct device *dev, u64 *start, u64 *end);

#endif
