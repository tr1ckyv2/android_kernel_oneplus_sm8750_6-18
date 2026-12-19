#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Inventory native source paths and effective DT bindings for bring-up.

Reports observations only. Never creates, enables or remaps a DT node.
"""
import argparse
from collections import Counter
import csv
from pathlib import Path
import re
import struct
import subprocess

GROUPS = {
    "gunyah": r"gunyah|(?:^|,)gh[-_]",
    "mem-buf": r"mem[-_]buf|dma[-_]heaps",
    "qrtr-gunyah": r"qrtr[-_]gunyah",
    "iommu": r"smmu|iommu",
    "dcvs": r"(?:^|,)dcvs(?:-|$)",
    "c1dcvs": r"c1dcvs",
    "storage": r"sdhci|ufshc|ufs-phy",
    "entropy": r"qcom,(?:trng|prng)(?:-|$)",
    "audio-bus": r"qcom,(?:bam-v|slim-ngd)",
    "led-pwm": r"qcom,(?:pm8350c-pwm|pmk8550-pwm)",
    "boot-stats": r"qcom,(?:msm-imem-boot_stats|mpm2-sleep-counter)",
    "cpuss-stats": r"qcom,cpuss-sleep-stats-v4",
    "rpmh-stats": r"qcom,rpmh-stats-v4",
    "smp2p-sleepstate": r"qcom,smp2p-sleepstate",
    "display-gpu": r"kgsl|adreno(?![-_]smmu)|mdss|(?:^|,)sde(?:-|$)|(?:^|,)dsi(?:-|$)|(?:^|,)display(?:-|$)",
}

SOURCE_PATHS = {
    "gunyah": [
        "drivers/virt/gunyah/Kconfig", "drivers/virt/gunyah/Makefile",
        "drivers/virt/gunyah/rsc_mgr.c", "drivers/virt/gunyah/gh_rm_core.c",
        "drivers/virt/gunyah/gunyah.c", "drivers/virt/gunyah/rsc_mgr_rpc.c",
        "drivers/virt/gunyah/gunyah_qtvm.c", "drivers/virt/gunyah/gh_ctrl.c",
        "arch/arm64/gunyah/gunyah_hypercall.c", "include/linux/gunyah.h",
        "drivers/virt/gunyah/gh_msgq.c", "drivers/virt/gunyah/gh_dbl.c",
    ],
    "mem-buf": [
        "drivers/soc/qcom/mem_buf/Makefile", "drivers/soc/qcom/secure_buffer.c",
    ],
    "qrtr-gunyah": ["net/qrtr/gunyah.c", "net/qrtr/mhi.c", "net/qrtr/tun.c"],
    "iommu": [
        "drivers/iommu/arm/arm-smmu/arm-smmu.c",
        "drivers/iommu/arm/arm-smmu/arm-smmu-qcom.c",
        "drivers/iommu/qcom-iommu-util.c", "drivers/iommu/iommu-logger.c",
    ],
    "dcvs": ["drivers/soc/qcom/dcvs/Makefile", "drivers/soc/qcom/dcvs/dcvs.c",
             "drivers/soc/qcom/dcvs/dcvs_fp.c"],
    "c1dcvs": ["drivers/soc/qcom/dcvs/c1dcvs_scmi_v2.c"],
    "display-gpu": ["drivers/gpu/drm/msm/Makefile", "drivers/gpu/msm/Makefile"],
    "storage": ["drivers/mmc/host/sdhci-msm.c", "drivers/mmc/host/cqhci-core.c"],
    "entropy": ["drivers/crypto/qcom-rng.c"],
    "audio-bus": ["drivers/dma/qcom/bam_dma.c", "drivers/slimbus/qcom-ngd-ctrl.c",
                  "drivers/soc/qcom/pdr_interface.c"],
    "led-pwm": ["drivers/leds/rgb/leds-qcom-lpg.c"],
    "boot-stats": ["drivers/soc/qcom/boot_stats.c"],
    "cpuss-stats": ["drivers/soc/qcom/qcom_cpuss_sleep_stats_v4.c"],
    "rpmh-stats": ["drivers/soc/qcom/qcom_stats.c", "drivers/soc/qcom/qcom_rpmh_stats_v4.c"],
    "smp2p-sleepstate": ["drivers/soc/qcom/smp2p_sleepstate.c"],
}


def cstring(data, start, end):
    stop = data.find(b"\0", start, end)
    if stop < 0:
        raise ValueError("Unterminated FDT string")
    return data[start:stop], stop + 1


def fdt_nodes(tree):
    """Read compatible/status only from a compiled, merged FDT."""
    data = tree.read_bytes()
    if len(data) < 40:
        raise ValueError("Short FDT header")
    magic, total, offset, strings, _, _, _, _, string_size, struct_size = struct.unpack_from(
        ">10I", data)
    end, str_end = offset + struct_size, strings + string_size
    if magic != 0xd00dfeed or total > len(data) or end > total or str_end > total:
        raise ValueError("Invalid FDT bounds")
    if offset < 40 or strings < 40:
        raise ValueError("Invalid FDT offsets")
    nodes, stack = [], []
    while offset + 4 <= end:
        token, = struct.unpack_from(">I", data, offset)
        offset += 4
        if token == 1:
            _, offset = cstring(data, offset, end)
            offset = (offset + 3) & ~3
            node = {"parent": stack[-1] if stack else None, "props": {}}
            stack.append(len(nodes))
            nodes.append(node)
        elif token == 2:
            if not stack:
                raise ValueError("Invalid FDT depth")
            stack.pop()
        elif token == 3:
            if not stack or offset + 8 > end:
                raise ValueError("Invalid FDT property")
            size, idx = struct.unpack_from(">2I", data, offset)
            offset += 8
            if idx >= string_size or offset + size > end:
                raise ValueError("Invalid FDT property bounds")
            name, _ = cstring(data, strings + idx, str_end)
            if name in (b"compatible", b"status"):
                nodes[stack[-1]]["props"][name] = data[offset:offset + size]
            offset = (offset + size + 3) & ~3
        elif token == 9:
            if stack:
                raise ValueError("Unclosed FDT node")
            break
        elif token != 4:
            raise ValueError(f"Unexpected FDT token {token}")
    else:
        raise ValueError("Missing FDT end token")

    # Parents always precede their children in the structure block.
    active = []
    for node in nodes:
        props, parent = node["props"], node["parent"]
        enabled = props.get(b"status", b"okay\0").rstrip(b"\0") in (b"okay", b"ok")
        enabled = enabled and (parent is None or active[parent])
        active.append(enabled)
        for compat in props.get(b"compatible", b"").rstrip(b"\0").split(b"\0"):
            if compat:
                yield compat.decode("ascii", "replace"), enabled


def bindings(tree, variant):
    matches = {key: Counter() for key in GROUPS}
    for compat, active in fdt_nodes(tree):
        for group, pattern in GROUPS.items():
            if re.search(pattern, compat, re.I):
                matches[group][compat, active] += 1
    rows = []
    for group, counts in matches.items():
        for compat in sorted({name for name, _ in counts}):
            rows.append((variant, group, compat, counts[compat, True], counts[compat, False]))
        if not counts:
            rows.append((variant, group, "(not present)", 0, 0))
    return rows


def write_bindings(path, rows):
    with path.open("w") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(["variant", "family", "compatible", "enabled_nodes", "disabled_nodes"])
        writer.writerows(rows)


def audit_sources(ack, dist):
    paths = subprocess.check_output(["git", "-C", str(ack), "ls-tree", "-r",
                                     "--name-only", "HEAD", "drivers", "net",
                                     "arch/arm64/gunyah", "include/linux/gunyah.h"],
                                    text=True).splitlines()
    tracked = set(paths)
    with (dist / "boot-port-native-sources.tsv").open("w") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(["family", "source_path", "pristine_ack_path"])
        for group, refs in SOURCE_PATHS.items():
            for path in refs:
                writer.writerow([group, path, "present" if path in tracked else "not-present"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ack", type=Path)
    parser.add_argument("dist", type=Path)
    args = parser.parse_args()
    audit_sources(args.ack, args.dist)
