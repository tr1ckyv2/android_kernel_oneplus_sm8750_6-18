#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Collect the storage providers and their hard module dependencies for bring-up."""
from pathlib import Path
import shutil
import subprocess
import sys

# DT suppliers are not necessarily referenced by exported symbols.
ROOTS = (
    "cmd-db", "qcom_rpmh", "rpmhpd", "qcom-rpmh-regulator", "clk-qcom",
    "clk-rpmh", "gcc-sm8750", "tcsrcc-sun", "gpucc-sun", "dispcc-sun",
    "camcc-sun", "cambistmclkcc-sun", "videocc-sun", "evacc-sun",
    "clk-debug", "debugcc-sun", "icc-bcm-voter", "icc-rpmh",
    "qnoc-sm8750", "pinctrl-msm", "pinctrl-sun",     "qcom-pdc", "arm_smmu",
    "qcom-scm", "qcom_tzmem", "qcom_ice", "phy-qcom-qmp-ufs", "ufs-qcom",
    # First-stage boot providers present in the SM8750 vendor ramdisk
    "smem", "qcom_aoss", "llcc-qcom", "qcom-ipcc", "qcom_hwspinlock",
    "smp2p", "spmi-pmic-arb", "qcom-spmi-pmic", "pinctrl-spmi-gpio",
    "pinctrl-spmi-mpp",
    # USB gadget and PHYs so recovery can start adbd for diagnostics
    "dwc3-qcom-legacy", "dwc3-qcom", "phy-qcom-m31-eusb2",
    "phy-qcom-qmp-combo", "phy-qcom-qmp-usbc", "phy-qcom-eusb2-repeater",
)


def canonical(name):
    return name.replace("-", "_")


def collect(out, dest):
    built = {}
    for line in (out / "modules.order").read_text().splitlines():
        module = Path(line).with_suffix(".ko")
        if module.is_absolute() or ".." in module.parts:
            raise SystemExit(f"Invalid module path {module}")
        key = canonical(module.stem)
        if key in built and built[key] != module:
            raise SystemExit(f"Ambiguous module name {key}")
        built[key] = module

    dependencies = {}
    queue = list(map(canonical, ROOTS))
    for key in queue:
        if key in dependencies:
            continue
        module = built.get(key)
        if module is None or not (out / module).is_file():
            raise SystemExit(f"Missing storage module {key}")
        raw = subprocess.check_output(["modinfo", "-F", "depends", out / module],
                                      text=True).strip()
        deps = [canonical(name) for name in raw.split(",") if name]
        dependencies[key] = deps
        queue.extend(deps)

    # Keep original .ko files unchanged, including any signatures.
    dest.mkdir(parents=True, exist_ok=True)
    with (dest / "dependencies.tsv").open("w") as report:
        print("module", "hard_dependencies", sep="\t", file=report)
        for key, deps in sorted(dependencies.items()):
            module = built[key]
            target = dest / module
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(out / module, target)
            print(module, ",".join(str(built[d]) for d in deps), sep="\t", file=report)
    print(f"Collected {len(dependencies)} linked storage modules including dependencies")


if __name__ == "__main__":
    collect(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
