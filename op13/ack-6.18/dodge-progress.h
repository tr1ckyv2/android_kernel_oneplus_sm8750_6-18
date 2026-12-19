/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef _LINUX_DODGE_PROGRESS_H
#define _LINUX_DODGE_PROGRESS_H

#include <linux/printk.h>

/*
 * Keep boot progress in the kernel log. Ramoops replays the existing printk
 * buffer when its console registers. Do not access a guessed linear mapping:
 * the active boot DT may still mark this region no-map.
 */
static __always_inline void dodge_progress(const char *stage)
{
	pr_emerg("DODGE-STAGE:%s\n", stage);
}

#endif /* _LINUX_DODGE_PROGRESS_H */
