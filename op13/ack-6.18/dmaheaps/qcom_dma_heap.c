// SPDX-License-Identifier: GPL-2.0-only
/*
 * Copyright (c) 2020-2021, The Linux Foundation. All rights reserved.
 * Copyright (c) 2022-2023 Qualcomm Innovation Center, Inc. All rights reserved.
 */

#include <linux/module.h>
#include <linux/of_platform.h>
#include <linux/platform_device.h>
#include <linux/err.h>

#include <linux/qcom_dma_heap.h>
#include "qcom_cma_heap.h"
#include "qcom_dt_parser.h"
#include "qcom_system_heap.h"
#include "qcom_dma_heap_priv.h"

/*
 * We cache the file ops used by DMA-BUFs so that a user with a struct file
 * pointer can determine if that file is for a DMA-BUF. NULL until the
 * first successful export.
 */
static const struct file_operations *dma_buf_cached_fops;

static int qcom_dma_heap_probe(struct platform_device *pdev)
{
	struct platform_data *heaps;
	int i, ret;
	bool incomplete = false;

	/* Validate supported reserved-memory bindings before registering heaps. */
	heaps = parse_heap_dt(pdev);
	if (IS_ERR(heaps))
		return dev_err_probe(&pdev->dev, PTR_ERR(heaps),
				     "failed to prepare heap devices\n");

	ret = qcom_system_heap_create("qcom,system", NULL, false);
	if (ret) {
		release_heap_devices(heaps);
		free_pdata(heaps);
		return dev_err_probe(&pdev->dev, ret,
				     "required qcom,system heap unavailable\n");
	}
#ifdef CONFIG_QCOM_DMABUF_HEAPS_SYSTEM_UNCACHED
	ret = qcom_system_heap_create("qcom,system-uncached", NULL, true);
	if (ret) {
		dev_err(&pdev->dev, "optional uncached heap unavailable: %d\n", ret);
		incomplete = true;
	}
#endif
	for (i = 0; i < heaps->nr; i++) {
		struct platform_heap *heap_data = &heaps->heaps[i];

		ret = qcom_add_cma_heap(heap_data);
		if (ret) {
			dev_err(&pdev->dev, "heap %s unavailable: %d\n",
				heap_data->name, ret);
			release_heap_device(heap_data);
			incomplete = true;
		} else {
			dev_info(&pdev->dev, "created non-secure heap %s\n",
				 heap_data->name);
		}
	}

	/*
	 * dma_heap_add() has no unregister API. Keep the registered system
	 * heap and any successfully registered non-secure CMA heap alive;
	 * report optional failures explicitly instead of retrying a partially
	 * registered probe or publishing an incorrect secure heap.
	 */
	free_pdata(heaps);
	if (incomplete)
		dev_warn(&pdev->dev, "partial non-secure heap initialization\n");
	return 0;
}

void qcom_store_dma_buf_fops(struct file *file)
{
	if (file)
		cmpxchg(&dma_buf_cached_fops, NULL, file->f_op);
}
EXPORT_SYMBOL(qcom_store_dma_buf_fops);

bool qcom_is_dma_buf_file(struct file *file)
{
	return file && file->f_op == READ_ONCE(dma_buf_cached_fops);
}
EXPORT_SYMBOL(qcom_is_dma_buf_file);

static const struct of_device_id qcom_dma_heap_match_table[] = {
	{.compatible = "qcom,dma-heaps"},
	{},
};

MODULE_DEVICE_TABLE(of, qcom_dma_heap_match_table);

static struct platform_driver qcom_dma_heap_driver = {
	.probe = qcom_dma_heap_probe,
	.driver = {
		.name = "qcom-dma-heap",
		.of_match_table = qcom_dma_heap_match_table,
		.suppress_bind_attrs = true,
	},
};

static int __init init_heap_driver(void)
{
	return platform_driver_register(&qcom_dma_heap_driver);
}
module_init(init_heap_driver);

MODULE_IMPORT_NS("DMA_BUF");
MODULE_IMPORT_NS("DMA_BUF_HEAP");
MODULE_DESCRIPTION("Qualcomm DMA-BUF heaps");
MODULE_LICENSE("GPL");
