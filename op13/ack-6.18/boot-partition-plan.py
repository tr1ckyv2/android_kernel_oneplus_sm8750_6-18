#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Report candidate module placement and cross-partition hard dependencies.

The lists are source references, not the actual target ROM partition contents.
No mount, flashing, module loading or image generation takes place here.
"""
import argparse
import csv
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROFILES = ("first-stage", "system-dlkm", "vendor-dlkm", "recovery")


def key(name):
    return Path(name).stem.replace("-", "_")


def references(path):
    return list(dict.fromkeys(line.split("#", 1)[0].strip()
                              for line in path.read_text().splitlines()
                              if line.split("#", 1)[0].strip()))


def prepare(dist, out, refs=HERE):
    with (dist / "aosp-all-modules.tsv").open() as stream:
        manifest = list(csv.DictReader(stream, delimiter="\t"))
    installed = {key(row["module"]): row for row in manifest}
    by_path = {row["installed_path"]: row for row in manifest}
    if len(installed) != len(manifest) or len(by_path) != len(manifest):
        raise SystemExit("Ambiguous all-module manifest")
    builtin = {key(raw) for raw in references(out / "modules.builtin")}
    stage = {key(path) for path in (dist / "aosp-first-stage/lib/modules").glob("*.ko")}
    planned = {p: references(refs / f"lineage-{p}.list") for p in PROFILES}
    names = {p: {key(name) for name in modules} for p, modules in planned.items()}
    # The actual first-stage bundle, not the multidevice reference list.
    available = {"first-stage": stage}
    available.update({p: names[p] & installed.keys() for p in PROFILES[1:]})
    rows = []
    counts = {}
    for profile in PROFILES:
        totals = {}
        for module in planned[profile]:
            name = key(module)
            row = installed.get(name)
            cross = set()
            if name in builtin:
                status = "built-in"
            elif not row:
                status = "missing-exact-name"
            elif profile == "first-stage" and name not in stage:
                status = "not-in-first-stage"
            else:
                status = "candidate"
                for dep in row["hard_dependencies"].split(","):
                    if not dep:
                        continue
                    if dep not in by_path:
                        raise SystemExit(f"Unknown hard dependency: {dep}")
                    dep_name = key(by_path[dep]["module"])
                    if dep_name not in available[profile]:
                        targets = [p for p in PROFILES if dep_name in available[p]]
                        cross.add(f"{dep_name}={','.join(targets) or 'unassigned'}")
                if cross:
                    status = "candidate-cross-partition-deps"
            overlap = sorted(p for p in PROFILES if p != profile and name in names[p])
            rows.append([profile, module, status, row["installed_path"] if row else "",
                         row["sha256"] if row else "", ";".join(sorted(cross)), ",".join(overlap)])
            totals[status] = totals.get(status, 0) + 1
        counts[profile] = totals
    with (dist / "boot-partition-plan.tsv").open("w") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(["profile", "reference_module", "status", "installed_path",
                         "sha256", "cross_partition_hard_dependencies", "also_referenced_by"])
        writer.writerows(rows)
    (dist / "boot-partition-plan.json").write_text(json.dumps({
        "flash_ready": False,
        "runtime_verified": False,
        "rom_partition_contents_verified": False,
        "installed_modules": len(manifest),
        "candidate_coverage": counts,
        "limitations": [
            "Source references include other SoCs and recovery modes.",
            "Exact names and signer metadata do not prove ABI or signature validity.",
            "Soft dependencies, firmware, SELinux, DT probe order and real partition layout require device-specific validation.",
            "Do not use this report as a modules.load file or flashable partition."
        ],
    }, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("dist", type=Path)
    args = parser.parse_args()
    prepare(args.dist, args.out)
