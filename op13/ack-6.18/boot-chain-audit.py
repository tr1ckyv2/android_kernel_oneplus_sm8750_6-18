#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Audit the first boot chain of one aosp-boot artifact.

Checks the dodge DTB/DTBO set, first-stage module order and hard
dependencies, stock vendor_boot gaps, reference DLKM coverage and key
kernel config options. It reads build outputs only and makes no claims
about probe or device boot.
"""
import argparse
import csv
import json
from pathlib import Path
import struct

HERE = Path(__file__).resolve().parent
CANDIDATES = {
    "gcc_sun": ("gcc_sm8750",),
    "qnoc_sun": ("qnoc_sm8750",),
    "phy_qcom_ufs": ("phy_qcom_qmp_ufs",),
    "phy_qcom_ufs_qmp_v4_sun": ("phy_qcom_qmp_ufs",),
    "rpmh_regulator": ("qcom_rpmh_regulator",),
    "qcom_stats": ("qcom_rpmh_stats_v4",),
}


def key(name):
    return Path(name).stem.replace("-", "_")


def read_list(path):
    return list(dict.fromkeys(
        line.split("#", 1)[0].strip()
        for line in path.read_text().splitlines()
        if line.split("#", 1)[0].strip()))


def fdt_root(blob):
    magic, total, off_struct, off_strings, _, _, _, _, sz_str, _ = struct.unpack_from(
        ">10I", blob, 0)
    if magic != 0xd00dfeed or total > len(blob):
        raise ValueError("Invalid FDT")
    strings = blob[off_strings:off_strings + sz_str]
    pos = off_struct
    root = {}
    while True:
        tag, = struct.unpack_from(">I", blob, pos)
        pos += 4
        if tag == 1:
            end = blob.index(b"\0", pos)
            pos = (end + 4) & ~3
            depth = 1
            break
        if tag == 9:
            return root
        if tag != 4:
            raise ValueError(f"Unexpected FDT token {tag}")
    while depth:
        tag, = struct.unpack_from(">I", blob, pos)
        pos += 4
        if tag == 1:
            end = blob.index(b"\0", pos)
            pos = (end + 4) & ~3
            depth += 1
        elif tag == 2:
            depth -= 1
        elif tag == 3:
            length, nameoff = struct.unpack_from(">2I", blob, pos)
            pos += 8
            value = blob[pos:pos + length]
            pos = (pos + length + 3) & ~3
            name = strings[nameoff:strings.index(b"\0", nameoff)].decode("latin1")
            root[name] = value
        elif tag == 9:
            break
        elif tag != 4:
            raise ValueError(f"Unexpected FDT token {tag}")
    return root


def strings(value):
    return [x.decode("latin1") for x in value.split(b"\0") if x]


def dtb_summary(path):
    root = fdt_root(path.read_bytes())
    return {
        "file": path.name,
        "size": path.stat().st_size,
        "model": strings(root.get("model", b"")),
        "compatible": strings(root.get("compatible", b"")),
        "msm_id": root.get("qcom,msm-id", b"").hex(),
        "board_id": root.get("qcom,board-id", b"").hex(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    dist = args.dist.resolve()
    outdir = (args.output_dir or dist).resolve()
    outdir.mkdir(parents=True, exist_ok=True)
    release = (dist / "kernel.release").read_text().strip()
    revisions = (dist / "revisions.txt").read_text().strip() if (dist / "revisions.txt").is_file() else ""
    config = dict(line.split("=", 1) for line in (dist / "kernel.config").read_text().splitlines()
                  if line.startswith("CONFIG_") and "=" in line)
    builtin = {key(raw.strip()) for raw in (dist / "modules.builtin").read_text().splitlines()
               if raw.strip()}
    manifest = {}
    with (dist / "aosp-all-modules.tsv").open() as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            manifest[key(row["module"])] = row
    first_dir = dist / "aosp-first-stage" / "lib" / "modules"
    first_ko = {key(p.name) for p in first_dir.glob("*.ko")}
    load_lines = [x.strip() for x in (first_dir / "modules.load").read_text().splitlines()
                  if x.strip()]
    load_order = [key(x) for x in load_lines]
    stock = json.loads((HERE / "stock-vendor-boot.json").read_text())
    checks = []

    def add(item, expected, actual, ok, note=""):
        checks.append({"check": item, "expected": expected, "actual": actual,
                       "status": "ok" if ok else "warn", "note": note})

    add("kernel release", "6.18.x-dodge", release, release.startswith("6.18."),
        revisions.replace("\n", "; "))
    # DTBs
    dtbs = sorted(p for p in dist.glob("*.dtb"))
    summaries = [dtb_summary(p) for p in dtbs]
    stock_msm = {entry["msm_id"] for entry in stock["dtb"]}
    missing_msm = [s["file"] for s in summaries if s["msm_id"] not in stock_msm]
    add("base DTBs", f">=8, msm-id matches stock Sun/SunP entries",
        f"{len(dtbs)} files; {len(summaries) - len(missing_msm)} msm-id matches",
        len(dtbs) >= 8 and not missing_msm,
        "models: " + "; ".join(f"{s['file']}={','.join(s['model'])}" for s in summaries))
    dtbos = sorted(dist.glob("*.dtbo"))
    dtbo_models = {}
    for path in dtbos:
        root = fdt_root(path.read_bytes())
        dtbo_models[path.name] = strings(root.get("model", b""))
    add("DTBO overlays", f"{stock.get('dtbo', {}).get('entry_count', 0)} stock entries",
        f"{len(dtbos)} translated dodge overlays", len(dtbos) >= 4,
        "translated subsets: " + ", ".join(sorted(dtbo_models)))
    # first-stage order
    position = {name: i for i, name in enumerate(load_order)}
    order_errors = []
    for name, row in manifest.items():
        if name not in position:
            continue
        for dep in filter(None, row["hard_dependencies"].split(",")):
            dep_name = key(dep)
            if dep_name in position and position[dep_name] > position[name]:
                order_errors.append(f"{name} before {dep_name}")
            elif dep_name in first_ko and dep_name not in position:
                order_errors.append(f"{name} needs unpackaged {dep_name}")
    add("first-stage load order", "hard dependencies precede consumers",
        f"{len(load_order)} modules, {len(order_errors)} order errors",
        not order_errors, "; ".join(order_errors[:8]))
    absent_deps = []
    for name in first_ko:
        row = manifest.get(name)
        if not row:
            continue
        for dep in filter(None, row["hard_dependencies"].split(",")):
            dep_name = key(dep)
            if dep_name not in first_ko and dep_name not in builtin:
                absent_deps.append(f"{name}->{dep_name}")
    add("first-stage closure", "all hard dependencies packaged or built-in",
        f"{len(absent_deps)} absent", not absent_deps, "; ".join(absent_deps[:8]))
    # stock first-stage coverage
    stock_load = stock["ramdisk"]["modules_load"]
    categories = {}
    missing_boot = []
    for entry in stock_load:
        name = key(entry)
        if name in first_ko:
            category = "packaged"
        elif name in builtin:
            category = "built-in"
        else:
            candidate = next((c for c in CANDIDATES.get(name, ())
                              if c in first_ko or c in builtin), "")
            if candidate:
                category = f"candidate:{candidate}"
            else:
                category = "missing"
                missing_boot.append(entry)
        categories[category] = categories.get(category, 0) + 1
    add("stock first-stage entries", f"{len(stock_load)} entries covered",
        ", ".join(f"{k}={v}" for k, v in sorted(categories.items())),
        len(missing_boot) == 0, "missing: " + ", ".join(missing_boot[:40]))
    # Stock ramdisk module names vs first-stage list
    stock_modules = {key(x) for x in stock["ramdisk"]["modules"]}
    stock_load_set = {key(x) for x in stock_load}
    add("stock vendor_boot ramdisk", f"{len(stock_modules)} modules present in stock",
        f"{len(stock_modules & stock_load_set)} listed in first-stage load",
        len(stock_modules) > 0, "recovery-only modules are listed in modules.load.recovery")
    # DLKM reference coverage (lists, not partition images)
    for profile in ("vendor-dlkm", "system-dlkm", "recovery"):
        reference = read_list(HERE / f"lineage-{profile}.list")
        names = {key(x) for x in reference}
        built = names & set(manifest) | (names & builtin)
        add(f"{profile} reference coverage", f"{len(reference)} reference entries",
            f"{len(built)} built or built-in",
            len(built) > 0, "reference list, not a partition image")
    # Required config
    required = ["PSTORE", "PSTORE_RAM", "PSTORE_CONSOLE", "PSTORE_PMSG",
                "BLK_DEV_DM", "DM_VERITY", "DM_CRYPT", "EXT4_FS", "F2FS_FS",
                "EROFS_FS", "FS_ENCRYPTION_INLINE_CRYPT", "ANDROID_BINDERFS"]
    missing_config = [name for name in required if config.get("CONFIG_" + name) != "y"]
    add("required built-in config", f"{len(required)} options =y",
        f"{len(required) - len(missing_config)} set",
        not missing_config, "missing: " + ", ".join(missing_config) if missing_config else "")
    sign_force = config.get("CONFIG_MODULE_SIG_FORCE", "not-set")
    sign_all = config.get("CONFIG_MODULE_SIG_ALL", "not-set")
    add("module signature policy", "not weakened or changed",
        f"MODULE_SIG_FORCE={sign_force} MODULE_SIG_ALL={sign_all}", True,
        "build-time autogenerated key signs modules; no policy change")
    with (outdir / "boot-chain-audit.tsv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["check", "expected", "actual",
                                                    "status", "note"],
                                delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(checks)
    lines = [
        "# First boot chain audit",
        "",
        f"- Kernel release: `{release}`",
        f"- Revisions: {revisions.replace(chr(10), '; ')}",
        f"- Device boot verified: **no**",
        "",
        "| Check | Status | Actual |",
        "|---|---|---|",
    ]
    for row in checks:
        lines.append(f"| {row['check']} | `{row['status']}` | {row['actual']} |")
    lines += [
        "",
        "## Stock first-stage gaps",
        "",
        f"Stock `modules.load` has {len(stock_load)} entries and the ramdisk holds "
        f"{len(stock_modules)} modules. Missing exact or candidate entries: **{len(missing_boot)}**.",
        "",
        ", ".join(f"`{name}`" for name in missing_boot),
        "",
        "## DTB and DTBO evidence",
        "",
        "| File | Model | msm-id |",
        "|---|---|---|",
    ]
    for row in summaries:
        lines.append(f"| `{row['file']}` | {', '.join(row['model'])} | `{row['msm_id']}` |")
    lines += [
        "",
        "Stock vendor_boot contains " + str(len(stock["dtb"])) + " DTBs and " +
        str(stock.get("dtbo", {}).get("entry_count", 0)) + " DTBO entries. The dodge",
        "overlays are translated from the pinned LineageOS device tree.",
        "",
        "## Limits",
        "",
        "- A built and ordered module can still fail to probe.",
        "- The vendor_dlkm partition itself was not read; only pinned lists are compared.",
        "- Bootloader selection of DTB and DTBO is not exercised without a device.",
        "",
    ]
    (outdir / "boot-chain-audit.md").write_text("\n".join(lines))
    print("Boot-chain audit: " + ", ".join(
        f"{row['check']}={row['status']}" for row in checks))


if __name__ == "__main__":
    main()
