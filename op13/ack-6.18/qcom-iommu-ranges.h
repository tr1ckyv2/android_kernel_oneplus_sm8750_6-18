/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef DODGE_QCOM_IOMMU_RANGES_H
#define DODGE_QCOM_IOMMU_RANGES_H

/* Pure helpers shared with host-side boundary tests. */
struct qcom_iova_range {
	u64 start;
	u64 end;
};

static inline bool qcom_iova_range_init(struct qcom_iova_range *range,
				       u64 start, u64 length)
{
	if (!length || length - 1 > (u64)~0ULL - start)
		return false;
	range->start = start;
	range->end = start + length - 1;
	return true;
}

static inline bool qcom_iova_range_overlap(const struct qcom_iova_range *a,
					   const struct qcom_iova_range *b)
{
	return a->start <= b->end && b->start <= a->end;
}

/* OF cell widths supported by the ARM64 downstream binding. */
static inline bool qcom_iova_cells_valid(unsigned int words, int addr, int size)
{
	return addr >= 1 && addr <= 2 && size >= 1 && size <= 2 &&
	       words && !(words % (addr + size));
}

#endif
