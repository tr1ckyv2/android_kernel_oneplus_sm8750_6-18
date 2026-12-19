#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Report 6.18 module coverage against pinned LineageOS module lists."""
import argparse
import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent

# These are candidates with similar roles, not verified replacements.
CANDIDATES = {
    "gcc_sun": ("gcc_sm8750",),
    "qnoc_sun": ("qnoc_sm8750",),
    "phy_qcom_ufs": ("phy_qcom_qmp_ufs",),
    "phy_qcom_ufs_qmp_v4_sun": ("phy_qcom_qmp_ufs",),
    "rpmh_regulator": ("qcom_rpmh_regulator",),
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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("dist", type=Path)
    args = parser.parse_args()
    builtin = catalog(args.out / "modules.builtin")
    linked = catalog(args.out / "modules.order")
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

    def compare(reference, report, lookup):
        totals = {}
        with (args.dist / report).open("w") as table:
            writer = csv.writer(table, delimiter="\t", lineterminator="\n")
            writer.writerow(["lineage_module", "status", "ack_path_or_candidate"])
            for raw in (HERE / reference).read_text().splitlines():
                raw = raw.split("#", 1)[0].strip()
                if not raw:
                    continue
                name = key(raw)
                status, path = lookup(name)
                if status == "missing":
                    for candidate in CANDIDATES.get(name, ()):
                        candidate_status, candidate_path = lookup(candidate)
                        if candidate_status != "missing":
                            status, path = "candidate-" + candidate_status, candidate_path
                            break
                writer.writerow([raw, status, path])
                totals[status] = totals.get(status, 0) + 1
        return totals

    stage_dir = args.dist / "aosp-first-stage" / "lib/modules"
    if stage_dir.is_dir():
        packaged = {key(p): p.name for p in stage_dir.glob("*.ko")}
    totals = compare("lineage-first-stage.list", "first-stage-coverage.tsv", lookup)
    def dlkm_lookup(name):
        if name in builtin:
            return "built-in", builtin[name]
        if name in linked:
            return "built", linked[name]
        return "missing", ""

    for profile in ("system-dlkm", "vendor-dlkm"):
        counts = compare(f"lineage-{profile}.list", f"{profile}-coverage.tsv", dlkm_lookup)
        print(profile + " coverage:", ", ".join(f"{k}={v}" for k,v in sorted(counts.items())))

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
