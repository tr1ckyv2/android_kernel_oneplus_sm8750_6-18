// SPDX-License-Identifier: GPL-2.0-only
/*
 * Copyright (c) 2020-2021, The Linux Foundation. All rights reserved.
 * Copyright (c) 2022-2023 Qualcomm Innovation Center, Inc. All rights reserved.
 */

#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/slab.h>
#include <linux/of_platform.h>
#include <linux/of_device.h>
#include <linux/of_address.h>
#include <linux/of_reserved_mem.h>
#include <linux/string.h>

#include <linux/qcom_dma_heap.h>
#include "qcom_dt_parser.h"

static int populate_heap(struct device_node *node,
			 struct platform_heap *heap)
{
	int ret;

	/* Mandatory properties */
	ret = of_property_read_string(node, "qcom,dma-heap-name", &heap->name);
	if (ret)
		goto err;

	ret = of_property_read_u32(node, "qcom,dma-heap-type", &heap->type);
	if (ret) {
		pr_err("Reading %s property in node %s failed with err %d.\n",
		       "qcom,dma-heap-type", of_node_full_name(node), ret);
		goto err;
	}

	/* Optional properties */
	heap->is_uncached = of_property_read_bool(node, "qcom,uncached-heap");

	ret = of_property_read_u32(node, "qcom,token", &heap->token);
	if (ret && ret != -EINVAL)
		goto err;

	ret = of_property_read_u32(node, "qcom,max-align", &heap->max_align);
	if (ret && ret != -EINVAL)
		goto err;

	return 0;

err:
	if (ret)
		pr_err("%s: Unable to populate heap %s, err: %d\n",
				   __func__, of_node_full_name(node), ret);
	return ret;
}

void free_pdata(const struct platform_data *pdata)
{
	kfree(pdata->heaps);
	kfree(pdata);
}

static int heap_dt_init(struct device_node *mem_node,
			struct platform_heap *heap)
{
	struct device *dev = heap->dev;
	struct reserved_mem *rmem;
	int ret = 0;


	rmem = of_reserved_mem_lookup(mem_node);

	if (!rmem) {
		dev_err(dev, "Failed to find reserved memory region\n");
		return -EINVAL;
	}

	/* The only supported region is a managed, non-secure CMA pool. */
	if (!rmem->ops)
		return -ENODEV;
	ret = of_reserved_mem_device_init_by_idx(dev, dev->of_node, 0);
	if (ret) {
		dev_err(dev, "Failed to initialize memory region rc: %d\n", ret);
		return ret;
	}
	heap->rmem_attached = true;

	heap->base = rmem->base;
	heap->size = rmem->size;
	heap->is_nomap =  of_property_read_bool(mem_node, "no-map");

	return ret;
}

/*
 * Do not create or attach a device for a heap whose permission semantics
 * are not implemented. The pinned Sun DT describes this display region as
 * a non-secure reusable shared DMA pool. The other CMA and secure heaps
 * require their original mem_buf permission/ownership integration.
 */
static bool supported_heap(struct device_node *node,
			   struct device_node *mem_node,
			   const struct platform_heap *heap)
{
	return IS_ENABLED(CONFIG_QCOM_DMABUF_HEAPS_CMA) &&
	       heap->type == HEAP_TYPE_CMA && !heap->is_uncached &&
	       !strcmp(heap->name, "qcom,display") &&
	       !of_property_present(node, "qcom,token") &&
	       mem_node &&
	       of_node_name_eq(mem_node, "non_secure_display_region") &&
	       of_device_is_compatible(mem_node, "shared-dma-pool") &&
	       of_property_read_bool(mem_node, "reusable") &&
	       !of_property_read_bool(mem_node, "no-map");
}

void release_heap_device(struct platform_heap *heap)
{
	if (!heap->dev)
		return;
	if (heap->rmem_attached)
		of_reserved_mem_device_release(heap->dev);
	of_platform_device_destroy(heap->dev, NULL);
	heap->dev = NULL;
	heap->rmem_attached = false;
}

void release_heap_devices(struct platform_data *pdata)
{
	int i;

	for (i = 0; i < pdata->nr; i++)
		release_heap_device(&pdata->heaps[i]);
}

struct platform_data *parse_heap_dt(struct platform_device *pdev)
{
	struct platform_data *pdata;
	struct device_node *node, *mem_node;
	const struct device_node *dt_node = pdev->dev.of_node;
	int count = 0, ret;

	pdata = kzalloc(sizeof(*pdata), GFP_KERNEL);
	if (!pdata)
		return ERR_PTR(-ENOMEM);

	for_each_available_child_of_node(dt_node, node)
		count++;

	if (!count)
		return pdata;

	pdata->heaps = kcalloc(count, sizeof(*pdata->heaps), GFP_KERNEL);
	if (!pdata->heaps) {
		kfree(pdata);
		return ERR_PTR(-ENOMEM);
	}

	for_each_available_child_of_node(dt_node, node) {
		struct platform_heap heap = {};
		struct platform_device *new_dev;

		ret = populate_heap(node, &heap);
		if (ret)
			goto fail;

		mem_node = of_parse_phandle(node, "memory-region", 0);
		if (!supported_heap(node, mem_node, &heap)) {
			dev_warn(&pdev->dev,
				 "heap %s not supported without verified permissions; skipping\n",
				 heap.name);
			of_node_put(mem_node);
			continue;
		}

		new_dev = of_platform_device_create(node, NULL, &pdev->dev);
		if (!new_dev) {
			ret = -ENODEV;
			of_node_put(mem_node);
			goto fail;
		}
		heap.dev = &new_dev->dev;
		ret = of_dma_configure(heap.dev, node, true);
		if (!ret)
			ret = heap_dt_init(mem_node, &heap);
		of_node_put(mem_node);
		if (ret) {
			release_heap_device(&heap);
			goto fail;
		}

		pdata->heaps[pdata->nr++] = heap;
	}

	return pdata;

fail:
	of_node_put(node);
	release_heap_devices(pdata);
	free_pdata(pdata);
	return ERR_PTR(ret);
}
