/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * Copyright (c) 2020-2021, The Linux Foundation. All rights reserved.
 * Copyright (c) 2022-2023 Qualcomm Innovation Center, Inc. All rights reserved.
 *
 * Verified range/reservation subset only, not the downstream extended
 * IOMMU operations, secure VMID or fastmap interfaces.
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
int qcom_iommu_generate_dma_regions(struct device *dev, struct list_head *head);
int qcom_iommu_generate_resv_regions_checked(struct device *dev, struct list_head *head);
void qcom_iommu_get_resv_regions(struct device *dev, struct list_head *head);

/*
 * Read exactly one DT geometry tuple, without changing domain->geometry
 * or inferring a fastmap aperture. Missing properties return -ENODEV.
 */
int qcom_iommu_get_dt_geometry(struct device *dev, u64 *start, u64 *end);

#endif
