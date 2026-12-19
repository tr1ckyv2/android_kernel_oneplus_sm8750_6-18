// SPDX-License-Identifier: GPL-2.0-only
/*
 * Copyright (c) 2011-2021, The Linux Foundation. All rights reserved.
 * Copyright (c) 2022-2025, Qualcomm Innovation Center, Inc. All rights reserved.
 *
 * RPMh v4 diagnostic ABI from the pinned LineageOS SM8750 qcom_stats.
 * The only QMP requests are the original statistics queries. This
 * driver does not set a DDR frequency, vote, or power state.
 */
#include <linux/build_bug.h>
#include <linux/compat.h>
#include <linux/debugfs.h>
#include <linux/device.h>
#include <linux/fs.h>
#include <linux/io.h>
#include <linux/ioctl.h>
#include <linux/kref.h>
#include <linux/miscdevice.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/of.h>
#include <linux/overflow.h>
#include <linux/platform_device.h>
#include <linux/seq_file.h>
#include <linux/slab.h>
#include <linux/string.h>
#include <linux/uaccess.h>
#include <linux/soc/qcom/qcom_aoss.h>
#include <linux/soc/qcom/smem.h>
#include <clocksource/arm_arch_timer.h>
#include <asm/barrier.h>
#include <soc/qcom/qcom_stats.h>
#include "qcom_rpmh_stats_layout.h"

#define DDR_STATS_MAGIC_KEY	0xa1157a75
#define DDR_MAX_DRV		28
#define DDR_DRV_ABSENT		0xdeaddead
#define DDR_DRV_INVALID		0xffffdead
#define DDR_VOTE_MASK		0x3fff
#define LLC_ISLAND_SMEM_ID	661
#define LLC_ISLAND_HOST		2

struct rpmh_record {
	__le32 type;
	__le32 count;
	__le64 entered;
	__le64 exited;
	__le64 accumulated;
};

/* Vendor userspace ABI: pointer-sized _IOR command, fixed 32-byte record. */
struct sleep_stats {
	u32 stat_type;
	u32 count;
	u64 last_entered_at;
	u64 last_exited_at;
	u64 accumulated;
};

struct ddr_record {
	__le32 type;
	__le32 count;
	__le64 duration;
};

static_assert(sizeof(struct rpmh_record) == 32);
static_assert(sizeof(struct sleep_stats) == 32);
static_assert(sizeof(struct ddr_record) == RPMH_DDR_ENTRY_SIZE);
static_assert(sizeof(struct ddr_stats_change_his_info) == 40);

/* Indexed by the pinned ioctl numbers, not by debugfs list position. */
static const struct {
	const char *name;
	unsigned int item;
	unsigned int host;
} subsystems[] = {
	{ "apss", 631, QCOM_SMEM_HOST_ANY },
	{ "modem", 605, 1 },
	{ "wpss", 605, 13 },
	{ "adsp", 606, 2 },
	{ "adsp_island", 613, 2 },
	{ "cdsp", 607, 5 },
	{ "slpi", 608, 3 },
	{ "gpu", 609, 0 },
	{ "display", 610, 0 },
	{ "slpi_island", 613, 3 },
};

static const char * const soc_names[] = { "aosd", "cxsd", "ddr" };

struct rpmh_data;

struct stat_file {
	struct rpmh_data *data;
	unsigned int id;
};

struct rpmh_data {
	void __iomem *base;
	size_t size;
	struct qmp *qmp;
	struct kref refs;
	struct miscdevice misc;
	struct stat_file files[ARRAY_SIZE(subsystems) + RPMH_V4_RECORDS];
	bool present[ARRAY_SIZE(subsystems)];
	bool online;
};

/*
 * Serialize QMP, table reads, and removal with kernel API callers and open
 * file descriptors. The pointer exists only while mappings are valid.
 */
static DEFINE_MUTEX(rpmh_lock);
static struct rpmh_data *active;

static int snapshot_io(void *dst, void __iomem *src, size_t size)
{
	u8 verify[sizeof(struct rpmh_record)];
	int retry;

	if (size > sizeof(verify))
		return -EINVAL;
	for (retry = 0; retry < 5; retry++) {
		memcpy_fromio(dst, src, size);
		memcpy_fromio(verify, src, size);
		if (!memcmp(dst, verify, size))
			return 0;
	}
	return -EAGAIN;
}

static int stat_decode(const struct rpmh_record *rec, struct sleep_stats *out,
		       bool adjust)
{
	u64 now;

	out->stat_type = le32_to_cpu(rec->type);
	out->count = le32_to_cpu(rec->count);
	out->last_entered_at = le64_to_cpu(rec->entered);
	out->last_exited_at = le64_to_cpu(rec->exited);
	out->accumulated = le64_to_cpu(rec->accumulated);
	if (adjust && out->last_entered_at > out->last_exited_at) {
		now = arch_timer_read_counter();
		if (now < out->last_entered_at ||
		    check_add_overflow(out->accumulated, now - out->last_entered_at,
				       &out->accumulated))
			return -EOVERFLOW;
	}
	return 0;
}

static int read_stat(struct rpmh_data *data, unsigned int id,
		     struct sleep_stats *out, bool adjust)
{
	struct rpmh_record rec, verify;
	size_t size;
	void *smem;
	int ret, retry;

	if (!data->online)
		return -ENODEV;

	if (id < ARRAY_SIZE(subsystems)) {
		if (!data->present[id])
			return -ENODEV;
		smem = qcom_smem_get(subsystems[id].host, subsystems[id].item, &size);
		if (IS_ERR(smem))
			return PTR_ERR(smem);
		if (size < sizeof(rec))
			return -EINVAL;
		for (retry = 0; retry < 5; retry++) {
			memcpy(&rec, smem, sizeof(rec));
			dma_rmb();
			memcpy(&verify, smem, sizeof(verify));
			if (!memcmp(&rec, &verify, sizeof(rec)))
				return stat_decode(&rec, out, adjust);
		}
		return -EAGAIN;
	}

	id -= ARRAY_SIZE(subsystems);
	if (id >= RPMH_V4_RECORDS)
		return -EINVAL;

	ret = snapshot_io(&rec, data->base + RPMH_V4_RECORD_OFFSET +
			  id * sizeof(rec), sizeof(rec));
	return ret ?: stat_decode(&rec, out, adjust);
}

/* The magic and count are firmware-owned. Validate before every payload. */
static int ddr_count(struct rpmh_data *data, size_t extra, u32 *count)
{
	void __iomem *base = data->base + RPMH_DDR_OFFSET;

	if (!rpmh_ddr_fits(data->size, 0, 0))
		return -EINVAL;
	if (readl_relaxed(base) != DDR_STATS_MAGIC_KEY)
		return -ENODATA;
	*count = readl_relaxed(base + sizeof(u32));
	if (!rpmh_ddr_fits(data->size, *count, extra))
		return -EOVERFLOW;
	if (!*count)
		return -ENODATA;
	return 0;
}

static int ddr_check_count(struct rpmh_data *data, u32 original)
{
	u32 count;
	int ret = ddr_count(data, 0, &count);

	return ret ?: (count == original ? 0 : -EAGAIN);
}

static int ddr_read(struct rpmh_data *data, struct sleep_stats *stats, u32 *count)
{
	struct ddr_record rec;
	void __iomem *reg;
	unsigned int i;
	int ret;

	ret = ddr_count(data, 0, count);
	if (ret)
		return ret;
	reg = data->base + RPMH_DDR_OFFSET + RPMH_DDR_HEADER;
	for (i = 0; i < *count; i++, reg += sizeof(rec)) {
		ret = snapshot_io(&rec, reg, sizeof(rec));
		if (ret)
			return ret;
		stats[i].stat_type = le32_to_cpu(rec.type);
		stats[i].count = le32_to_cpu(rec.count);
		stats[i].last_entered_at = DDR_DRV_ABSENT;
		stats[i].last_exited_at = DDR_DRV_ABSENT;
		stats[i].accumulated = le64_to_cpu(rec.duration);
	}

	return ddr_check_count(data, *count);
}

static bool is_freq(const struct sleep_stats *stat)
{
	return ((stat->stat_type >> 8) & 0xff) == 1;
}

/* Fixed, original AOSS query strings. Never accept an arbitrary message. */
static int ddr_sync(struct rpmh_data *data)
{
	return qmp_send(data->qmp, "{class: ddr, action: freqsync}");
}

static int ddr_payload(struct rpmh_data *data, void *dst, size_t size)
{
	u32 count;
	int ret = ddr_count(data, size, &count);

	if (ret)
		return ret;
	memcpy_fromio(dst, data->base + RPMH_DDR_OFFSET + RPMH_DDR_HEADER +
		      count * RPMH_DDR_ENTRY_SIZE, size);
	return ddr_check_count(data, count);
}

int qcom_stats_ddr_freqsync_msg(void)
{
	int ret;

	mutex_lock(&rpmh_lock);
	ret = active ? ddr_sync(active) : -ENODEV;
	mutex_unlock(&rpmh_lock);
	return ret;
}
EXPORT_SYMBOL_GPL(qcom_stats_ddr_freqsync_msg);

int ddr_stats_get_freq_count(void)
{
	struct sleep_stats stats[RPMH_DDR_MAX_MODES];
	u32 count, i;
	int ret, total = 0;

	mutex_lock(&rpmh_lock);
	ret = active ? ddr_read(active, stats, &count) : -ENODEV;
	if (!ret) {
		for (i = 0; i < count; i++)
			total += is_freq(&stats[i]);
		ret = total;
	}
	mutex_unlock(&rpmh_lock);
	return ret;
}
EXPORT_SYMBOL_GPL(ddr_stats_get_freq_count);

int ddr_stats_get_residency(int freq_count, struct ddr_freq_residency *out)
{
	struct sleep_stats stats[RPMH_DDR_MAX_MODES];
	u32 count, i;
	int ret, written = 0;

	if (freq_count < 0 || (!out && freq_count))
		return -EINVAL;
	mutex_lock(&rpmh_lock);
	ret = active ? ddr_read(active, stats, &count) : -ENODEV;
	if (!ret) {
		for (i = 0; i < count && written < freq_count; i++) {
			if (!is_freq(&stats[i]) || !stats[i].count)
				continue;
			out[written].freq = stats[i].stat_type >> 16;
			out[written++].residency = stats[i].accumulated;
		}
		ret = written;
	}
	mutex_unlock(&rpmh_lock);
	return ret;
}
EXPORT_SYMBOL_GPL(ddr_stats_get_residency);

int ddr_stats_get_ss_count(void)
{
	int ret;

	mutex_lock(&rpmh_lock);
	ret = active ? DDR_MAX_DRV : -ENODEV;
	mutex_unlock(&rpmh_lock);
	return ret;
}
EXPORT_SYMBOL_GPL(ddr_stats_get_ss_count);

int ddr_stats_get_ss_vote_info(int ss_count, struct ddr_stats_ss_vote_info *out)
{
	__le32 words[DDR_MAX_DRV];
	u32 val;
	int ret, i;

	if (!out || ss_count != DDR_MAX_DRV)
		return -EINVAL;
	mutex_lock(&rpmh_lock);
	ret = -ENODEV;
	if (active) {
		ret = qmp_send(active->qmp, "{class: ddr, res: drvs_ddr_votes}");
		if (!ret)
			ret = ddr_payload(active, words, sizeof(words));
	}
	if (!ret) {
		for (i = 0; i < ss_count; i++) {
			val = le32_to_cpu(words[i]);
			if (val == DDR_DRV_ABSENT || val == DDR_DRV_INVALID) {
				out[i].ab = val;
				out[i].ib = val;
			} else {
				out[i].ab = (val >> 14) & DDR_VOTE_MASK;
				out[i].ib = val & DDR_VOTE_MASK;
			}
		}
	}
	mutex_unlock(&rpmh_lock);
	return ret;
}
EXPORT_SYMBOL_GPL(ddr_stats_get_ss_vote_info);

int cx_stats_get_ss_vote_info(int ss_count, struct qcom_stats_cx_vote_info *out)
{
	u8 levels[DDR_MAX_DRV + sizeof(u32)];
	int ret, i;

	/* The legacy API wrote a 29th slot even when only 28 were requested. */
	if (!out || (ss_count != DDR_MAX_DRV && ss_count != DDR_MAX_DRV + 1))
		return -EINVAL;
	mutex_lock(&rpmh_lock);
	ret = -ENODEV;
	if (active) {
		ret = qmp_send(active->qmp, "{class: misc_debug, res: cx_vote}");
		if (!ret)
			ret = ddr_payload(active, levels, sizeof(levels));
	}
	if (!ret)
		for (i = 0; i < ss_count; i++)
			out[i].level = levels[i];
	mutex_unlock(&rpmh_lock);
	return ret;
}
EXPORT_SYMBOL_GPL(cx_stats_get_ss_vote_info);

int ddr_stats_get_change_his(struct ddr_stats_change_his_info *out)
{
	struct ddr_stats_change_his_info history;
	int ret;

	if (!out)
		return -EINVAL;
	mutex_lock(&rpmh_lock);
	ret = -ENODEV;
	if (active) {
		ret = qmp_send(active->qmp, "{class: misc_debug, res: ddr_his}");
		if (!ret)
			ret = ddr_payload(active, &history, sizeof(history));
	}
	if (!ret)
		*out = history;
	mutex_unlock(&rpmh_lock);
	return ret;
}
EXPORT_SYMBOL_GPL(ddr_stats_get_change_his);

int llc_stats_get_active_scids(struct llc_island_stats_active_scids *out)
{
	struct llc_island_stats_active_scids *scids;
	size_t size;
	int ret = -ENODEV;

	if (!out)
		return -EINVAL;
	mutex_lock(&rpmh_lock);
	if (active) {
		scids = qcom_smem_get(LLC_ISLAND_HOST, LLC_ISLAND_SMEM_ID, &size);
		if (IS_ERR(scids))
			ret = PTR_ERR(scids);
		else if (size < sizeof(*out))
			ret = -EINVAL;
		else {
			memcpy(out, scids, sizeof(*out));
			ret = 0;
		}
	}
	mutex_unlock(&rpmh_lock);
	return ret;
}
EXPORT_SYMBOL_GPL(llc_stats_get_active_scids);

static void free_stats(struct kref *refs)
{
	kfree(container_of(refs, struct rpmh_data, refs));
}

static int stats_open(struct inode *inode, struct file *file)
{
	struct rpmh_data *data = container_of(file->private_data,
					      struct rpmh_data, misc);
	int ret = -ENODEV;

	mutex_lock(&rpmh_lock);
	if (data->online && (file->f_mode & FMODE_READ)) {
		kref_get(&data->refs);
		file->private_data = data;
		ret = nonseekable_open(inode, file);
	}
	mutex_unlock(&rpmh_lock);
	return ret;
}

static int stats_release(struct inode *inode, struct file *file)
{
	struct rpmh_data *data = file->private_data;

	kref_put(&data->refs, free_stats);
	return 0;
}

static long stats_ioctl_common(struct file *file, unsigned int cmd,
			       void __user *arg, unsigned int pointer_size)
{
	struct rpmh_data *data = file->private_data;
	struct sleep_stats stats[RPMH_DDR_MAX_MODES] = {};
	u32 count = 1, i;
	int ret;

	if (!rpmh_ioctl_valid(cmd, pointer_size))
		return -ENOTTY;

	mutex_lock(&rpmh_lock);
	if (!data->online) {
		ret = -ENODEV;
	} else if (_IOC_NR(cmd) == RPMH_STATS_DDR_IOCTL) {
		ret = ddr_sync(data);
		if (!ret)
			ret = ddr_read(data, stats, &count);
		/* Preserve the vendor's valid-prefix convention. */
		if (!ret)
			for (i = 0; i < count; i++)
				if (is_freq(&stats[i]) && !stats[i].count) {
					count = i;
					break;
				}
		if (!ret && !count)
			ret = -ENODATA;
	} else {
		ret = read_stat(data, _IOC_NR(cmd), stats, true);
	}
	mutex_unlock(&rpmh_lock);
	if (ret)
		return ret;
	return copy_to_user(arg, stats, count * sizeof(*stats)) ? -EFAULT : 0;
}

static long stats_ioctl(struct file *file, unsigned int cmd, unsigned long arg)
{
	return stats_ioctl_common(file, cmd, (void __user *)arg, sizeof(void *));
}

#ifdef CONFIG_COMPAT
static long stats_compat_ioctl(struct file *file, unsigned int cmd,
			       unsigned long arg)
{
	return stats_ioctl_common(file, cmd, compat_ptr(arg), sizeof(compat_uptr_t));
}
#endif

static const struct file_operations stats_fops = {
	.owner = THIS_MODULE,
	.open = stats_open,
	.release = stats_release,
	.unlocked_ioctl = stats_ioctl,
#ifdef CONFIG_COMPAT
	.compat_ioctl = stats_compat_ioctl,
#endif
};

static int stat_show(struct seq_file *s, void *unused)
{
	const struct stat_file *f = s->private;
	struct sleep_stats stats;
	int ret;

	mutex_lock(&rpmh_lock);
	ret = read_stat(f->data, f->id, &stats, true);
	mutex_unlock(&rpmh_lock);
	if (ret)
		return ret;
	seq_printf(s, "Count: %u\nLast Entered At: %llu\nLast Exited At: %llu\n"
		   "Accumulated Duration: %llu\n", stats.count, stats.last_entered_at,
		   stats.last_exited_at, stats.accumulated);
	return 0;
}
DEFINE_SHOW_ATTRIBUTE(stat);

static int soc_sleep_show(struct seq_file *s, void *unused)
{
	struct rpmh_data *data = s->private;
	struct sleep_stats stats;
	unsigned int i;
	int ret = 0;

	mutex_lock(&rpmh_lock);
	for (i = 0; i < RPMH_V4_RECORDS; i++) {
		ret = read_stat(data, ARRAY_SIZE(subsystems) + i, &stats, false);
		if (ret)
			break;
		seq_printf(s, "Record %u: type=%08x count=%u entered=%llu exited=%llu "
			   "accumulated=%llu\n", i, stats.stat_type, stats.count,
			   stats.last_entered_at, stats.last_exited_at, stats.accumulated);
	}
	mutex_unlock(&rpmh_lock);
	return ret;
}
DEFINE_SHOW_ATTRIBUTE(soc_sleep);

static int ddr_stats_show(struct seq_file *s, void *unused)
{
	struct rpmh_data *data = s->private;
	struct sleep_stats stats[RPMH_DDR_MAX_MODES];
	u32 count, i;
	int ret;

	mutex_lock(&rpmh_lock);
	ret = data->online ? ddr_read(data, stats, &count) : -ENODEV;
	mutex_unlock(&rpmh_lock);
	if (ret)
		return ret;
	for (i = 0; i < count; i++) {
		if (is_freq(&stats[i]))
			seq_printf(s, "Freq %uMhz:\tCP IDX:%u\tcount:%u\tDuration (ticks):%llu\n",
				   stats[i].stat_type >> 16, stats[i].stat_type & 0x1f,
				   stats[i].count, stats[i].accumulated);
		else
			seq_printf(s, "LPM %u:\tName:0x%x\tcount:%u\tDuration (ticks):%llu\n",
				   i, stats[i].stat_type & 0xff, stats[i].count,
				   stats[i].accumulated);
	}
	return 0;
}
DEFINE_SHOW_ATTRIBUTE(ddr_stats);

static void remove_debugfs(void *data)
{
	debugfs_remove_recursive(data);
}

static void put_stats(void *data)
{
	struct rpmh_data *stats = data;

	kref_put(&stats->refs, free_stats);
}

static void put_qmp(void *data)
{
	qmp_put(data);
}

static void setup_debugfs(struct device *dev, struct rpmh_data *data)
{
	struct dentry *root;
	unsigned int i;

	root = debugfs_create_dir("qcom_stats", NULL);
	if (!IS_ERR_OR_NULL(root) &&
	    !devm_add_action_or_reset(dev, remove_debugfs, root)) {
		for (i = 0; i < ARRAY_SIZE(data->files); i++) {
			const char *name;

			if (i < ARRAY_SIZE(subsystems)) {
				if (!data->present[i])
					continue;
				name = subsystems[i].name;
			} else {
				name = soc_names[i - ARRAY_SIZE(subsystems)];
			}
			data->files[i].data = data;
			data->files[i].id = i;
			debugfs_create_file(name, 0400, root, &data->files[i], &stat_fops);
		}
		debugfs_create_file("ddr_stats", 0400, root, data, &ddr_stats_fops);
	}

	/* Keep the original v4-port diagnostic path as well. */
	root = debugfs_create_dir("qcom_rpmh_stats_v4", NULL);
	if (!IS_ERR_OR_NULL(root) &&
	    !devm_add_action_or_reset(dev, remove_debugfs, root))
		debugfs_create_file("soc_sleep_stats", 0400, root, data, &soc_sleep_fops);
}

static int rpmh_v4_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct resource *res;
	struct rpmh_data *data;
	unsigned int i;
	int ret;

	res = platform_get_resource(pdev, IORESOURCE_MEM, 0);
	if (!res || !rpmh_ddr_fits(resource_size(res), RPMH_DDR_MAX_MODES,
				   DDR_MAX_DRV * sizeof(u32)))
		return dev_err_probe(dev, -EINVAL, "short RPMh v4 statistics window\n");

	data = kzalloc(sizeof(*data), GFP_KERNEL);
	if (!data)
		return -ENOMEM;
	kref_init(&data->refs);
	ret = devm_add_action_or_reset(dev, put_stats, data);
	if (ret)
		return ret;

	data->size = resource_size(res);
	data->base = devm_ioremap_resource(dev, res);
	if (IS_ERR(data->base))
		return PTR_ERR(data->base);
	data->qmp = qmp_get(dev);
	if (IS_ERR(data->qmp))
		return dev_err_probe(dev, PTR_ERR(data->qmp), "RPMh QMP unavailable\n");
	ret = devm_add_action_or_reset(dev, put_qmp, data->qmp);
	if (ret)
		return ret;

	for (i = 0; i < ARRAY_SIZE(subsystems); i++)
		data->present[i] = of_property_match_string(dev->of_node, "ss-name",
							    subsystems[i].name) >= 0;

	setup_debugfs(dev, data);
	data->misc.minor = MISC_DYNAMIC_MINOR;
	data->misc.name = "stats";
	data->misc.fops = &stats_fops;
	data->misc.parent = dev;
	data->misc.mode = 0600;
	ret = misc_register(&data->misc);
	if (ret)
		return dev_err_probe(dev, ret, "register /dev/stats\n");

	mutex_lock(&rpmh_lock);
	active = data;
	data->online = true;
	mutex_unlock(&rpmh_lock);
	platform_set_drvdata(pdev, data);
	return 0;
}

static void rpmh_v4_remove(struct platform_device *pdev)
{
	struct rpmh_data *data = platform_get_drvdata(pdev);

	mutex_lock(&rpmh_lock);
	data->online = false;
	if (active == data)
		active = NULL;
	mutex_unlock(&rpmh_lock);
	misc_deregister(&data->misc);
}

static const struct of_device_id rpmh_v4_table[] = {
	{ .compatible = "qcom,rpmh-stats-v4" },
	{ }
};
MODULE_DEVICE_TABLE(of, rpmh_v4_table);

static struct platform_driver rpmh_v4_driver = {
	.probe = rpmh_v4_probe,
	.remove = rpmh_v4_remove,
	.driver = {
		.name = "qcom_rpmh_stats_v4",
		.of_match_table = rpmh_v4_table,
	},
};
module_platform_driver(rpmh_v4_driver);

MODULE_DESCRIPTION("Qualcomm RPMh v4 statistics and DDR query interface");
MODULE_LICENSE("GPL");
