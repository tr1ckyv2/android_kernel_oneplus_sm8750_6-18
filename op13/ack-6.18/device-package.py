#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Stage packaging inputs for a dodge 6.18 test boot from an aosp-boot output.

This tool only copies and checks files on the host. It never creates a signed
image, changes AVB/signature settings, touches a device or flashes anything.
Verified board, DTBO, AVB and DLKM parameters are loaded from
device-packaging-draft.json and checked against pinned metadata, stock
evidence, reference lists and the artifact baseline.
"""
import argparse
import csv
import hashlib
import json
import re
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
DRAFT_NAME = "device-packaging-draft.json"
EXPECTED_DTB = (
    "sun-tp-v2.dtb",
    "sun-tp.dtb",
    "sun-v2.dtb",
    "sun.dtb",
    "sunp-tp-v2.dtb",
    "sunp-tp.dtb",
    "sunp-v2.dtb",
    "sunp.dtb",
)
CANDIDATES = {
    "gcc_sun": ("gcc_sm8750",),
    "qnoc_sun": ("qnoc_sm8750",),
    "phy_qcom_ufs": ("phy_qcom_qmp_ufs",),
    "phy_qcom_ufs_qmp_v4_sun": ("phy_qcom_qmp_ufs",),
    "rpmh_regulator": ("qcom_rpmh_regulator", "qcom_rpmh_regulator_legacy"),
    "qcom_stats": ("qcom_rpmh_stats_v4",),
}


def fail(message):
    raise SystemExit(f"error: {message}")


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def canonical(name):
    return Path(name).stem.replace("-", "_")


def read_tsv(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def read_list(path):
    return list(dict.fromkeys(
        line.split("#", 1)[0].strip()
        for line in path.read_text().splitlines()
        if line.split("#", 1)[0].strip()))


def count_blocklist(path):
    if not path.is_file():
        fail(f"missing blocklist file: {path}")
    return sum(1 for line in path.read_text().splitlines()
               if line.strip().startswith("blocklist "))


def copy_regular_tree(src, dst, label):
    if not src.is_dir():
        fail(f"missing {label}: {src}")
    for path in src.rglob("*"):
        if path.is_symlink():
            fail(f"{label} contains a symlink: {path}")
    shutil.copytree(src, dst, dirs_exist_ok=True)


def copy_file(src, dst, label):
    if not src.is_file() or src.stat().st_size == 0:
        fail(f"missing or empty {label}: {src}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def parse_manifest_header(path):
    meta = {}
    for line in path.read_text().splitlines():
        if line.startswith("# ") and "=" in line:
            key, value = line[2:].split("=", 1)
            meta[key] = value
    return meta


def validate_draft(path, board_data):
    if not path.is_file():
        fail(f"missing verified packaging draft: {path}")
    try:
        draft = json.loads(path.read_text())
    except json.JSONDecodeError as exc:
        fail(f"invalid packaging draft JSON: {exc}")
    if draft.get("schema") != 1:
        fail(f"unsupported draft schema: {draft.get('schema')!r}")
    if draft.get("device") != "dodge":
        fail(f"unexpected draft device: {draft.get('device')!r}")
    if draft.get("device_touched") is not False:
        fail("draft must state device_touched=false")
    if draft.get("status") not in {"draft", "verified_with_blockers", "verified"}:
        fail(f"unexpected draft status: {draft.get('status')!r}")

    sources = draft.get("sources", {})
    revisions = board_data.get("source_revisions", {})
    for repo_key, source_key in (
            ("android_device_oneplus_dodge", "dodge_revision"),
            ("android_device_oneplus_sm8750-common", "common_revision")):
        pinned = revisions.get(repo_key, {}).get("sha")
        if not pinned or pinned != sources.get(source_key):
            fail(f"draft {source_key} does not match board metadata {repo_key}")

    board_draft = draft.get("board", {})
    partitions = draft.get("partitions", {})
    filesystems = partitions.get("filesystems", {})
    expected_board = {
        "boot_header_version": board_draft.get("boot_header_version"),
        "init_boot_header_version": board_draft.get("init_boot_header_version"),
        "vendor_boot_header_version": board_draft.get("vendor_boot_header_version"),
        "ramdisk_compression": board_draft.get("ramdisk_compression"),
        "kernel_image": board_draft.get("kernel_image_name"),
        "kernel_page_size": board_draft.get("kernel_pagesize"),
        "boot_partition_bytes": partitions.get("boot_bytes"),
        "vendor_boot_partition_bytes": partitions.get("vendor_boot_bytes"),
        "dtbo_partition_bytes": partitions.get("dtbo_bytes"),
        "system_dlkm_filesystem": filesystems.get("system_dlkm"),
        "vendor_dlkm_filesystem": filesystems.get("vendor_dlkm"),
    }
    board = board_data.get("board", {})
    for key, expected in expected_board.items():
        if expected is None:
            fail(f"draft field for board.{key} is missing")
        if key == "vendor_boot_header_version" and key not in board:
            continue
        if board.get(key) != expected:
            fail(f"board field {key}={board.get(key)!r}, expected draft {expected!r}")
    if board_draft.get("kernel_pagesize") != 4096:
        fail("draft kernel pagesize is not 4096")
    if partitions.get("dynamic_partitions_bytes") != partitions.get("super_bytes") - 4 * 1024 * 1024:
        fail("draft dynamic partition size is not super bytes minus 4 MiB")
    if partitions.get("flash_block_size") != board_draft.get("kernel_pagesize") * 64:
        fail("draft flash block size is not pagesize * 64")

    stock_path = HERE / "stock-vendor-boot.json"
    if not stock_path.is_file():
        fail(f"missing stock evidence: {stock_path}")
    stock = json.loads(stock_path.read_text())
    stock_header = stock.get("vendor_boot_header", {})
    if stock_header.get("header_version") != board_draft.get("vendor_boot_header_version"):
        fail("draft vendor_boot_header_version does not match stock vendor_boot evidence")
    if stock_header.get("page_size") != board_draft.get("kernel_pagesize"):
        fail("draft pagesize does not match stock vendor_boot evidence")

    dt_table = draft.get("dt_table", {})
    dt_flags = dt_table.get("flags", {})
    stock_dtbo = stock.get("dtbo", {})
    dt_evidence = dt_table.get("stock_evidence", {})
    for stock_key, draft_key in (
            ("version", "version"),
            ("header_size", "header_size"),
            ("entry_size", "entry_size"),
            ("entry_count", "entry_count"),
            ("page_size", "page_size"),
            ("total_size", "stock_total_size")):
        if stock_dtbo.get(stock_key) != dt_evidence.get(draft_key):
            fail(f"draft dt_table.stock_evidence.{draft_key} does not match stock dtbo")
    table_defaults = dt_table.get("table_defaults", {})
    if table_defaults.get("id") != 0 or table_defaults.get("rev") != 0:
        fail("draft dt_table id/rev defaults are not the verified zero values")
    if table_defaults.get("custom") != [0, 0, 0, 0]:
        fail("draft dt_table custom defaults are not the verified zero values")
    for entry in stock_dtbo.get("entries", []):
        if (entry.get("id"), entry.get("rev"), entry.get("custom")) != (
                0, 0, [0, 0, 0, 0]):
            fail("stock dtbo entries are not using zero id/rev/custom")
    if dt_flags.get("page_size") != board_draft.get("kernel_pagesize"):
        fail("draft dt_table page_size does not match board pagesize")
    if dt_flags.get("dtbo_partition_bytes") != partitions.get("dtbo_bytes"):
        fail("draft dt_table partition size does not match dtbo partition size")
    if dt_flags.get("flash_block_size") != partitions.get("flash_block_size"):
        fail("draft dt_table flash block size does not match partition flash block")
    for flag in ("target_needs_dtboimage", "board_uses_qcom_merge_dtbs_script",
                 "board_include_dtb_in_bootimg"):
        if dt_flags.get(flag) is not True:
            fail(f"draft dt_table flag {flag} is not true")
    if dt_flags.get("board_include_dtb_in_bootimg") != board_draft.get("include_dtb_in_bootimg"):
        fail("draft dt_table DTB flag does not match board flag")
    entries = dt_table.get("entries_draft", [])
    if not entries:
        fail("draft has no DTBO entries")
    seen = set()
    for index, entry in enumerate(entries):
        name = entry.get("file")
        if not isinstance(name, str) or not name or Path(name).name != name or "\\" in name:
            fail(f"invalid draft DTBO filename: {name!r}")
        if name in seen:
            fail(f"duplicate draft DTBO filename: {name}")
        seen.add(name)
        if entry.get("index") != index:
            fail(f"draft DTBO index mismatch for {name}")
        if not isinstance(entry.get("size"), int) or entry["size"] <= 0:
            fail(f"invalid draft DTBO size for {name}")
        if not re.fullmatch(r"[0-9a-f]{64}", str(entry.get("sha256", ""))):
            fail(f"invalid draft DTBO SHA256 for {name}")
        if (entry.get("id"), entry.get("rev"), entry.get("custom")) != (
                table_defaults["id"], table_defaults["rev"], table_defaults["custom"]):
            fail(f"draft DTBO entry fields do not match table defaults: {name}")

    dlkm = draft.get("dlkm", {})
    sys_dlkm = dlkm.get("system_dlkm", {})
    vendor_dlkm = dlkm.get("vendor_dlkm", {})
    first_stage = dlkm.get("vendor_ramdisk_first_stage", {})
    recovery = dlkm.get("recovery", {})
    reference_checks = (
        ("system_dlkm", sys_dlkm.get("reference_entries"), "lineage-system-dlkm.list"),
        ("vendor_dlkm", vendor_dlkm.get("reference_entries"), "lineage-vendor-dlkm.list"),
        ("recovery", recovery.get("reference_entries"), "lineage-recovery.list"),
        ("first_stage", first_stage.get("reference_entries"), "lineage-first-stage.list"),
        ("kunit", sys_dlkm.get("kunit_reference_entries"), "lineage-kunit.list"),
    )
    for label, expected, filename in reference_checks:
        reference_path = HERE / filename
        if not reference_path.is_file():
            fail(f"missing reference list {reference_path}")
        actual = len(read_list(reference_path))
        if not isinstance(expected, int) or actual != expected:
            fail(f"draft {label} reference count {expected!r} does not match {filename}: {actual}")
    if first_stage.get("source_list_entries", 0) + len(first_stage.get("extra_entries", [])) != first_stage.get("reference_entries"):
        fail("draft first-stage source list plus extra entries does not equal reference count")
    if stock["ramdisk"].get("module_count") != first_stage.get("stock_ramdisk_module_count"):
        fail("draft stock ramdisk module count does not match stock evidence")
    if len(stock["ramdisk"].get("modules_load", [])) != first_stage.get("stock_ramdisk_modules_load_entries"):
        fail("draft stock modules.load count does not match stock evidence")
    if len(stock["ramdisk"].get("modules_load_recovery", [])) != recovery.get("reference_entries"):
        fail("draft recovery reference count does not match stock recovery list")
    layout = first_stage.get("ramdisk_layout", {})
    expected_layout = {
        "module_dir": "lib/modules",
        "modules_load": "lib/modules/modules.load",
        "modules_load_recovery": "lib/modules/modules.load.recovery",
        "modules_blocklist": "lib/modules/modules.blocklist",
        "modules_dep": "lib/modules/modules.dep",
        "fstab": "system/etc/fstab.default",
    }
    for key, expected in expected_layout.items():
        if layout.get(key) != expected:
            fail(f"draft verified vendor ramdisk layout.{key} mismatch")

    kernel_dir = HERE.parents[1]
    if count_blocklist(kernel_dir / str(first_stage.get("blocklist_file", ""))) != first_stage.get("blocklist_entries"):
        fail("draft vendor blocklist entry count does not match kernel blocklist")
    blocklist_copy = vendor_dlkm.get("blocklist_copy", {})
    if count_blocklist(kernel_dir / "modules.systemdlkm_blocklist.msm.sun") != blocklist_copy.get("entries"):
        fail("draft systemdlkm blocklist entry count does not match kernel blocklist")

    avb = draft.get("avb", {})
    if avb.get("enabled") is not True:
        fail("draft AVB must stay enabled")
    if avb.get("make_vbmeta_image_args") != ["--flags", "3"]:
        fail("draft AVB make_vbmeta_image_args changed from verified pinned value")
    if not avb.get("key_path") or avb.get("algorithm") != "SHA256_RSA4096":
        fail("draft AVB key/algorithm fields are incomplete")
    expected_locations = {
        "boot": 4, "dtbo": 3, "recovery": 1,
        "vbmeta_system": 2, "vbmeta_vendor": 5, "vendor_boot": 6,
    }
    locations = avb.get("rollback_index_locations", {})
    for name, expected in expected_locations.items():
        if locations.get(name) != expected:
            fail(f"draft AVB rollback index location mismatch: {name}")
    if len(set(locations.values())) != len(locations):
        fail("draft AVB rollback index locations are not unique")
    init_avb = avb.get("init_boot", {})
    if init_avb.get("chained_vbmeta") is not False:
        fail("draft init_boot AVB chain expectation changed")
    if init_avb.get("board_variables_declared") is not False:
        fail("draft init_boot AVB variable expectation changed")
    if init_avb.get("fstab") != "avb=vbmeta":
        fail("draft init_boot fstab expectation changed")

    verified_points = draft.get("verified_points", [])
    open_points = draft.get("open_points", [])
    if not verified_points or not open_points:
        fail("draft must list verified_points and remaining open_points")
    point_ids = [p.get("id") for p in verified_points + open_points]
    if any(not point_id for point_id in point_ids) or len(set(point_ids)) != len(point_ids):
        fail("draft verification point ids are missing or duplicated")
    for point in open_points:
        if not point.get("status") or not point.get("detail"):
            fail(f"draft open point is incomplete: {point.get('id')!r}")

    checks = {
        "board_metadata": "ok",
        "source_revisions": "ok",
        "stock_vendor_boot_and_dtbo": "ok",
        "dt_table_parameters": "ok",
        "reference_lists": "ok",
        "vendor_ramdisk_layout": "ok",
        "kernel_blocklists": "ok",
        "avb_contract": "ok",
    }
    return draft, stock, expected_board, checks


def compute_dlkm_coverage(draft, stock, dist, first_rows, first_load, all_rows):
    builtin_path = dist / "modules.builtin"
    if not builtin_path.is_file():
        fail(f"missing {builtin_path}")
    installed = {canonical(row["module"]) for row in all_rows}
    builtin = {canonical(line.strip()) for line in builtin_path.read_text().splitlines()
               if line.strip()}
    first_modules = {canonical(name) for name in first_load}

    def reference_count(label, actual, expected):
        if actual != expected:
            fail(f"draft reference count mismatch: {label} draft={expected!r} list={actual!r}")

    def delta(actual, baseline, keys):
        return {key: actual[key] - baseline[key] for key in keys}

    dlkm = draft["dlkm"]
    out_of_scope_lists = dlkm.get("out_of_scope", {}).get("lists", {})

    def exclusions(scope_key, raw):
        scope = out_of_scope_lists.get(scope_key, {})
        names = {canonical(name) for name in scope.get("modules", [])}
        if not names:
            return set()
        raw_names = {canonical(item) for item in raw}
        unknown = sorted(item for item in names if item not in raw_names)
        if unknown:
            fail(f"draft {scope_key} out_of_scope contains names not in reference list: "
                 + ", ".join(unknown))
        if scope.get("excluded_entries") != len(names):
            fail(f"draft {scope_key} out_of_scope entry count mismatch")
        if scope.get("effective_reference_entries") != len(raw) - len(names):
            fail(f"draft {scope_key} effective reference count mismatch")
        return names

    def list_coverage(filename, have, scope_key=None):
        raw = read_list(HERE / filename)
        excluded_names = exclusions(scope_key, raw) if scope_key else set()
        excluded = [item for item in raw if canonical(item) in excluded_names]
        included = [item for item in raw if canonical(item) not in excluded_names]
        exact = [item for item in included if canonical(item) in have]
        built = [item for item in included
                 if canonical(item) not in have and canonical(item) in builtin]
        missing = [item for item in included
                   if canonical(item) not in have and canonical(item) not in builtin]
        return raw, excluded, exact, built, missing

    sys_draft = dlkm["system_dlkm"]
    sys_raw, _, sys_exact, sys_built, sys_missing = list_coverage(
        "lineage-system-dlkm.list", installed)
    reference_count("system_dlkm", len(sys_raw), sys_draft["reference_entries"])

    kunit_raw, _, kunit_exact, kunit_built, kunit_missing = list_coverage(
        "lineage-kunit.list", installed)
    reference_count("kunit", len(kunit_raw), sys_draft["kunit_reference_entries"])

    vendor_draft = dlkm["vendor_dlkm"]
    vendor_raw, vendor_excluded, vendor_exact, vendor_built, vendor_missing = list_coverage(
        "lineage-vendor-dlkm.list", installed, "vendor_dlkm")
    reference_count("vendor_dlkm", len(vendor_raw), vendor_draft["reference_entries"])

    recovery_draft = dlkm["recovery"]
    recovery_raw, recovery_excluded, recovery_exact, recovery_built, recovery_missing = list_coverage(
        "lineage-recovery.list", installed, "recovery")
    reference_count("recovery", len(recovery_raw), recovery_draft["reference_entries"])

    first_draft = dlkm["vendor_ramdisk_first_stage"]
    first_raw = read_list(HERE / "lineage-first-stage.list")
    reference_count("first_stage", len(first_raw), first_draft["reference_entries"])
    reference_count("stock.ramdisk_module_count", stock["ramdisk"]["module_count"],
                    first_draft["stock_ramdisk_module_count"])
    reference_count("stock.modules_load_entries", len(stock["ramdisk"]["modules_load"]),
                    first_draft["stock_ramdisk_modules_load_entries"])
    excluded_names = exclusions("first_stage", first_raw)
    packaged, first_built, candidates, missing, excluded = [], [], [], [], []
    for item in first_raw:
        name = canonical(item)
        if name in excluded_names:
            excluded.append(item)
        elif name in first_modules:
            packaged.append(item)
        elif name in builtin:
            first_built.append(item)
        elif any(alias in first_modules or alias in builtin
                 for alias in CANDIDATES.get(name, ())):
            candidates.append(item)
        else:
            missing.append(item)

    first_cov = {
        "reference": len(first_raw),
        "out_of_scope_excluded": len(excluded),
        "effective_reference": len(first_raw) - len(excluded),
        "packaged": len(packaged),
        "builtin": len(first_built),
        "candidate_alias": len(candidates),
        "missing": len(missing),
        "missing_including_out_of_scope": len(missing) + len(excluded),
        "missing_sample": missing[:10],
        "draft_baseline": {
            "packaged": first_draft["artifact_exact"],
            "candidate_alias": first_draft["candidate_alias_matches"],
            "missing": first_draft["missing_exact_count"] - len(excluded),
        },
    }
    first_cov["delta"] = delta(first_cov, first_cov["draft_baseline"],
                               ("packaged", "candidate_alias", "missing"))

    sys_cov = {
        "reference": len(sys_raw),
        "exact": len(sys_exact),
        "builtin": len(sys_built),
        "built_or_builtin": len(sys_exact) + len(sys_built),
        "missing": len(sys_missing),
        "missing_names": sys_missing,
        "draft_baseline": {
            "exact": sys_draft["artifact_exact"],
            "builtin": sys_draft["artifact_builtin"],
            "missing": len(sys_draft["missing_exact"]),
        },
    }
    sys_cov["delta"] = delta(sys_cov, sys_cov["draft_baseline"],
                             ("exact", "builtin", "missing"))

    kunit_cov = {
        "reference": len(kunit_raw),
        "exact": len(kunit_exact),
        "builtin": len(kunit_built),
        "missing": len(kunit_missing),
        "missing_names": kunit_missing,
        "draft_baseline": {
            "exact": sys_draft["kunit_artifact_exact"],
            "missing": len(sys_draft["kunit_missing_exact"]),
        },
    }
    kunit_cov["delta"] = delta(kunit_cov, kunit_cov["draft_baseline"],
                               ("exact", "missing"))

    vendor_cov = {
        "reference": len(vendor_raw),
        "out_of_scope_excluded": len(vendor_excluded),
        "effective_reference": len(vendor_raw) - len(vendor_excluded),
        "exact": len(vendor_exact),
        "builtin": len(vendor_built),
        "built_or_builtin": len(vendor_exact) + len(vendor_built),
        "missing": len(vendor_missing),
        "missing_including_out_of_scope": len(vendor_missing) + len(vendor_excluded),
        "missing_sample": vendor_missing[:10],
        "draft_baseline": {
            "exact": vendor_draft["artifact_exact"],
            "builtin": vendor_draft["artifact_builtin"],
            "missing": vendor_draft["missing_exact_count"] - len(vendor_excluded),
        },
    }
    vendor_cov["delta"] = delta(vendor_cov, vendor_cov["draft_baseline"],
                                ("exact", "builtin", "missing"))

    recovery_cov = {
        "reference": len(recovery_raw),
        "out_of_scope_excluded": len(recovery_excluded),
        "effective_reference": len(recovery_raw) - len(recovery_excluded),
        "exact": len(recovery_exact),
        "builtin": len(recovery_built),
        "built_or_builtin": len(recovery_exact) + len(recovery_built),
        "missing": len(recovery_missing),
        "missing_including_out_of_scope": len(recovery_missing) + len(recovery_excluded),
        "missing_sample": recovery_missing[:10],
        "draft_baseline": {
            "exact": recovery_draft["artifact_exact"],
            "builtin": recovery_draft["artifact_builtin"],
            "missing": recovery_draft["missing_exact_count"] - len(recovery_excluded),
        },
    }
    recovery_cov["delta"] = delta(recovery_cov, recovery_cov["draft_baseline"],
                                  ("exact", "builtin", "missing"))

    return {
        "first_stage": first_cov,
        "system_dlkm": sys_cov,
        "kunit": kunit_cov,
        "vendor_dlkm": vendor_cov,
        "recovery": recovery_cov,
    }


def build_blockers(coverage):
    first = coverage["first_stage"]
    sys_cov = coverage["system_dlkm"]
    kunit_cov = coverage["kunit"]
    vendor_cov = coverage["vendor_dlkm"]
    sys_missing = ", ".join(sys_cov["missing_names"])
    kunit_missing = ", ".join(kunit_cov["missing_names"])

    excluded_note = (f" ({first['out_of_scope_excluded']} out-of-scope excluded)"
                     if first["out_of_scope_excluded"] else "")
    if first["candidate_alias"] or first["missing"]:
        first_coverage = (
            f"First-stage effective reference coverage: {first['packaged']}/{first['effective_reference']} packaged, "
            f"{first['candidate_alias']} candidate aliases, {first['missing']} missing{excluded_note}.")
    else:
        first_coverage = (
            f"First-stage effective reference coverage complete: {first['packaged']}/{first['effective_reference']} packaged{excluded_note}.")

    if sys_cov["missing"]:
        system_coverage = (
            f"System DLKM reference coverage: {sys_cov['built_or_builtin']}/{sys_cov['reference']} "
            f"built or built-in; missing: {sys_missing}.")
    else:
        system_coverage = (
            f"System DLKM reference coverage complete: {sys_cov['built_or_builtin']}/{sys_cov['reference']} "
            "built or built-in.")

    system_blockers = [system_coverage]
    if kunit_cov["missing"]:
        system_blockers.append(
            f"KUnit reference coverage: {kunit_cov['exact']}/{kunit_cov['reference']} built; "
            f"missing: {kunit_missing}.")
    else:
        system_blockers.append(
            f"KUnit reference coverage complete: {kunit_cov['exact']}/{kunit_cov['reference']} built.")
    system_blockers.append(
        "erofs image generation, partition load list and matching ROM signing keys are not available here.")

    vendor_excluded_note = (f" ({vendor_cov['out_of_scope_excluded']} out-of-scope excluded)"
                            if vendor_cov["out_of_scope_excluded"] else "")
    if vendor_cov["missing"]:
        vendor_coverage = (
            f"Vendor DLKM effective reference coverage: {vendor_cov['built_or_builtin']}/{vendor_cov['effective_reference']} "
            f"built or built-in; {vendor_cov['missing']} missing{vendor_excluded_note}.")
    else:
        vendor_coverage = (
            f"Vendor DLKM effective reference coverage complete: {vendor_cov['built_or_builtin']}/{vendor_cov['effective_reference']} "
            f"built or built-in{vendor_excluded_note}.")

    return {
        "boot.img": [
            "Board and AVB parameters are verified in device-packaging-draft.json; mkbootimg has not been run.",
            "Matching ROM signing keys and AVB signing are required.",
        ],
        "init_boot.img": [
            "Pinned board has no separate init_boot AVB chain; AOSP includes the init_boot hash descriptor in main vbmeta.",
            "Matching ROM generic ramdisk, mkbootimg run and matching main vbmeta signing key are required.",
        ],
        "vendor_boot.img": [
            "Verified vendor_boot header v4 and lib/modules layout are bound to the draft.",
            "Vendor ramdisk skeleton (init, fstab, firmware and vendor files) must come from a matching 6.18 ROM build.",
            first_coverage,
            "AOSP mkbootimg v4 vendor ramdisk/DTB generation and matching signing keys are required.",
        ],
        "dtbo.img": [
            "DTBO table fields match stock/AOSP defaults; mkdtimg image generation and bootloader/slot selection check are pending.",
            "Matching ROM signing keys and AVB signing are required.",
        ],
        "system_dlkm.img": system_blockers,
        "vendor_dlkm.img": [
            vendor_coverage,
            "erofs image generation, partition load list and matching ROM signing keys are not available here.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path, help="aosp-boot output directory")
    parser.add_argument("--out", type=Path, required=True,
                        help="new staging directory (must not exist unless --force)")
    parser.add_argument("--board", type=Path, default=HERE / "lineage-24-dodge.json",
                        help="board metadata JSON")
    parser.add_argument("--draft", type=Path, default=HERE / DRAFT_NAME,
                        help="verified packaging draft JSON")
    parser.add_argument("--force", action="store_true",
                        help="replace an existing staging directory")
    args = parser.parse_args()

    dist = args.dist.resolve()
    out = args.out.resolve()
    if out == dist or dist in out.parents:
        fail("staging output must be outside the build output directory")
    if out.exists():
        if not args.force:
            fail(f"staging directory already exists: {out} (use --force)")
        shutil.rmtree(out)

    release_path = dist / "kernel.release"
    if not release_path.is_file():
        fail(f"missing {release_path}")
    release = release_path.read_text().strip()
    if not re.fullmatch(r"[A-Za-z0-9._+-]+", release):
        fail(f"invalid kernel release: {release!r}")

    board_data = json.loads(args.board.read_text())
    draft_path = args.draft.resolve()
    draft, stock, expected_board, draft_checks = validate_draft(draft_path, board_data)
    draft_sha = sha256(draft_path)

    out.mkdir(parents=True)

    image = dist / "Image"
    copy_file(image, out / "boot" / "Image", "kernel Image")

    dtbs = sorted(p.name for p in dist.glob("*.dtb"))
    if tuple(dtbs) != tuple(sorted(EXPECTED_DTB)):
        fail(f"unexpected DTB set: {dtbs}")
    for name in dtbs:
        copy_file(dist / name, out / "vendor_boot" / "dtb" / name, f"DTB {name}")

    draft_dtbo = draft["dt_table"]["entries_draft"]
    expected_dtbo_names = tuple(entry["file"] for entry in draft_dtbo)
    dtbos = sorted(p.name for p in dist.glob("*.dtbo"))
    if tuple(sorted(dtbos)) != tuple(sorted(expected_dtbo_names)):
        fail(f"unexpected DTBO set: {dtbos}; draft expects {sorted(expected_dtbo_names)}")
    for entry in draft_dtbo:
        source = dist / entry["file"]
        if not source.is_file():
            fail(f"missing DTBO from draft: {entry['file']}")
        if source.stat().st_size != entry["size"]:
            fail(f"DTBO size mismatch for {entry['file']}: "
                 f"{source.stat().st_size} != {entry['size']}")
        if sha256(source) != entry["sha256"]:
            fail(f"DTBO SHA256 mismatch for {entry['file']}")
        copy_file(source, out / "dtbo" / entry["file"], f"DTBO {entry['file']}")
    draft_checks["dtbo_files"] = "ok"

    device_manifest = dist / "vendor-modules" / "device-manifest.tsv"
    if not device_manifest.is_file():
        fail(f"missing {device_manifest}")
    meta = parse_manifest_header(device_manifest)
    if meta.get("release") != release:
        fail("device manifest release does not match kernel.release")
    if meta.get("module_count") != "12":
        fail(f"unexpected service module count: {meta.get('module_count')!r}")
    prereqs = [item for item in meta.get("prerequisites", "").split(",") if item]

    first_dir = dist / "aosp-first-stage" / "lib" / "modules"
    first_tsv = dist / "aosp-first-stage-modules.tsv"
    if not first_dir.is_dir() or not first_tsv.is_file():
        fail("missing packaged first-stage module inputs")
    first_rows = read_tsv(first_tsv)
    first_load = [line.strip() for line in
                  (first_dir / "modules.load").read_text().splitlines() if line.strip()]
    if not first_rows or len(first_rows) != len(first_load):
        fail(f"first-stage module/load count mismatch: rows={len(first_rows)} load={len(first_load)}")
    if len(set(first_load)) != len(first_load):
        fail("duplicate module in first-stage modules.load")
    first_names = {canonical(name) for name in first_load}
    missing_prereq = sorted(set(prereqs) - first_names)
    if missing_prereq:
        fail("service prerequisites absent from first-stage modules.load: "
             + ", ".join(missing_prereq))
    seen_first = set()
    for row in first_rows:
        module = row["module"]
        if module in seen_first:
            fail(f"duplicate first-stage manifest row: {module}")
        seen_first.add(module)
        path = first_dir / module
        if not path.is_file():
            fail(f"missing first-stage module: {module}")
        if row["sha256"] != sha256(path):
            fail(f"first-stage SHA256 mismatch: {module}")
        if row["vermagic"] != meta.get("vermagic"):
            fail(f"first-stage vermagic mismatch: {module}")
    first_ko_names = {path.name for path in first_dir.glob("*.ko")}
    if first_ko_names != seen_first:
        fail("first-stage directory modules do not match first-stage manifest rows")
    if {canonical(name) for name in seen_first} != first_names:
        fail("first-stage manifest rows do not match first-stage modules.load")
    copy_regular_tree(first_dir, out / "vendor_boot" / "ramdisk" / "lib" / "modules",
                      "first-stage module directory")

    all_tsv = dist / "aosp-all-modules.tsv"
    if not all_tsv.is_file():
        fail(f"missing {all_tsv}")
    all_rows = read_tsv(all_tsv)
    if not all_rows:
        fail("installed module manifest is empty")
    installed_root = dist / "aosp-kernel" / "lib" / "modules" / release
    if not installed_root.is_dir():
        fail(f"missing installed module tree: {installed_root}")
    copy_regular_tree(installed_root, out / "dlkm" / "lib" / "modules" / release,
                      "installed module tree")
    plan = dist / "boot-partition-plan.tsv"
    if not plan.is_file():
        fail(f"missing {plan}")
    shutil.copy2(plan, out / "dlkm" / "partition-plan.tsv")
    partition_rows = read_tsv(plan)
    placement = {}
    for profile in ("system-dlkm", "vendor-dlkm"):
        counts = {}
        for row in partition_rows:
            if row["profile"] != profile:
                continue
            status = row["status"]
            counts[status] = counts.get(status, 0) + 1
        placement[profile] = dict(sorted(counts.items()))

    coverage = compute_dlkm_coverage(draft, stock, dist, first_rows, first_load, all_rows)
    blockers = build_blockers(coverage)

    payload_manifest = dist / "vendor-modules" / "device-manifest.tsv"
    service_rows = []
    for line in device_manifest.read_text().splitlines():
        if not line or line.startswith("#") or line.startswith("order\t"):
            continue
        parts = line.split("\t")
        if len(parts) < 7:
            fail(f"malformed device manifest row: {line!r}")
        service_rows.append(parts)
    if len(service_rows) != 12:
        fail(f"unexpected device manifest row count: {len(service_rows)}")
    for parts in service_rows:
        relpath = parts[1]
        src = dist / relpath
        if not src.is_file():
            fail(f"missing service/display module: {relpath}")
        dst = out / "payload" / relpath
        copy_file(src, dst, relpath)
    for name in ("device-manifest.tsv", "load-order.txt", "service-modules.json",
                 "device-module-check.sh", "modules.tsv", "in-tree-prerequisites.tsv"):
        copy_file(dist / "vendor-modules" / name,
                  out / "payload" / "vendor-modules" / name, f"vendor-modules/{name}")

    revisions = {}
    rev_path = dist / "revisions.txt"
    if rev_path.is_file():
        for line in rev_path.read_text().splitlines():
            if " " in line:
                key, value = line.split(None, 1)
                revisions[key] = value.strip()

    staged = {
        "kernel_image": "boot/Image",
        "dtbs": len(dtbs),
        "dtbos": len(dtbos),
        "first_stage_modules": len(first_rows),
        "first_stage_load_entries": len(first_load),
        "required_first_stage_prereqs": prereqs,
        "installed_modules": len(all_rows),
        "payload_modules": len(service_rows),
        "payload_unsigned": len([p for p in meta.get("unsigned", "").split(",") if p]),
        "dlkm_reference_status": placement,
    }
    images = []
    image_inputs = {
        "boot.img": ["boot/Image"],
        "init_boot.img": [],
        "vendor_boot.img": [
            "vendor_boot/ramdisk/lib/modules/",
            "vendor_boot/dtb/",
        ],
        "dtbo.img": ["dtbo/"],
        "system_dlkm.img": ["dlkm/lib/modules/%s/" % release],
        "vendor_dlkm.img": ["dlkm/lib/modules/%s/" % release],
    }
    for name in blockers:
        images.append({
            "name": name,
            "status": "blocked",
            "staged_inputs": image_inputs[name],
            "blocked_by": blockers[name],
        })

    dt_flags = draft["dt_table"]["flags"]
    dt_evidence = draft["dt_table"]["stock_evidence"]
    avb = draft["avb"]
    report = {
        "schema": 1,
        "tool": "device-package.py",
        "device": "dodge",
        "kernel_release": release,
        "vermagic": meta.get("vermagic", ""),
        "source_revisions": revisions,
        "source_artifact": dist.name,
        "device_touched": False,
        "flash_ready": False,
        "runtime_verified": False,
        "draft": {
            "file": draft_path.name,
            "sha256": draft_sha,
            "status": draft["status"],
            "verified_points": draft["verified_points"],
            "open_points": draft["open_points"],
        },
        "draft_validation": draft_checks,
        "board": {key: expected_board[key] for key in expected_board},
        "dt_table_parameters": {
            "page_size": dt_flags["page_size"],
            "header_size": dt_evidence["header_size"],
            "entry_size": dt_evidence["entry_size"],
            "version": dt_evidence["version"],
            "entry_count": len(draft_dtbo),
            "partition_bytes": dt_flags["dtbo_partition_bytes"],
            "entry_ids_verified_zero": True,
        },
        "avb_parameters": {
            "enabled": True,
            "key_path": avb["key_path"],
            "algorithm": avb["algorithm"],
            "rollback_index_locations": avb["rollback_index_locations"],
            "init_boot_chained": False,
        },
        "dlkm_reference_coverage": coverage,
        "staged": staged,
        "images": images,
        "limitations": [
            "This directory is staging input, not a flashable package.",
            "Parameters are verified from pinned device-tree metadata and stock evidence; device behavior is not tested.",
            "A matching 6.18 ROM/boot/vendor_boot/DTBO/DLKM signing chain is required.",
            "Do not put payload modules into the first-stage ramdisk.",
            "Do not mix artifacts from different builds; use this build's Image, modules and reports together.",
            "Reference DLKM lists include other SoCs; current coverage deltas against the draft baseline are reported per artifact.",
        ],
    }
    (out / "packaging-manifest.json").write_text(json.dumps(report, indent=2) + "\n")
    with (out / "packaging-readiness.tsv").open("w", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(["image", "status", "staged_inputs", "blocked_by"])
        for entry in images:
            writer.writerow([entry["name"], entry["status"],
                             ",".join(entry["staged_inputs"]),
                             " | ".join(entry["blocked_by"])])

    lines = [
        "# dodge 6.18 packaging staging",
        "",
        "This is host-only staging input. It is not a flashable image set.",
        "No AVB, signature or encryption setting was changed.",
        "",
        f"- Kernel release: `{release}`",
        f"- Source artifact: `{dist.name}`",
        f"- Packaging draft: `{draft_path.name}` (status `{draft['status']}`, sha256 `{draft_sha[:16]}...`)",
        f"- Draft validation checks passed: {len(draft_checks)}",
        f"- Verified draft points: {len(draft['verified_points'])}; remaining open points: {len(draft['open_points'])}",
        f"- First-stage modules staged: {len(first_rows)}",
        f"- Required first-stage prerequisites present: {len(prereqs)}",
        f"- Installed module pool staged: {len(all_rows)}",
        f"- Payload modules staged separately (not in ramdisk): {len(service_rows)}",
        "",
        "## Image readiness",
        "",
        "| Image | Status | Staged inputs | Blockers |",
        "|---|---|---|---|",
    ]
    for entry in images:
        lines.append("| `{}` | {} | {} | {} |".format(
            entry["name"], entry["status"],
            "<br>".join("`%s`" % x for x in entry["staged_inputs"]) or "-",
            " ".join(entry["blocked_by"])))
    lines += [
        "",
        "## Safety",
        "",
        "- Keep `payload/` out of the first-stage ramdisk; it is for a later explicit test.",
        "- Build missing images only with the matching ROM source and signing keys.",
        "- Do not disable verified boot, AVB or module signature checks.",
        "- Check device-test-plan before any host-to-device copy or flash.",
    ]
    (out / "README.md").write_text("\n".join(lines) + "\n")

    print(f"Packaging staging: {out}")
    print(f"Kernel release: {release}")
    print(f"Draft: {draft['status']} ({len(draft_checks)} checks ok), sha256 {draft_sha[:16]}")
    print(f"Staged: Image, {len(dtbs)} DTBs, {len(dtbos)} DTBOs, "
          f"{len(first_rows)} first-stage modules, {len(all_rows)} installed modules, "
          f"{len(service_rows)} payload modules")
    print("Images ready: 0 of 6 (staging input only; see packaging-readiness.tsv)")
    print("No device was touched.")


if __name__ == "__main__":
    main()
