#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Stage packaging inputs for a dodge 6.18 test boot from an aosp-boot output.

This tool only copies and checks files on the host. It never creates a signed
image, changes AVB/signature settings, touches a device or flashes anything.
The output is an input staging tree plus an explicit readiness report.
"""
import argparse
import csv
import hashlib
import json
import re
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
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
EXPECTED_DTBO = (
    "dodge-23821-sun-overlay-T0.dtbo",
    "dodge-23821-sun-overlay.dtbo",
    "dodge-23893-sun-overlay-T0.dtbo",
    "dodge-23893-sun-overlay.dtbo",
)
EXPECTED_BOARD = {
    "boot_header_version": 4,
    "init_boot_header_version": 4,
    "ramdisk_compression": "lz4",
    "kernel_image": "Image",
    "kernel_page_size": 4096,
    "boot_partition_bytes": 100663296,
    "vendor_boot_partition_bytes": 100663296,
    "dtbo_partition_bytes": 25165824,
    "system_dlkm_filesystem": "erofs",
    "vendor_dlkm_filesystem": "erofs",
}
BLOCKERS = {
    "boot.img": [
        "BoardConfig kernel base/offset/cmdline and boot v4 image parameters are not in this kernel artifact.",
        "mkbootimg has not been run; matching ROM signing keys and AVB signing are required.",
    ],
    "init_boot.img": [
        "Matching AOSP generic ramdisk is not part of the kernel artifact.",
        "Matching ROM signing keys and AVB signing are required.",
    ],
    "vendor_boot.img": [
        "Vendor ramdisk skeleton (init, fstab, firmware and vendor files) must come from a matching 6.18 ROM build.",
        "Staged first-stage modules and DTBs still need mkbootimg v4 vendor ramdisk/table generation with matching signing keys.",
    ],
    "dtbo.img": [
        "DTBO entries need an mkdtimg/dt_table configuration and a board/slot selection check.",
        "Matching ROM signing keys and AVB signing are required.",
    ],
    "system_dlkm.img": [
        "DLKM placement is not final; reference lists include other SoCs and missing modules.",
        "erofs image generation, partition load list and matching ROM signing keys are not available here.",
    ],
    "vendor_dlkm.img": [
        "DLKM placement is not final; reference lists include other SoCs and missing modules.",
        "erofs image generation, partition load list and matching ROM signing keys are not available here.",
    ],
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path, help="aosp-boot output directory")
    parser.add_argument("--out", type=Path, required=True,
                        help="new staging directory (must not exist unless --force)")
    parser.add_argument("--board", type=Path, default=HERE / "lineage-24-dodge.json",
                        help="board metadata JSON")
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
    out.mkdir(parents=True)

    release_path = dist / "kernel.release"
    if not release_path.is_file():
        fail(f"missing {release_path}")
    release = release_path.read_text().strip()
    if not re.fullmatch(r"[A-Za-z0-9._+-]+", release):
        fail(f"invalid kernel release: {release!r}")

    board_data = json.loads(args.board.read_text())
    board = board_data.get("board", {})
    for key, expected in EXPECTED_BOARD.items():
        if board.get(key) != expected:
            fail(f"board field {key}={board.get(key)!r}, expected {expected!r}")

    image = dist / "Image"
    copy_file(image, out / "boot" / "Image", "kernel Image")

    dtbs = sorted(p.name for p in dist.glob("*.dtb"))
    dtbos = sorted(p.name for p in dist.glob("*.dtbo"))
    if tuple(dtbs) != tuple(sorted(EXPECTED_DTB)):
        fail(f"unexpected DTB set: {dtbs}")
    if tuple(dtbos) != tuple(sorted(EXPECTED_DTBO)):
        fail(f"unexpected DTBO set: {dtbos}")
    for name in dtbs:
        copy_file(dist / name, out / "vendor_boot" / "dtb" / name, f"DTB {name}")
    for name in dtbos:
        copy_file(dist / name, out / "dtbo" / name, f"DTBO {name}")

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
    if len(first_rows) != 82 or len(first_load) != 82:
        fail(f"unexpected first-stage count: rows={len(first_rows)} load={len(first_load)}")
    if len(set(first_load)) != len(first_load):
        fail("duplicate module in first-stage modules.load")
    first_names = {canonical(name) for name in first_load}
    missing_prereq = sorted(set(prereqs) - first_names)
    if missing_prereq:
        fail("service prerequisites absent from first-stage modules.load: "
             + ", ".join(missing_prereq))
    for row in first_rows:
        module = row["module"]
        path = first_dir / module
        if not path.is_file():
            fail(f"missing first-stage module: {module}")
        if row["sha256"] != sha256(path):
            fail(f"first-stage SHA256 mismatch: {module}")
        if row["vermagic"] != meta.get("vermagic"):
            fail(f"first-stage vermagic mismatch: {module}")
    if len(list(first_dir.glob("*.ko"))) != 82:
        fail("first-stage directory module count is not 82")
    copy_regular_tree(first_dir, out / "vendor_boot" / "ramdisk" / "lib" / "modules",
                      "first-stage module directory")

    all_tsv = dist / "aosp-all-modules.tsv"
    if not all_tsv.is_file():
        fail(f"missing {all_tsv}")
    all_rows = read_tsv(all_tsv)
    if len(all_rows) != 228:
        fail(f"unexpected installed module count: {len(all_rows)}")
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
    for name in BLOCKERS:
        images.append({
            "name": name,
            "status": "blocked",
            "staged_inputs": image_inputs[name],
            "blocked_by": BLOCKERS[name],
        })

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
        "board": {key: board.get(key) for key in EXPECTED_BOARD},
        "staged": staged,
        "images": images,
        "limitations": [
            "This directory is staging input, not a flashable package.",
            "A matching 6.18 ROM/boot/vendor_boot/DTBO/DLKM signing chain is required.",
            "Do not put payload modules into the first-stage ramdisk.",
            "Do not mix artifacts from different builds; use this build's Image, modules and reports together.",
            "Reference DLKM lists include other SoCs and missing modules; placement is not final.",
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
        "- Check the device-test-plan before any host-to-device copy or flash.",
    ]
    (out / "README.md").write_text("\n".join(lines) + "\n")

    print(f"Packaging staging: {out}")
    print(f"Kernel release: {release}")
    print(f"Staged: Image, {len(dtbs)} DTBs, {len(dtbos)} DTBOs, "
          f"{len(first_rows)} first-stage modules, {len(all_rows)} installed modules, "
          f"{len(service_rows)} payload modules")
    print("Images ready: 0 of 6 (staging input only; see packaging-readiness.tsv)")
    print("No device was touched.")


if __name__ == "__main__":
    main()
