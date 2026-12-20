#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Report 6.18 module coverage against pinned LineageOS module lists."""
import argparse
import csv
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent

# These are candidates with similar roles, not verified replacements.
CANDIDATES = {
    "gcc_sun": ("gcc_sm8750",),
    "qnoc_sun": ("qnoc_sm8750",),
    "phy_qcom_ufs": ("phy_qcom_qmp_ufs",),
    "phy_qcom_ufs_qmp_v4_sun": ("phy_qcom_qmp_ufs",),
    "rpmh_regulator": ("qcom_rpmh_regulator", "qcom_rpmh_regulator_legacy"),
    "rproc_qcom_common": ("qcom_common",),
    # Only the verified v4 SoC sleep counters, not the downstream ioctl ABI.
    "qcom_stats": ("qcom_rpmh_stats_v4",),
}


def key(name):
    return Path(name).stem.replace("-", "_")


def catalog(path):
    names = {}
    for raw in path.read_text().splitlines():
        if not raw:
            continue
        module = Path(raw).with_suffix(".ko")
        if module.is_absolute() or ".." in module.parts:
            raise SystemExit(f"Invalid module path: {module}")
        name = key(module)
        if name in names and names[name] != str(module):
            raise SystemExit(f"Duplicate module name: {name}")
        names[name] = str(module)
    return names


def ordered_package(package):
    dependencies = {}
    with (package / "dependencies.tsv").open() as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            module = row["module"]
            path = Path(module)
            if path.is_absolute() or ".." in path.parts or not (package / path).is_file():
                raise SystemExit(f"Missing or invalid packaged module: {module}")
            if module in dependencies:
                raise SystemExit(f"Duplicate packaged path: {module}")
            dependencies[module] = [x for x in row["hard_dependencies"].split(",") if x]

    done, visiting, ordered = set(), set(), []

    def visit(path):
        if path in done:
            return
        if path in visiting:
            raise SystemExit(f"Dependency cycle at {path}")
        if path not in dependencies:
            raise SystemExit(f"Unpackaged module dependency: {path}")
        visiting.add(path)
        for dep in dependencies[path]:
            visit(dep)
        visiting.remove(path)
        done.add(path)
        ordered.append(path)

    for path in dependencies:
        visit(path)
    names = [key(p) for p in ordered]
    if len(names) != len(set(names)):
        raise SystemExit("Duplicate packaged module name")
    return ordered


def proc_modules(path):
    """Names actually loaded on a running ROM, not the source load list."""
    names = []
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        fields = line.split()
        if (len(fields) < 6 or not re.fullmatch(r"[A-Za-z0-9_-]+", fields[0])
                or not fields[1].isdigit() or not fields[2].isdigit()):
            raise SystemExit(f"Invalid /proc/modules row: {line!r}")
        names.append(fields[0] + ".ko")
    if not names:
        raise SystemExit("Empty /proc/modules capture")
    return list(dict.fromkeys(names))


def module_names(lines):
    return {key(raw.split("#", 1)[0].strip()) for raw in lines
            if raw.split("#", 1)[0].strip()}


def resolve(name, lookup):
    status, path = lookup(name)
    if status == "missing":
        for candidate in CANDIDATES.get(name, ()):
            candidate_status, candidate_path = lookup(candidate)
            if candidate_status != "missing":
                return "candidate-" + candidate_status, candidate_path
    return status, path


NATIVE_GUNYAH = (
    ("GUNYAH_HYPERCALLS", "gunyah_hypercall"),
    ("GUNYAH", "gunyah"),
    ("GUNYAH", "gunyah_rsc_mgr"),
    ("GUNYAH", "gunyah_vcpu"),
    ("GUNYAH_PLATFORM_HOOKS", "gunyah_platform_hooks"),
    ("GUNYAH_QCOM_PLATFORM", "gunyah_qcom"),
    ("GUNYAH_QCOM_TRUSTED_VM", "gunyah_qtvm"),
    ("GUNYAH_IRQFD", "gunyah_irqfd"),
    ("GUNYAH_IOEVENTFD", "gunyah_ioeventfd"),
)


def gunyah_native_report(out, dist, builtin, linked):
    """Inventory actual native providers, without substituting legacy GH modules."""
    config = dict(line.split("=", 1) for line in (out / ".config").read_text().splitlines()
                  if line.startswith("CONFIG_") and "=" in line)
    with (dist / "gunyah-native-provider.tsv").open("w") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(["config", "value", "native_module", "build_status", "ack_path"])
        for symbol, name in NATIVE_GUNYAH:
            if name in builtin:
                status, path = "built-in", builtin[name]
            elif name in linked:
                status, path = "module", linked[name]
            else:
                status, path = "not-found", ""
            writer.writerow(["CONFIG_" + symbol, config.get("CONFIG_" + symbol, "not-set"),
                             name + ".ko", status, path])


def priority_report(dist, observed, profiles, first_lookup, dlkm_lookup):
    """Rank the user's observed names by reference partition and build state.

    Membership is only source-list evidence: a module may cover another SoC,
    be optional or be unused on the actual hardware even when loaded.
    """
    order = ("first-stage", "system-dlkm", "vendor-dlkm", "recovery", "kunit")
    rows = []
    for name in sorted(module_names(observed)):
        memberships = [profile for profile in order if name in profiles[profile]]
        primary = memberships[0] if memberships else "unclassified"
        status, path = resolve(name, first_lookup if primary == "first-stage" else dlkm_lookup)
        if primary == "kunit":
            action = "test-only-reference"
        elif status.startswith("candidate-"):
            action = "validate-candidate-abi-and-binding"
        elif status == "missing":
            action = "missing-exact-name"
        elif status == "built-not-packaged":
            action = "include-in-first-stage-or-validate-placement"
        elif status == "built-in":
            action = "validate-runtime-built-in"
        else:
            action = "validate-runtime"
        if primary == "first-stage" and status == "built-not-packaged":
            rank = 0
        elif primary == "first-stage" and (status == "missing" or status.startswith("candidate-")):
            rank = 1
        elif status == "missing" or status.startswith("candidate-"):
            rank = 2 + order.index(primary) if primary in order else 7
        else:
            rank = 8
        if primary == "kunit":
            rank = 9
        rows.append((rank, name + ".ko", primary, ",".join(memberships), status, path, action))
    with (dist / "observed-port-priority.tsv").open("w") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(["priority", "observed_module", "reference_profile",
                         "all_reference_profiles", "status", "ack_path_or_candidate",
                         "next_action"])
        writer.writerows(sorted(rows))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("dist", type=Path)
    parser.add_argument("--active-modules", type=Path,
                        help="Optional /proc/modules captured from the running target ROM")
    args = parser.parse_args()
    builtin = catalog(args.out / "modules.builtin")
    linked = catalog(args.out / "modules.order")
    gunyah_native_report(args.out, args.dist, builtin, linked)
    package = args.dist / "storage-modules"
    ordered = ordered_package(package)
    packaged = {key(p): p for p in ordered}
    for name, path in packaged.items():
        if name not in linked:
            raise SystemExit(f"Packaged module absent from build: {path}")

    def lookup(name):
        if name in packaged:
            return "packaged", packaged[name]
        if name in builtin:
            return "built-in", builtin[name]
        if name in linked:
            return "built-not-packaged", linked[name]
        return "missing", ""

    def compare(lines, report, lookup):
        totals = {}
        with (args.dist / report).open("w") as table:
            writer = csv.writer(table, delimiter="\t", lineterminator="\n")
            writer.writerow(["lineage_module", "status", "ack_path_or_candidate"])
            for raw in lines:
                raw = raw.split("#", 1)[0].strip()
                if not raw:
                    continue
                name = key(raw)
                status, path = resolve(name, lookup)
                writer.writerow([raw, status, path])
                totals[status] = totals.get(status, 0) + 1
        return totals

    stage_dir = args.dist / "aosp-first-stage" / "lib/modules"
    # The storage-modules collector also holds late providers; only a
    # separately generated first-stage directory is an actual bundle.
    bundle_generated = stage_dir.is_dir()
    packaged = {key(p): p.name for p in stage_dir.glob("*.ko")} if bundle_generated else {}
    refs = lambda name: (HERE / name).read_text().splitlines()
    totals = compare(refs("lineage-first-stage.list"), "first-stage-coverage.tsv", lookup)
    def dlkm_lookup(name):
        if name in builtin:
            return "built-in", builtin[name]
        if name in linked:
            return "built", linked[name]
        return "missing", ""

    report_totals = {"first-stage": totals}
    observed = refs("lineage-dodge-observed.list")
    counts = compare(observed, "observed-rom-modules-coverage.tsv", dlkm_lookup)
    report_totals["observed-rom-modules"] = counts
    print("Observed ROM modules:", ", ".join(f"{k}={v}" for k,v in sorted(counts.items())))
    # Recovery modules are intentionally not assumed to be part of the
    # normal first-stage package. The list spans several supported SoCs.
    for profile in ("recovery", "system-dlkm", "vendor-dlkm"):
        counts = compare(refs(f"lineage-{profile}.list"), f"{profile}-coverage.tsv", dlkm_lookup)
        report_totals[profile] = counts
        print(profile + " coverage:", ", ".join(f"{k}={v}" for k,v in sorted(counts.items())))
    if args.active_modules:
        counts = compare(proc_modules(args.active_modules), "active-rom-modules-coverage.tsv",
                         dlkm_lookup)
        report_totals["active-rom-modules"] = counts
        print("Active ROM modules:", ", ".join(f"{k}={v}" for k,v in sorted(counts.items())))

    profiles = {profile: module_names(refs(f"lineage-{profile}.list"))
                for profile in ("first-stage", "system-dlkm", "vendor-dlkm", "recovery", "kunit")}
    priority_report(args.dist, observed, profiles, lookup, dlkm_lookup)

    blockers = json.loads((HERE / "boot-port-blockers.json").read_text())
    with (args.dist / "boot-port-blockers.tsv").open("w") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(["group", "reference_module", "status", "ack_path",
                         "reference_source", "remaining_prerequisite", "implementation_limit"])
        for group in blockers["groups"]:
            for module in group["modules"]:
                status, path = dlkm_lookup(key(module))
                writer.writerow([group["name"], module, status, path,
                                 group["reference"], group["prerequisite"],
                                 group.get("partial_modules", {}).get(module, "")])

    target = json.loads((HERE / "lineage-24-dodge.json").read_text())
    (args.dist / "rom-boot-readiness.json").write_text(json.dumps({
        "target": target["rom"],
        "kernel_release": (args.out / "include/config/kernel.release").read_text().strip(),
        "rom_binary_verified": False,
        "actual_boot_verified": False,
        "active_modules_provided": args.active_modules is not None,
        "first_stage_bundle_generated": bundle_generated,
        "reference_running_kernel": target["reference_running_kernel"],
        "observed_profile_module_count": sum(report_totals["observed-rom-modules"].values()),
        "coverage": report_totals,
        "limitations": [
            "Name and build availability do not establish 6.18 ABI or DT binding compatibility.",
            "Source lists include multiple SoCs and optional modules.",
            "The exact target ROM partitions and device boot are not tested."
        ],
    }, indent=2) + "\n")

    # A diagnostic list, not a vendor_boot modules.load: only ELF hard
    # dependencies are sorted here.  DT provider/probe order and missing
    # first-stage modules remain explicit bring-up work.
    (package / "modules.load.candidate").write_text(
        "".join(Path(path).name + "\n" for path in ordered))
    (args.dist / "first-stage-coverage.txt").write_text(
        "LineageOS first-stage reference covers several SoCs.\n"
        "Candidate names do not prove matching binding or behaviour.\n"
        "The dependency list is diagnostic only and is not flash-ready.\n"
        + "".join(f"{status}: {count}\n" for status, count in sorted(totals.items())))
    print("First-stage coverage:", ", ".join(f"{k}={v}" for k,v in sorted(totals.items())))


if __name__ == "__main__":
    main()
