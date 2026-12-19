/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef _LINUX_DODGE_PROGRESS_H
#define _LINUX_DODGE_PROGRESS_H

#include <linux/io.h>
#include <linux/kernel.h>
#include <asm/barrier.h>
#include <asm/cacheflush.h>

/*
 * Early boot progress marker for the dodge port.
 *
 * Write a valid persistent_ram pmsg record into the ramoops pmsg zone
 * (0x880040000) through the linear map, so the stock recovery can read it
 * from /sys/fs/pstore/pmsg-ramoops-0 after a failed boot.
 */
#define DODGE_PROGRESS_PHYS	0x880040000ULL
#define DODGE_PROGRESS_PREFIX	"DODGE-STAGE:"
#define DODGE_PROGRESS_MAX	40

static __always_inline void dodge_progress(const char *stage)
{
	volatile unsigned char *p =
		(volatile unsigned char *)__va(DODGE_PROGRESS_PHYS);
	unsigned int i, n = 0, size;
	unsigned char data[DODGE_PROGRESS_MAX];

	for (i = 0; DODGE_PROGRESS_PREFIX[i]; i++)
		data[n++] = DODGE_PROGRESS_PREFIX[i];
	for (i = 0; stage[i] && n < DODGE_PROGRESS_MAX - 2; i++)
		data[n++] = stage[i];
	data[n++] = '\n';
	size = n;

	for (i = 0; i < size; i++)
		p[12 + i] = data[i];
	/* start = 0 */
	p[4] = 0;
	p[5] = 0;
	p[6] = 0;
	p[7] = 0;
	/* size = data length (little endian) */
	p[8] = size & 0xff;
	p[9] = (size >> 8) & 0xff;
	p[10] = 0;
	p[11] = 0;
	/* sig = 0x43474244 ("DBGC"), written last */
	p[0] = 0x44;
	p[1] = 0x42;
	p[2] = 0x47;
	p[3] = 0x43;

	dcache_clean_inval_poc((unsigned long)p,
			       (unsigned long)(p + 12 + size));
	dsb(sy);
	isb();
}

#endif /* _LINUX_DODGE_PROGRESS_H */
