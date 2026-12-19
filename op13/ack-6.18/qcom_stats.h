/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * Copyright (c) 2021, The Linux Foundation. All rights reserved.
 * Copyright (c) 2022-2024, Qualcomm Innovation Center, Inc. All rights reserved.
 *
 * DDR query subset of the downstream SM8750 qcom_stats kernel interface.
 */
#ifndef __DODGE_QCOM_STATS_H__
#define __DODGE_QCOM_STATS_H__

#include <linux/types.h>

#define DDR_HISTORY_MAX_ELEMENTS	2
#define NUM_MAX_SCID		64
#define LLC_ISLAND_STATS_RESVD	3

struct ddr_freq_residency {
	u32 freq;
	u64 residency;
};

struct ddr_stats_ss_vote_info {
	u32 ab;
	u32 ib;
};

struct ddr_stats_change_his_info {
	u32 mc_his;
	u32 shub_his;
	u32 last_2_mc_changes_hi[DDR_HISTORY_MAX_ELEMENTS];
	u32 last_2_mc_changes_lo[DDR_HISTORY_MAX_ELEMENTS];
	u32 last_2_shub_changes_hi[DDR_HISTORY_MAX_ELEMENTS];
	u32 last_2_shub_changes_lo[DDR_HISTORY_MAX_ELEMENTS];
};

struct qcom_stats_cx_vote_info {
	u8 level;
};

struct llc_island_stats_active_scids {
	u32 versionID;
	u64 scid_count[NUM_MAX_SCID];
	u64 cur_scid_status;
	u64 reserved[LLC_ISLAND_STATS_RESVD];
} __packed;

int qcom_stats_ddr_freqsync_msg(void);
int ddr_stats_get_freq_count(void);
int ddr_stats_get_residency(int freq_count, struct ddr_freq_residency *data);
int ddr_stats_get_ss_count(void);
int ddr_stats_get_ss_vote_info(int ss_count, struct ddr_stats_ss_vote_info *vote_info);
/* Pass 28 for subsystem levels, or 29 for the additional final CX level. */
int cx_stats_get_ss_vote_info(int ss_count, struct qcom_stats_cx_vote_info *vote_info);
int ddr_stats_get_change_his(struct ddr_stats_change_his_info *ddr_his_info);
int llc_stats_get_active_scids(struct llc_island_stats_active_scids *llc_active_scids);

#endif
