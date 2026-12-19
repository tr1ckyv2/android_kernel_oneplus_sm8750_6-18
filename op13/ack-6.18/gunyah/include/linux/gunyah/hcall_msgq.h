/* SPDX-License-Identifier: GPL-2.0-only */
/* Message queue hypercall wrappers for the ACK 6.18 Gunyah layer. */
#ifndef __GH_HCALL_MSGQ_H
#define __GH_HCALL_MSGQ_H

#include <linux/err.h>
#include <linux/types.h>
#include <linux/gunyah.h>
#include <linux/gunyah/gh_common.h>

struct gh_hcall_msgq_send_resp {
	bool not_full;
};

static inline int gh_hcall_msgq_send(gh_capid_t msgq_capid, size_t size,
				     void *data, u64 send_flags,
				     struct gh_hcall_msgq_send_resp *resp)
{
	bool ready = false;
	int ret;

	ret = gunyah_hypercall_msgq_send(msgq_capid, size, data, send_flags,
					 &ready);
	if (!ret && resp)
		resp->not_full = ready;
	return ret;
}

struct gh_hcall_msgq_recv_resp {
	size_t recv_size;
	bool not_empty;
};

static inline int gh_hcall_msgq_recv(gh_capid_t msgq_capid, void *buffer,
				     size_t max_size,
				     struct gh_hcall_msgq_recv_resp *resp)
{
	size_t recv_size = 0;
	bool ready = false;
	int ret;

	ret = gunyah_hypercall_msgq_recv(msgq_capid, buffer, max_size,
					 &recv_size, &ready);
	if (!ret && resp) {
		resp->recv_size = recv_size;
		resp->not_empty = ready;
	}
	return ret;
}

#endif
