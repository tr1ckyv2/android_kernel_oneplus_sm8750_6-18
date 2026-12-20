/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * Minimal OPLUS haptic feedback interface for the staged qcom-hv-haptics
 * driver. The full OPLUS module is not part of this tree; diagnostics are
 * compiled only when CONFIG_HAPTIC_FEEDBACK_MODULE is enabled.
 */
#ifndef _HAPTIC_FEEDBACK_H_
#define _HAPTIC_FEEDBACK_H_

#include <linux/types.h>

enum haptic_fb_track_type {
	HAPTIC_I2C_READ_TRACK_ERR,
	HAPTIC_I2C_WRITE_TRACK_ERR,
	HAPTIC_F0_CALI_TRACK,
	HAPTIC_OSC_CALI_TRACK,
	HAPTIC_MEM_ALLOC_TRACK,
	HAPTIC_SPMI_READ_TRACK_ERR,
	HAPTIC_SPMI_WRITE_TRACK_ERR,
	HAPTIC_UVLO_MODE_TRACK,
	HAPTIC_TRACK_TYPE_MAX,
};

static inline int oplus_haptic_track_dev_err(u32 track_type, u32 reg_addr,
					     u32 err_code)
{
	return 0;
}

static inline int oplus_haptic_track_fre_cail(u32 track_type, u32 cali_data,
					      u32 result_flag, char *fail_info)
{
	return 0;
}

static inline int oplus_haptic_track_mem_alloc_err(u32 track_type,
						   u32 alloc_len,
						   const char *fun_name)
{
	return 0;
}

static inline int oplus_haptic_track_uvlo(u32 track_type, u32 reg_value,
					  char *fail_info)
{
	return 0;
}

#endif /* _HAPTIC_FEEDBACK_H_ */
