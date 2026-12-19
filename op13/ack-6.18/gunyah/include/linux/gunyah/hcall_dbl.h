/* SPDX-License-Identifier: GPL-2.0-only */
/* Doorbell hypercall wrappers for the ACK 6.18 Gunyah hypercall layer. */
#ifndef __GH_HCALL_DBL_H
#define __GH_HCALL_DBL_H

#include <linux/err.h>
#include <linux/types.h>
#include <linux/gunyah.h>
#include <linux/gunyah/gh_common.h>

struct gh_hcall_dbl_send_resp {
	u64 old_flags;
};

static inline int gh_hcall_dbl_send(gh_capid_t dbl_capid,
				    gh_dbl_flags_t new_flags,
				    struct gh_hcall_dbl_send_resp *resp)
{
	u64 old_flags = 0;
	int ret;

	ret = gunyah_hypercall_bell_send(dbl_capid, new_flags, &old_flags);
	if (!ret && resp)
		resp->old_flags = old_flags;
	return ret;
}

struct gh_hcall_dbl_recv_resp {
	u64 old_flags;
};

static inline int gh_hcall_dbl_recv(gh_capid_t dbl_capid,
				    gh_dbl_flags_t clear_flags,
				    struct gh_hcall_dbl_recv_resp *resp)
{
	u64 old_flags = 0;
	int ret;

	ret = gunyah_hypercall_bell_recv(dbl_capid, clear_flags, &old_flags);
	if (!ret && resp)
		resp->old_flags = old_flags;
	return ret;
}

static inline int gh_hcall_dbl_mask(gh_capid_t dbl_capid,
				    gh_dbl_flags_t enable_mask,
				    gh_dbl_flags_t ack_mask)
{
	return gunyah_hypercall_bell_set_mask(dbl_capid, enable_mask, ack_mask);
}

static inline int gh_hcall_dbl_reset(gh_capid_t dbl_capid)
{
	return gunyah_hypercall_bell_reset(dbl_capid);
}

#endif
