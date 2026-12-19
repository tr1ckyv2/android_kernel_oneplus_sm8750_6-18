// SPDX-License-Identifier: GPL-2.0-only
/*
 * Copyright (c) 2020-2021, The Linux Foundation. All rights reserved.
 * Copyright (c) 2022-2024 Qualcomm Innovation Center, Inc. All rights reserved.
 *
 * ACK 6.18 range and reservation subset of the pinned SM8750 utility.
 * No domain attachment, DMA mapping, page-table, SID or VMID changes.
 */
#include <linux/device.h>
#include <linux/iommu.h>
#include <linux/list.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/slab.h>
#include <linux/qcom-iommu-util.h>
#include "qcom-iommu-ranges.h"

struct range_property {
	struct device_node *node;
	const __be32 *cells;
	unsigned int words;
	unsigned int naddr;
	unsigned int nsize;
};

static int range_property_get(struct device *dev, const char *name,
			      struct range_property *prop)
{
	struct device_node *node;
	int len, naddr, nsize;

	if (!dev || !dev->of_node)
		return -ENODEV;

	/* An invalid explicit group phandle must not fall back to the device. */
	if (of_find_property(dev->of_node, "qcom,iommu-group", NULL)) {
		node = of_parse_phandle(dev->of_node, "qcom,iommu-group", 0);
		if (!node)
			return -EINVAL;
	} else {
		node = of_node_get(dev->of_node);
	}

	prop->cells = of_get_property(node, name, &len);
	if (!prop->cells) {
		int ret = of_find_property(node, name, NULL) ? -EINVAL : -ENODEV;

		of_node_put(node);
		return ret;
	}

	naddr = of_n_addr_cells(node);
	nsize = of_n_size_cells(node);
	if (len <= 0 || len % sizeof(u32) ||
	    !qcom_iova_cells_valid(len / sizeof(u32), naddr, nsize)) {
		of_node_put(node);
		return -EINVAL;
	}

	prop->node = node;
	prop->words = len / sizeof(u32);
	prop->naddr = naddr;
	prop->nsize = nsize;
	return 0;
}

static int range_read(const struct range_property *prop, unsigned int offset,
		      struct qcom_iova_range *range)
{
	const __be32 *p = prop->cells + offset;
	u64 start = of_read_number(p, prop->naddr);
	u64 size = of_read_number(p + prop->naddr, prop->nsize);

	if (!qcom_iova_range_init(range, start, size))
		return -EINVAL;
	return 0;
}

static int append_reserved(struct list_head *head, u64 start, u64 length)
{
	struct iommu_resv_region *region;

	if (!length || (u64)(phys_addr_t)start != start ||
	    (u64)(size_t)length != length)
		return -ERANGE;

	region = iommu_alloc_resv_region(start, length, 0,
					 IOMMU_RESV_RESERVED, GFP_KERNEL);
	if (!region)
		return -ENOMEM;
	list_add_tail(&region->list, head);
	return 0;
}

static int insert_dma_range(struct list_head *head, const struct qcom_iova_range *range)
{
	struct iommu_resv_region *region, *new;
	u64 length = range->end - range->start + 1;

	list_for_each_entry(region, head, list) {
		struct qcom_iova_range existing;

		if (!qcom_iova_range_init(&existing, region->start, region->length))
			return -EINVAL;
		if (qcom_iova_range_overlap(range, &existing))
			return -EINVAL;
		if (range->start < existing.start)
			break;
	}

	if (!length || (u64)(phys_addr_t)range->start != range->start ||
	    (u64)(size_t)length != length)
		return -ERANGE;

	new = iommu_alloc_resv_region(range->start, length, 0,
				      IOMMU_RESV_RESERVED, GFP_KERNEL);
	if (!new)
		return -ENOMEM;

	list_add_tail(&new->list, &region->list);
	return 0;
}

int qcom_iommu_generate_dma_regions(struct device *dev, struct list_head *head)
{
	struct range_property prop;
	struct qcom_iova_range range;
	LIST_HEAD(parsed);
	unsigned int offset;
	int ret;

	if (!head || !list_empty(head))
		return -EINVAL;

	ret = range_property_get(dev, "qcom,iommu-dma-addr-pool", &prop);
	if (ret)
		return ret;

	for (offset = 0; offset < prop.words; offset += prop.naddr + prop.nsize) {
		ret = range_read(&prop, offset, &range);
		if (!ret)
			ret = insert_dma_range(&parsed, &range);
		if (ret)
			break;
	}
	of_node_put(prop.node);

	if (ret) {
		iommu_put_resv_regions(dev, &parsed);
		return ret;
	}
	list_splice_tail_init(&parsed, head);
	return 0;
}
EXPORT_SYMBOL_GPL(qcom_iommu_generate_dma_regions);

/*
 * The downstream void callback silently drops malformed pools or failed
 * allocations. Keep this checked version separate until a native caller
 * can handle errors without accidentally expanding the usable aperture.
 */
int qcom_iommu_generate_resv_regions_checked(struct device *dev, struct list_head *head)
{
	struct iommu_resv_region *region;
	LIST_HEAD(dma);
	LIST_HEAD(reserved);
	u64 cursor = 0, end;
	bool reached_end = false;
	int ret;

	if (!head || !list_empty(head))
		return -EINVAL;

	ret = qcom_iommu_generate_dma_regions(dev, &dma);
	if (ret)
		return ret;

	list_for_each_entry(region, &dma, list) {
		if (region->start > cursor) {
			ret = append_reserved(&reserved, cursor, region->start - cursor);
			if (ret)
				goto out;
		}
		end = region->start + (u64)region->length - 1;
		if (end == (u64)~0ULL) {
			reached_end = true;
			break;
		}
		cursor = end + 1;
	}
	if (!reached_end) {
		ret = append_reserved(&reserved, cursor, (u64)~0ULL - cursor + 1);
		if (ret)
			goto out;
	}

	list_splice_tail_init(&reserved, head);
out:
	iommu_put_resv_regions(dev, &reserved);
	iommu_put_resv_regions(dev, &dma);
	return ret;
}
EXPORT_SYMBOL_GPL(qcom_iommu_generate_resv_regions_checked);

void qcom_iommu_get_resv_regions(struct device *dev, struct list_head *head)
{
	if (dev && head && device_iommu_mapped(dev))
		iommu_get_resv_regions(dev, head);
}
EXPORT_SYMBOL_GPL(qcom_iommu_get_resv_regions);

int qcom_iommu_get_dt_geometry(struct device *dev, u64 *start, u64 *end)
{
	struct range_property prop;
	struct qcom_iova_range range;
	int ret;

	if (!start || !end)
		return -EINVAL;

	ret = range_property_get(dev, "qcom,iommu-geometry", &prop);
	if (ret)
		return ret;
	if (prop.words != prop.naddr + prop.nsize)
		ret = -EINVAL;
	else
		ret = range_read(&prop, 0, &range);
	of_node_put(prop.node);

	if (!ret) {
		*start = range.start;
		*end = range.end;
	}
	return ret;
}
EXPORT_SYMBOL_GPL(qcom_iommu_get_dt_geometry);

MODULE_DESCRIPTION("Qualcomm IOMMU checked DT range and reservation helpers");
MODULE_LICENSE("GPL");
