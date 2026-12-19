// SPDX-License-Identifier: GPL-2.0-only
/* Compile in userspace to exercise the helpers used by the kernel driver. */
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <sys/ioctl.h>
#include "qcom_rpmh_stats_layout.h"

int main(void)
{
	unsigned int count, nr, size;
	const size_t min = RPMH_DDR_OFFSET + RPMH_DDR_HEADER;

	assert(!rpmh_ddr_fits(min - 1, 0, 0));
	assert(rpmh_ddr_fits(min, 0, 0));
	assert(!rpmh_ddr_fits(min, 1, 0));
	assert(!rpmh_ddr_fits(SIZE_MAX, RPMH_DDR_MAX_MODES + 1, 0));
	assert(!rpmh_ddr_fits(SIZE_MAX, UINT32_MAX, 0));
	assert(!rpmh_ddr_fits(0x400, 20, SIZE_MAX));
	for (count = 0; count <= RPMH_DDR_MAX_MODES; count++) {
		size_t end = min + count * RPMH_DDR_ENTRY_SIZE;
		assert(rpmh_ddr_fits(end, count, 0));
		assert(!rpmh_ddr_fits(end - 1, count, 0));
		assert(!rpmh_ddr_fits(end, count, 1));
		assert(rpmh_ddr_fits(end + 112, count, 112));
		assert(!rpmh_ddr_fits(end + 111, count, 112));
	}
	/* All 14 original pointer-sized native and compat commands. */
	for (size = 4; size <= 8; size += 4) {
		for (nr = 0; nr <= 13; nr++) {
			assert(rpmh_ioctl_valid(_IOC(_IOC_READ, 0x9d, nr, size), size));
			assert(!rpmh_ioctl_valid(_IOC(_IOC_WRITE, 0x9d, nr, size), size));
			assert(!rpmh_ioctl_valid(_IOC(_IOC_READ, 0x9e, nr, size), size));
			assert(!rpmh_ioctl_valid(_IOC(_IOC_READ, 0x9d, nr, 32), size));
			assert(!rpmh_ioctl_valid(_IOC(_IOC_READ, 0x9d, nr, 12 - size), size));
		}
		assert(!rpmh_ioctl_valid(_IOC(_IOC_READ, 0x9d, 14, size), size));
	}
	return 0;
}
