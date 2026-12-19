// SPDX-License-Identifier: GPL-2.0-only
#ifndef DODGE_RPMH_STATS_LAYOUT_H
#define DODGE_RPMH_STATS_LAYOUT_H

#define RPMH_V4_RECORD_OFFSET	0x48
#define RPMH_V4_RECORDS		3
#define RPMH_DDR_OFFSET		0xb8
#define RPMH_DDR_HEADER		8
#define RPMH_DDR_ENTRY_SIZE	16
#define RPMH_DDR_MAX_MODES	20
#define RPMH_STATS_MAGIC	0x9d
#define RPMH_STATS_DDR_IOCTL	13

/* Shared with the host-side boundary tests. No firmware-controlled sum. */
static inline int rpmh_ddr_fits(size_t size, unsigned int count, size_t extra)
{
	size_t used;

	if (count > RPMH_DDR_MAX_MODES ||
	    size < RPMH_DDR_OFFSET + RPMH_DDR_HEADER)
		return 0;
	used = RPMH_DDR_OFFSET + RPMH_DDR_HEADER + count * RPMH_DDR_ENTRY_SIZE;
	return used <= size && extra <= size - used;
}

static inline int rpmh_ioctl_valid(unsigned int cmd, unsigned int pointer_size)
{
	return _IOC_TYPE(cmd) == RPMH_STATS_MAGIC &&
	       _IOC_DIR(cmd) == _IOC_READ &&
	       _IOC_SIZE(cmd) == pointer_size &&
	       _IOC_NR(cmd) <= RPMH_STATS_DDR_IOCTL;
}

#endif
