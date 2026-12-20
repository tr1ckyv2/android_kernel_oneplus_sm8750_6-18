#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Collect AP boot suppliers and linked dependencies without modifying modules."""
import argparse
from pathlib import Path
import shutil
import subprocess

# Explicit DT suppliers, even if no ELF module imports their symbols.
FIRST_STAGE_ROOTS = (
    "cmd-db", "qcom_rpmh", "rpmhpd", "qcom-rpmh-regulator", "qcom-rpmh-regulator-legacy", "proxy-consumer", "clk-qcom",
    "clk-rpmh", "gcc-sm8750", "tcsrcc-sun", "icc-bcm-voter", "icc-rpmh",
    "qnoc-sm8750", "pinctrl-msm", "pinctrl-sun", "qcom-pdc", "arm_smmu",
    "qcom-scm", "qcom_tzmem", "qcom_ice", "phy-qcom-qmp-ufs", "ufs-qcom",
    "smem", "socinfo", "qrtr", "sg", "mdt_loader", "qcom_aoss", "llcc-qcom", "qcom-ipcc", "qcom_hwspinlock",
    "smp2p", "spmi-pmic-arb", "qcom-spmi-pmic", "pinctrl-spmi-gpio",
    "pinctrl-spmi-mpp",
    # CPU frequency/clock firmware and PMIC consumers.
    "qcom_cpucp", "scmi-core", "scmi-module", "scmi_transport_mailbox",
    "clk-scmi", "scmi-cpufreq", "nvmem_qfprom", "nvmem_qcom-spmi-sdam",
    "qcom_tsens", "qcom-spmi-temp-alarm", "qcom-pon",
    "qcom-reboot-reason", "qcom_scmi_vendor", "qcom_scmi_client",
    "iommu-logger", "qcom_iommu_util", "pmic-pon-log", "qcom_dma_heaps", "secure_buffer", "mem_buf", "mem_buf_dev", "mem_buf_msgq", "pm8941-pwrkey", "rtc-pm8xxx",
    # The pinned Lineage Sun list explicitly loads these AP clock suppliers
    # in the vendor ramdisk. Keep their same-build dependencies there too.
    "gpucc-sun", "dispcc-sun", "camcc-sun", "cambistmclkcc-sun",
    "videocc-sun", "evacc-sun",
    # Native SDHCI/CQHCI are listed by the reference ramdisk. Do not enable
    # the disabled SD slot in DT; the actual device boots from UFS.
    "sdhci-msm", "cqhci",
    # Buses and USB gadget diagnostics.
    "gpi", "i2c-qcom-geni", "spi-geni-qcom",
    "dwc3-qcom-legacy", "dwc3-qcom", "phy-qcom-m31-eusb2",
    # Stock vendor_boot first-stage Gunyah clients built in this port.
    "gh_dbl", "gh_msgq", "gh_rm_drv", "qrtr-gunyah",
    "phy-qcom-qmp-combo", "phy-qcom-qmp-usbc", "phy-qcom-eusb2-repeater",
)

LATE_ROOTS = (
    "clk-debug", "debugcc-sun",
    "qcom-rng", "cfg80211", "mac80211", "boot_stats",
    "qcom_cpuss_sleep_stats_v4", "qcom_rpmh_stats_v4", "smp2p_sleepstate", "gh_ctrl",
    "bam_dma", "slimbus", "slim-qcom-ngd-ctrl", "pdr_interface", "leds-qcom-lpg",
    "qcom_glink", "qcom_glink_smem", "qcom_smd",
    "qrtr-smd", "qrtr-mhi", "qrtr-tun", "mhi", "qcom_q6v5_pas", "qcom_q6v5", "qcom_common", "qcom_sysmon", "qmi_helpers", "c1dcvs_scmi_v2",
)
ROOTS = FIRST_STAGE_ROOTS + LATE_ROOTS


def canonical(name):
    return name.replace("-", "_")


def paths(file):
    for line in file.read_text().splitlines():
        if not line:
            continue
        path = Path(line).with_suffix(".ko")
        if path.is_absolute() or ".." in path.parts:
            raise SystemExit(f"Invalid module path {path}")
        yield path


def collect(out, dest, installed=None):
    built = {}
    for module in paths(out / "modules.order"):
        name = canonical(module.stem)
        if name in built and built[name] != module:
            raise SystemExit(f"Ambiguous module name {name}")
        built[name] = module
    builtin = {canonical(p.stem) for p in paths(out / "modules.builtin")}

    def source(module):
        if installed is None:
            return out / module
        return installed / "kernel" / module

    dependencies = {}
    queue = list(map(canonical, ROOTS))
    for name in queue:
        if name in dependencies or name in builtin:
            continue
        module = built.get(name)
        if module is None or not source(module).is_file():
            raise SystemExit(f"Missing boot provider module {name}")
        raw = subprocess.check_output(["modinfo", "-F", "depends", source(module)],
                                      text=True).strip()
        deps = [canonical(x) for x in raw.split(",") if x]
        deps = [x for x in deps if x not in builtin]
        dependencies[name] = deps
        queue.extend(deps)

    dest.mkdir(parents=True, exist_ok=True)
    with (dest / "dependencies.tsv").open("w") as report:
        print("module", "hard_dependencies", sep="\t", file=report)
        for name, deps in sorted(dependencies.items()):
            module = built[name]
            target = dest / module
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source(module), target)
            print(module, ",".join(str(built[d]) for d in deps), sep="\t", file=report)
    with (dest / "first-stage-roots.tsv").open("w") as report:
        print("name", "status", "module", sep="\t", file=report)
        for root in FIRST_STAGE_ROOTS:
            name = canonical(root)
            print(root, "built-in" if name in builtin else "module",
                  "" if name in builtin else built[name], sep="\t", file=report)
    print(f"Collected {len(dependencies)} linked boot modules including dependencies")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--installed", type=Path,
                        help="Kbuild modules_install release directory (signed/stripped)")
    args = parser.parse_args()
    collect(args.out.resolve(), args.dest, args.installed)
