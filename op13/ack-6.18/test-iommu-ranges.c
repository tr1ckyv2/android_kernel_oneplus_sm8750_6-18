// SPDX-License-Identifier: GPL-2.0-only
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>

typedef uint64_t u64;
#include "qcom-iommu-ranges.h"

int main(void)
{
	struct qcom_iova_range a, b;

	assert(!qcom_iova_range_init(&a, 0, 0));
	assert(!qcom_iova_range_init(&a, UINT64_MAX, 2));
	assert(!qcom_iova_range_init(&a, 2, UINT64_MAX));
	assert(qcom_iova_range_init(&a, UINT64_MAX, 1));
	assert(a.end == UINT64_MAX);
	assert(qcom_iova_range_init(&a, 0, UINT64_MAX));
	assert(a.end == UINT64_MAX - 1);
	assert(qcom_iova_range_init(&a, 10, 10));
	assert(qcom_iova_range_init(&b, 20, 10));
	assert(!qcom_iova_range_overlap(&a, &b));
	assert(qcom_iova_range_init(&b, 19, 10));
	assert(qcom_iova_range_overlap(&a, &b));
	assert(qcom_iova_range_overlap(&b, &a));
	assert(qcom_iova_range_init(&b, 0, 100));
	assert(qcom_iova_range_overlap(&a, &b));
	assert(qcom_iova_cells_valid(2, 1, 1));
	assert(qcom_iova_cells_valid(8, 2, 2));
	assert(qcom_iova_cells_valid(6, 2, 1));
	assert(!qcom_iova_cells_valid(0, 1, 1));
	assert(!qcom_iova_cells_valid(5, 1, 1));
	assert(!qcom_iova_cells_valid(4, 3, 1));
	assert(!qcom_iova_cells_valid(4, 0, 4));
	assert(!qcom_iova_cells_valid(4, -1, 2));
	return 0;
}
