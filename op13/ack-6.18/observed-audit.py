#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Audit the observed LineageOS 24 module list against one ACK 6.18 build.

Every observed line gets an evidence-based status from the same-build
artifact: kernel.config, modules.builtin, modules.order, modinfo metadata
in aosp-all-modules.tsv and the packaged module directories. Reference
partition lists are source evidence only. No device probing is claimed.
"""
import argparse
import csv
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent

# Renames that need ABI/binding validation, not name-only equivalence claims.
CANDIDATES = {
    "gcc_sun": ("gcc_sm8750",),
    "qnoc_sun": ("qnoc_sm8750",),
    "phy_qcom_ufs": ("phy_qcom_qmp_ufs",),
    "phy_qcom_ufs_qmp_v4_sun": ("phy_qcom_qmp_ufs",),
    "rpmh_regulator": ("qcom_rpmh_regulator", "qcom_rpmh_regulator_legacy"),
    "rproc_qcom_common": ("qcom_common",),
    "qcom_stats": ("qcom_rpmh_stats_v4",),
}

# Stock first-stage providers that must work before super/data can mount.
BOOT_REASONS = {
    "arm_smmu": "IOMMU for storage and DMA (SMMU)",
    "qcom_scm": "SCM firmware calls (ICE, memory assignment, power)",
    "qcom_ice": "UFS inline crypto engine",
    "ufs_qcom": "UFS host controller for super and userdata",
    "phy_qcom_ufs": "UFS PHY (candidate phy-qcom-qmp-ufs)",
    "phy_qcom_ufs_qmp_v4_sun": "UFS PHY (candidate phy-qcom-qmp-ufs)",
    "ufshcd_crypto_qti": "UFS ICE glue (ACK SCSI_UFS_CRYPTO is built-in)",
    "qcom_pdc": "GIC PDC wake/interrupt controller",
    "pinctrl_msm": "Qualcomm pinctrl core",
    "pinctrl_sun": "Sun TLMM pinctrl",
    "pinctrl_spmi_gpio": "SPMI PMIC GPIO",
    "pinctrl_spmi_mpp": "SPMI PMIC MPP",
    "cmd_db": "RPMh command database",
    "qcom_rpmh": "RPMh resource controller",
    "rpmh_regulator": "RPMh regulators (mapped qcom-rpmh-regulator + legacy)",
    "spmi_pmic_arb": "PMIC arbiter",
    "qcom_spmi_pmic": "PMIC MFD",
    "clk_qcom": "Qualcomm clock framework",
    "clk_rpmh": "RPMh clocks",
    "gcc_sun": "Sun GCC clocks (candidate gcc-sm8750)",
    "tcsrcc_sun": "Sun TCSR clocks",
    "icc_bcm_voter": "Interconnect BCM voter",
    "icc_rpmh": "RPMh interconnect provider",
    "qnoc_sun": "Sun AP interconnect (candidate qnoc-sm8750)",
    "smem": "Shared memory for SoC identity and command DB",
    "socinfo": "SoC identity",
    "llcc_qcom": "Last-level cache controller",
    "qcom_ipcc": "IPCC mailbox",
    "qcom_aoss": "AOSS/QMP communication",
    "qcom_hwspinlock": "Hardware spinlocks",
    "qcom_cpucp": "CPUCP processor and SCMI mailbox",
    "qcom_scmi_vendor": "Qualcomm SCMI vendor protocol",
    "qcom_scmi_client": "Qualcomm SCMI vendor client",
    "qcom_tsens": "Thermal sensors",
    "mdt_loader": "Firmware image loader used by CPUCP",
    "sec:secure-buffer": "Secure buffer VM permission helper (first-stage reference)",
}

PROFILES = ("first-stage", "recovery", "system-dlkm", "vendor-dlkm", "kunit")


def key(name):
    return Path(name).stem.replace("-", "_")


def read_list(path):
    return list(dict.fromkeys(
        line.split("#", 1)[0].strip()
        for line in path.read_text().splitlines()
        if line.split("#", 1)[0].strip()))


def config_values(path):
    values = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        match = re.match(r"^CONFIG_(\w+)=(.+)$", line)
        if match:
            values[match.group(1)] = match.group(2)
            continue
        match = re.match(r"^# CONFIG_(\w+) is not set$", line)
        if match:
            values[match.group(1)] = "not-set"
    return values


def kbuild_config_map(ack, objects_list):
    mapping = {}
    if objects_list.is_file():
        for line in objects_list.read_text().splitlines():
            fields = line.split()
            if len(fields) == 2 and fields[0].isupper():
                mapping.setdefault(key(fields[1]), fields[0])
                mapping.setdefault(key(Path(fields[1]).name), fields[0])
    if ack and (ack / "drivers").is_dir():
        pattern = re.compile(r"obj-\$\(CONFIG_(\w+)\)\s*[:+]?=\s*(.*)")
        for makefile in ack.rglob("Makefile"):
            try:
                text = makefile.read_text(errors="replace")
            except OSError:
                continue
            for line in text.splitlines():
                match = pattern.match(line.strip())
                if not match:
                    continue
                symbol, rest = match.groups()
                for token in rest.split():
                    if token.endswith(".o") and "/" not in token:
                        mapping.setdefault(key(token), symbol)
    return mapping


def package_names(directory, recursive):
    if not directory.is_dir():
        return {}
    files = directory.rglob("*.ko") if recursive else directory.glob("*.ko")
    return {key(path.name): path for path in files if path.is_file()}


def load_lsmod(path):
    rows = {}
    for line in path.read_text().splitlines():
        fields = line.split()
        if len(fields) < 4 or not fields[1].isdigit():
            continue
        name = fields[0]
        used_by = []
        if len(fields) >= 6 and fields[2] != "0":
            used_by = [x for x in fields[3].split(",") if x]
        rows[name] = {"size": int(fields[1]), "refcount": int(fields[2]),
                      "used_by": used_by}
    return rows


def build_rows(dist, observed, ack, lsmod):
    config = config_values(dist / "kernel.config")
    release = (dist / "kernel.release").read_text().strip() if (dist / "kernel.release").is_file() else ""
    builtin = {}
    for raw in (dist / "modules.builtin").read_text().splitlines():
        if raw.strip():
            path = raw.strip()
            builtin.setdefault(key(path), path)
    order = {}
    for raw in (dist / "modules.order").read_text().splitlines():
        if raw.strip():
            path = raw.strip()
            if path.endswith(".o"):
                path = path[:-2] + ".ko"
            order.setdefault(key(path), path)
    manifest = {}
    with (dist / "aosp-all-modules.tsv").open() as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            manifest[key(row["module"])] = row
    first_stage = package_names(dist / "aosp-first-stage" / "lib" / "modules", False)
    storage = package_names(dist / "storage-modules", True)
    config_map = kbuild_config_map(ack, dist / "objects.list")
    blocks = json.loads((HERE / "boot-port-blockers.json").read_text())
    partial = {}
    for group in blocks["groups"]:
        for module, note in group.get("partial_modules", {}).items():
            partial[key(module)] = note
    profiles = {profile: {key(x) for x in read_list(HERE / f"lineage-{profile}.list")}
                for profile in PROFILES}
    stock = None
    stock_path = HERE / "stock-vendor-boot.json"
    if stock_path.is_file():
        stock = json.loads(stock_path.read_text())

    def placement(name):
        in_first = name in first_stage
        in_storage = name in storage
        if in_first and in_storage:
            return "aosp-first-stage+storage-modules"
        if in_first:
            return "aosp-first-stage"
        if in_storage:
            return "storage-modules"
        return ""

    def info_for(name):
        row = manifest.get(name)
        builtin_path = builtin.get(name, "")
        order_path = order.get(name, "")
        package_placement = placement(name)
        if builtin_path:
            build_status = "built-in"
        elif order_path and row:
            build_status = "built-and-packaged" if package_placement else "built-not-packaged"
        elif not order_path and not row and not builtin_path:
            build_status = "missing"
        else:
            build_status = "built-unverified" if not row else "built-and-packaged"
        status = build_status
        if name in partial and build_status in ("built-and-packaged", "built-in"):
            status = "partial"
        symbol = config_map.get(name, "")
        return {
            "status": status,
            "build_status": build_status,
            "kept_in_first_stage_reference": "yes" if name in profiles["first-stage"] else "no",
            "placed_in": package_placement,
            "evidence_path": builtin_path or (row["installed_path"] if row else order_path),
            "config_symbol": "CONFIG_" + symbol if symbol else "",
            "config_value": config.get(symbol, "unknown") if symbol else "unknown",
            "manifest_sha256": row["sha256"][:16] if row else "",
            "vermagic": row["vermagic"] if row else "",
            "vermagic_matches_release": ("yes" if release and row and
                                         row["vermagic"].split()[0] == release else
                                         ("n/a" if not row else "no")),
            "signer": row["signer"] if row else "",
            "hard_dependencies": row["hard_dependencies"] if row else "",
        }

    rows = []
    for raw in observed:
        name = key(raw)
        info = info_for(name)
        candidate_of = ""
        if info["build_status"] == "missing":
            for candidate in CANDIDATES.get(name, ()):
                candidate_info = info_for(candidate)
                if candidate_info["build_status"] != "missing":
                    info = candidate_info
                    info["status"] = "renamed-candidate"
                    info["build_status"] = "renamed-candidate"
                    candidate_of = candidate
                    break
        memberships = [profile for profile in PROFILES if name in profiles[profile]]
        if stock:
            stock_load = {key(x) for x in stock["ramdisk"]["modules_load"]}
            stock_recovery = {key(x) for x in stock["ramdisk"]["modules_load_recovery"]}
            stock_ramdisk = {key(x) for x in stock["ramdisk"]["modules"]}
            members = []
            if name in stock_load:
                members.append("first-stage")
            if name in stock_recovery:
                members.append("recovery")
            if name in stock_ramdisk and name not in stock_load and name not in stock_recovery:
                members.append("ramdisk-only")
            stock_member = ",".join(members) if members else "not-in-vendor_boot"
        else:
            stock_member = ""
        reason_key = name
        reason = BOOT_REASONS.get(reason_key, "")
        if not reason and candidate_of:
            reason = BOOT_REASONS.get(candidate_of, "")
        if not reason and name == "secure_buffer":
            reason = BOOT_REASONS["sec:secure-buffer"]
        rows.append({
            "observed_module": raw,
            "canonical": name,
            "status": info["status"],
            "build_status": info["build_status"],
            "candidate_for": candidate_of,
            "reference_profiles": ",".join(memberships) or "unclassified",
            "stock_vendor_boot": stock_member,
            "boot_essential": "yes" if reason else "no",
            "boot_reason": reason,
            "placed_in": info["placed_in"],
            "evidence_path": info["evidence_path"],
            "config_symbol": info["config_symbol"],
            "config_value": info["config_value"],
            "manifest_sha256": info["manifest_sha256"],
            "vermagic": info["vermagic"],
            "vermagic_matches_release": info["vermagic_matches_release"],
            "signer": info["signer"],
            "hard_dependencies": info["hard_dependencies"],
            "partial_note": partial.get(name, ""),
        })
    if lsmod:
        for row in rows:
            usage = lsmod.get(Path(row["observed_module"]).stem)
            row["lsmod_refcount"] = str(usage["refcount"]) if usage else ""
            row["lsmod_used_by"] = ",".join(usage["used_by"]) if usage else ""
    return rows, config, release, stock


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path, help="aosp-boot dist directory")
    parser.add_argument("--ack", type=Path, help="staged ACK tree for Kbuild config lookup")
    parser.add_argument("--observed", type=Path, default=HERE / "lineage-dodge-observed.list")
    parser.add_argument("--lsmod", type=Path, help="optional /proc/modules capture")
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    dist = args.dist.resolve()
    outdir = (args.output_dir or dist).resolve()
    outdir.mkdir(parents=True, exist_ok=True)
    observed = read_list(args.observed)
    lsmod = load_lsmod(args.lsmod) if args.lsmod else None
    rows, config, release, stock = build_rows(dist, observed, args.ack, lsmod)
    counts = {}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    placement = {}
    for row in rows:
        placed = row["placed_in"] or "not-packaged"
        placement[placed] = placement.get(placed, 0) + 1
    boot_gaps = [row for row in rows
                 if row["boot_essential"] == "yes"
                 and row["status"] not in ("built-and-packaged", "built-in")]
    boot_ok = [row for row in rows if row["boot_essential"] == "yes"
               and row["status"] in ("built-and-packaged", "built-in")]
    columns = list(rows[0].keys()) if rows else []
    with (outdir / "observed-module-audit.tsv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, delimiter="\t",
                                lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    summary = {
        "kernel_release": release,
        "observed_list": args.observed.name,
        "observed_count": len(rows),
        "status_counts": counts,
        "placement_counts": placement,
        "boot_essential_yes": sum(1 for r in rows if r["boot_essential"] == "yes"),
        "boot_essential_met_or_better": len(boot_ok),
        "boot_essential_gaps": len(boot_gaps),
        "renamed_candidates": [
            {"observed": r["observed_module"], "candidate": r["candidate_for"],
             "placed_in": r["placed_in"], "vermagic_matches_release": r["vermagic_matches_release"]}
            for r in rows if r["status"] == "renamed-candidate"],
        "stock_vendor_boot_evidence": bool(stock),
        "stock_vendor_boot_module_count": stock["ramdisk"]["module_count"] if stock else None,
        "stock_vendor_boot_first_stage_count": len(stock["ramdisk"]["modules_load"]) if stock else None,
        "stock_vendor_boot_dtb_count": len(stock["dtb"]) if stock else None,
        "stock_vendor_boot_dtbo_count": stock.get("dtbo", {}).get("entry_count") if stock else None,
        "device_probe_verified": False,
        "lineageos_24_boot_verified": False,
        "limitations": [
            "Same-build metadata proves compile and package state only, not probe or runtime behavior.",
            "Reference partitions are LineageOS module lists; the real vendor_dlkm image was not read.",
            "Name-only matches do not prove ABI or device-tree binding compatibility.",
            "The observed list comes from the working 6.6 reference kernel.",
        ],
    }
    (outdir / "observed-module-audit.json").write_text(
        json.dumps({"summary": summary, "modules": rows}, indent=2) + "\n")
    lines = [
        "# Observed LineageOS 24 module audit",
        "",
        f"- Same-build kernel release: `{release}`",
        f"- Observed modules in source list: **{len(rows)}**",
        f"- Stock vendor_boot evidence: " + (
            f"{summary['stock_vendor_boot_module_count']} ramdisk modules, "
            f"{summary['stock_vendor_boot_first_stage_count']} first-stage entries, "
            f"{summary['stock_vendor_boot_dtb_count']} DTBs, "
            f"{summary['stock_vendor_boot_dtbo_count']} DTBOs"
            if stock else "not present"),
        f"- Device probe verified: **no**; LineageOS 24 boot verified: **no**",
        "",
        "## Status counts",
        "",
        "| Status | Count |",
        "|---|---|",
    ]
    for status, count in sorted(counts.items()):
        lines.append(f"| `{status}` | {count} |")
    lines += ["", "## Package placement", "", "| Placement | Count |", "|---|---|"]
    for placed, count in sorted(placement.items()):
        lines.append(f"| `{placed}` | {count} |")
    lines += [
        "",
        f"## Boot-essential modules: {len(boot_ok)} met of {len(boot_ok) + len(boot_gaps)}",
        "",
        "Boot-essential means the module is in the stock vendor_boot first-stage",
        "list and supplies the AP boot, storage, IOMMU, clock, regulator or",
        "interconnect path. A met status is only build and package evidence.",
        "",
    ]
    if boot_gaps:
        lines += ["| Observed | Status | Candidate | Boot reason | Next step |",
                  "|---|---|---|---|---|"]
        for row in boot_gaps:
            lines.append(
                f"| `{row['observed_module']}` | `{row['status']}` | "
                f"`{row['candidate_for'] or '-'}` | {row['boot_reason']} | "
                f"{'port real driver' if row['status'] == 'missing' else 'verify ABI and binding'} |")
        lines.append("")
    else:
        lines += ["No unmapped boot-essential module remains in the exact-name audit.", ""]
    lines += [
        "## Renamed candidates",
        "",
    ]
    if summary["renamed_candidates"]:
        lines += ["| Observed | 6.18 module | Placement | Release check |",
                  "|---|---|---|---|"]
        for row in summary["renamed_candidates"]:
            lines.append(f"| `{row['observed']}` | `{row['candidate']}` | "
                         f"`{row['placed_in'] or 'not packaged'}` | "
                         f"`{row['vermagic_matches_release']}` |")
    else:
        lines.append("None.")
    lines += [
        "",
        "## Limits",
        "",
        "- A built or packaged module is not proof of probe or runtime success.",
        "- The vendor_dlkm comparison uses the pinned LineageOS list, not a partition image.",
        "- Other SoC variants are present in the shared reference lists.",
        "",
    ]
    (outdir / "observed-module-audit.md").write_text("\n".join(lines))
    print(f"Observed audit: {len(rows)} modules; "
          + ", ".join(f"{k}={v}" for k, v in sorted(counts.items()))
          + f"; boot_essential_gaps={len(boot_gaps)}")


if __name__ == "__main__":
    main()
