#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Verify compiled OnePlus service modules and msm_drm.ko before device load.

The check is read-only. It validates the ELF headers, .modinfo vermagic and
module names, __versions CRCs against the same-build Module.symvers files,
hard dependencies, and dependency-first load order. It writes reports and a
device manifest under vendor-modules/; it never loads a module on a device.
"""
import argparse
import csv
import hashlib
import json
import re
import shutil
import struct
import subprocess
from pathlib import Path

VERSIONS_ENTRY = 64
SIGNATURE_MARKER = b"~Module signature appended~\n"

EXPECTED = (
    "buildvariant",
    "cdt_integrity",
    "oplusboot",
    "oplus_charger_present",
    "oplus_ftm_mode",
    "boot_mode",
    "oplus_bsp_boot_projectinfo",
    "oplus_trackpoint_report",
    "oplus_bsp_tp_notify",
    "oplus_bsp_fpga_notify",
    "oplus_bsp_fpga_monitor",
    "msm_drm",
)
SERVICE_MODULES = set(EXPECTED) - {"msm_drm"}


def fail(message):
    raise SystemExit(f"error: {message}")


def canonical(name):
    return name.replace("-", "_")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def elf_sections(blob, label):
    if len(blob) < 64 or blob[:4] != b"\x7fELF" or blob[4] != 2 or blob[5] != 1:
        fail(f"{label}: not an ELF64 little-endian file")
    e_type, e_machine = struct.unpack_from("<HH", blob, 16)
    if e_type != 1 or e_machine != 183:
        fail(f"{label}: not an AArch64 relocatable object")
    e_shoff = struct.unpack_from("<Q", blob, 40)[0]
    e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHH", blob, 58)
    if e_shentsize != 64 or e_shnum == 0 or e_shstrndx >= e_shnum:
        fail(f"{label}: invalid ELF section table")
    if e_shoff + e_shnum * e_shentsize > len(blob):
        fail(f"{label}: ELF section table extends past end of file")
    raw = []
    for index in range(e_shnum):
        header = struct.unpack_from("<IIQQQQIIQQ", blob, e_shoff + index * e_shentsize)
        raw.append(header)
    shstr = raw[e_shstrndx]
    if shstr[4] + shstr[5] > len(blob):
        fail(f"{label}: invalid section-name table")
    strtab = blob[shstr[4]:shstr[4] + shstr[5]]
    sections = {}
    for header in raw:
        if header[0] >= len(strtab):
            fail(f"{label}: invalid section name offset")
        end = strtab.find(b"\x00", header[0])
        if end < 0:
            fail(f"{label}: unterminated section name")
        name = strtab[header[0]:end].decode("latin1")
        offset, size = header[4], header[5]
        if offset + size > len(blob):
            fail(f"{label}: section {name} extends past end of file")
        sections[name] = (offset, size)
    return sections


def modinfo_values(section):
    fields = {}
    for part in section.split(b"\x00"):
        if b"=" not in part:
            continue
        key, value = part.split(b"=", 1)
        fields.setdefault(key.decode("latin1"), []).append(value.decode("latin1"))
    return fields


def read_modinfo_name(path):
    try:
        blob = path.read_bytes()
        sections = elf_sections(blob, str(path))
        offset, size = sections.get(".modinfo", (0, 0))
        fields = modinfo_values(blob[offset:offset + size])
        return fields.get("name", [""])[0]
    except (OSError, SystemExit):
        return ""


def signer_for(path, blob):
    tool = shutil.which("modinfo")
    if tool:
        result = subprocess.run(
            [tool, "-F", "signer", str(path)],
            text=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    if SIGNATURE_MARKER in blob[-1024:]:
        return "signed"
    return ""


def parse_module(path, relative_path):
    try:
        blob = path.read_bytes()
    except OSError as exc:
        fail(f"cannot read {path}: {exc}")
    sections = elf_sections(blob, str(path))
    if ".gnu.linkonce.this_module" not in sections:
        fail(f"{relative_path}: .gnu.linkonce.this_module is absent")
    if ".modinfo" not in sections:
        fail(f"{relative_path}: .modinfo is absent")
    offset, size = sections[".modinfo"]
    info = modinfo_values(blob[offset:offset + size])
    name = info.get("name", [""])[0]
    vermagic = info.get("vermagic", [""])[0]
    depends = [item for item in info.get("depends", [""])[0].split(",") if item]
    if not name:
        fail(f"{relative_path}: .modinfo name is absent")
    if not vermagic:
        fail(f"{relative_path}: .modinfo vermagic is absent")
    if name != canonical(path.stem):
        fail(f"{relative_path}: .modinfo name {name} does not match file name")

    versions = []
    if "__versions" in sections:
        offset, size = sections["__versions"]
        raw_versions = blob[offset:offset + size]
        if len(raw_versions) % VERSIONS_ENTRY:
            fail(f"{relative_path}: invalid __versions size {len(raw_versions)}")
        for off in range(0, len(raw_versions), VERSIONS_ENTRY):
            crc = struct.unpack_from("<Q", raw_versions, off)[0]
            symbol = raw_versions[off + 8:off + VERSIONS_ENTRY].split(b"\x00", 1)[0]
            if not symbol:
                fail(f"{relative_path}: empty symbol name in __versions")
            versions.append((symbol.decode("latin1"), crc))

    exports = set()
    if "__ksymtab_strings" in sections:
        offset, size = sections["__ksymtab_strings"]
        for item in blob[offset:offset + size].split(b"\x00"):
            if item:
                exports.add(item.decode("latin1"))

    return {
        "path": relative_path,
        "module_name": name,
        "vermagic": vermagic,
        "depends": depends,
        "license": info.get("license", [""])[0],
        "signer": signer_for(path, blob),
        "sha256": sha256(blob),
        "size": len(blob),
        "versions": versions,
        "exports": exports,
        "this_module_size": sections[".gnu.linkonce.this_module"][1],
    }


def read_symvers(paths):
    symbols = {}
    for path in paths:
        if not path.is_file():
            continue
        for line in path.read_text().splitlines():
            if not line.strip():
                continue
            parts = line.split("\t")
            if len(parts) < 2:
                fail(f"{path}: malformed Module.symvers line: {line!r}")
            try:
                crc = int(parts[0], 16)
            except ValueError:
                fail(f"{path}: bad CRC in Module.symvers: {line!r}")
            symbol = parts[1]
            if symbol in symbols and symbols[symbol] != crc:
                fail(f"{path}: conflicting CRCs for symbol {symbol}")
            symbols[symbol] = crc
    return symbols


def config_values(dist):
    path = dist / "kernel.config"
    if not path.is_file():
        fail(f"missing {path}")
    config = {}
    for line in path.read_text().splitlines():
        if line.startswith("CONFIG_") and "=" in line:
            key, value = line.split("=", 1)
            config[key] = value
    return config


def module_list(dist):
    """Return canonical module names from modules.order / modules.builtin."""
    names = set()
    builtin = set()
    for path, target in ((dist / "modules.order", names),
                         (dist / "modules.builtin", builtin)):
        if not path.is_file():
            continue
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line:
                continue
            item = Path(line)
            if item.suffix == ".o":
                item = item.with_suffix(".ko")
            if item.suffix == ".ko":
                target.add(canonical(item.stem))
    return names, builtin


def installed_tree(dist, release):
    """Map canonical in-tree module names to metadata from the same build."""
    root = dist / "aosp-kernel" / "lib" / "modules" / release
    modules = {}
    all_tsv = dist / "aosp-all-modules.tsv"
    if all_tsv.is_file():
        with all_tsv.open(newline="") as stream:
            rows = list(csv.DictReader(stream, delimiter="\t"))
        by_installed = {}
        for row in rows:
            if not row.get("module") or not row.get("installed_path"):
                continue
            key = canonical(Path(row["module"]).stem)
            by_installed[row["installed_path"]] = key
            modules[key] = {
                "installed_path": row["installed_path"],
                "dep_paths": [item for item in row.get("hard_dependencies", "").split(",") if item],
                "file": root / row["installed_path"],
            }
        for info in modules.values():
            info["dep_keys"] = []
            for dep_path in info["dep_paths"]:
                dep_key = by_installed.get(dep_path)
                if dep_key is None:
                    dep_key = canonical(Path(dep_path).stem)
                info["dep_keys"].append(dep_key)
        first_stage_load = dist / "aosp-first-stage" / "lib" / "modules" / "modules.load"
        first_stage = None
        if first_stage_load.is_file():
            first_stage = {
                canonical(Path(line.strip()).stem)
                for line in first_stage_load.read_text().splitlines() if line.strip()
            }
        return modules, first_stage

    depfile = root / "modules.dep"
    if depfile.is_file():
        for line in depfile.read_text().splitlines():
            if not line.strip():
                continue
            module, _, deps = line.partition(":")
            key = canonical(Path(module).stem)
            modules[key] = {
                "installed_path": module,
                "dep_paths": deps.split(),
                "dep_keys": [canonical(Path(item).stem) for item in deps.split()],
                "file": root / module,
            }
    return modules, None


def in_tree_closure(root_key, modules, builtin, label):
    ordered = []
    done = set()
    visiting = set()

    def visit(key):
        if key in done:
            return
        if key in visiting:
            fail(f"in-tree dependency cycle at {key}")
        if key not in modules:
            if key in builtin:
                return
            fail(f"{label}: missing same-build in-tree dependency {key}")
        visiting.add(key)
        for dep in modules[key].get("dep_keys", []):
            visit(dep)
        visiting.remove(key)
        done.add(key)
        ordered.append(key)

    visit(root_key)
    return ordered


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path, help="build output directory")
    parser.add_argument("--device-release", help="optional output of uname -r from the target device")
    parser.add_argument("--allow-unverified-external-crc", action="store_true",
                        help="allow CRCs from external module exports when vendor symvers is absent")
    args = parser.parse_args()
    dist = args.dist.resolve()
    vendor_dir = dist / "vendor-modules"
    if not dist.is_dir() or not vendor_dir.is_dir():
        fail(f"missing build output directory or {vendor_dir}")
    release_path = dist / "kernel.release"
    if not release_path.is_file():
        fail(f"missing {release_path}")
    release = release_path.read_text().strip()
    if not re.fullmatch(r"[A-Za-z0-9._+-]+", release):
        fail(f"invalid kernel release: {release!r}")

    config = config_values(dist)
    if config.get("CONFIG_MODVERSIONS") != "y":
        fail("CONFIG_MODVERSIONS is not enabled in kernel.config")
    sig_force = config.get("CONFIG_MODULE_SIG_FORCE") == "y"
    sig_all = config.get("CONFIG_MODULE_SIG_ALL") == "y"
    if args.device_release and args.device_release.strip() != release:
        fail(f"device release {args.device_release.strip()!r} does not match build {release!r}")

    # Collect and validate the expected compiled modules.
    found_service = {p.stem for p in vendor_dir.glob("*.ko")}
    if found_service != SERVICE_MODULES:
        missing = sorted(SERVICE_MODULES - found_service)
        extra = sorted(found_service - SERVICE_MODULES)
        fail(f"vendor-modules module set mismatch: missing={missing} extra={extra}")
    display = dist / "msm_drm.ko"
    if not display.is_file():
        fail(f"missing {display}")
    module_paths = {}
    for name in EXPECTED:
        path = display if name == "msm_drm" else vendor_dir / f"{name}.ko"
        if not path.is_file():
            fail(f"missing module file {path}")
        module_paths[name] = path

    records = {}
    for name in EXPECTED:
        path = module_paths[name]
        records[name] = parse_module(path, path.relative_to(dist).as_posix())

    # Full vermagic must match the same-build in-tree modules when available.
    expected_vermagic = None
    all_tsv = dist / "aosp-all-modules.tsv"
    if all_tsv.is_file():
        values = set()
        with all_tsv.open(newline="") as stream:
            for row in csv.DictReader(stream, delimiter="\t"):
                value = row.get("vermagic", "").strip()
                if value:
                    values.add(value)
        if len(values) != 1:
            fail("same-build in-tree modules have inconsistent vermagic values")
        expected_vermagic = values.pop()
    if expected_vermagic:
        for name, record in records.items():
            if record["vermagic"] != expected_vermagic:
                fail(f"{path_name(records, name)}: vermagic {record['vermagic']!r} "
                     f"does not match in-tree vermagic {expected_vermagic!r}")
    else:
        values = {record["vermagic"] for record in records.values()}
        if len(values) != 1:
            fail("service modules do not share one vermagic value")
        only = values.pop()
        if not only.startswith(release + " "):
            fail(f"vermagic {only!r} does not start with release {release!r}")
        for record in records.values():
            if not record["vermagic"].startswith(release + " "):
                fail(f"{record['path']}: vermagic does not match release {release}")

    # Resolve in-tree dependencies from the installed same-build tree.
    order_names, builtin_names = module_list(dist)
    tree_modules, first_stage = installed_tree(dist, release)
    if not tree_modules:
        for name in order_names:
            tree_modules[name] = {"installed_path": "", "dep_keys": [], "file": None}

    external_by_name = {record["module_name"]: name for name, record in records.items()}
    if len(external_by_name) != len(records):
        fail("duplicate module names in compiled service modules")

    graph = {}
    in_tree_raw = {}
    in_tree_resolved = {}
    prerequisites = []
    prerequisite_seen = set()
    for name in EXPECTED:
        record = records[name]
        record["external_depends"] = []
        record["in_tree_depends"] = []
        in_tree_raw[name] = []
        in_tree_resolved[name] = []
        for dep in record["depends"]:
            dep_canon = canonical(dep)
            if dep_canon in external_by_name:
                record["external_depends"].append(dep_canon)
                continue
            if dep_canon in tree_modules:
                record["in_tree_depends"].append(dep_canon)
                in_tree_raw[name].append(dep)
                in_tree_resolved[name].append(dep_canon)
                closure = in_tree_closure(dep_canon, tree_modules, builtin_names,
                                          f"{record['path']} dependency {dep}")
                for item in closure:
                    if item not in prerequisite_seen:
                        prerequisite_seen.add(item)
                        prerequisites.append(item)
            elif dep_canon in builtin_names:
                continue
            else:
                fail(f"{record['path']}: dependency {dep} is not a service module, "
                     f"an installed in-tree module, or built-in")
        graph[name] = record["external_depends"]

    # Topological order, deterministic and dependency-first.
    remaining = set(EXPECTED)
    load_order = []
    while remaining:
        ready = [name for name in EXPECTED
                 if name in remaining and all(dep in load_order for dep in graph[name])]
        if not ready:
            fail("service module dependency cycle or unresolved dependency")
        chosen = ready[0]
        load_order.append(chosen)
        remaining.remove(chosen)
    if load_order[-1] != "msm_drm":
        fail("msm_drm.ko did not resolve to the final load-order position")

    # CRC check from __versions against same-build Module.symvers plus vendor symvers.
    symvers_paths = [dist / "Module.symvers"]
    vendor_symvers = vendor_dir / "op13-vendor.symvers"
    if vendor_symvers.is_file():
        symvers_paths.append(vendor_symvers)
    symvers = read_symvers(symvers_paths)
    if not symvers:
        fail("empty Module.symvers set")
    exported = set()
    for record in records.values():
        exported.update(record["exports"])
    crc_checked = 0
    unverified_external = 0
    crc_counts = {}
    for name in EXPECTED:
        count = 0
        for symbol, crc in records[name]["versions"]:
            if symbol not in symvers:
                if args.allow_unverified_external_crc and symbol in exported:
                    unverified_external += 1
                    continue
                fail(f"{records[name]['path']}: no same-build CRC for symbol {symbol}")
            if symvers[symbol] != crc:
                fail(f"{records[name]['path']}: CRC mismatch for {symbol}: "
                     f"{crc:#x} != {symvers[symbol]:#x}")
            count += 1
            crc_checked += 1
        crc_counts[name] = count
    if unverified_external and not vendor_symvers.is_file():
        # Kept as a warning for old artifacts; build.sh always copies vendor symvers.
        pass

    unsigned = [records[name]["path"] for name in load_order if not records[name]["signer"]]
    signer_required = sig_force
    if signer_required and unsigned:
        fail("CONFIG_MODULE_SIG_FORCE is enabled and service modules are unsigned: "
             + ", ".join(unsigned))

    # Build in-tree prerequisite report rows in dependency-first order.
    prereq_rows = []
    for key in prerequisites:
        info = tree_modules.get(key, {})
        path = info.get("file")
        actual_name = read_modinfo_name(path) if path and path.is_file() else ""
        if not actual_name:
            actual_name = key
        if first_stage is None:
            first_state = "unknown"
        elif key in first_stage or actual_name in first_stage:
            first_state = "yes"
        else:
            first_state = "no"
        prereq_rows.append({
            "module_name": actual_name,
            "dependency_key": key,
            "first_stage": first_state,
            "installed_path": info.get("installed_path", ""),
        })
    prereq_names = [row["module_name"] for row in prereq_rows]

    warnings = []
    if unsigned and not sig_force:
        warnings.append(
            "External modules are unsigned; CONFIG_MODULE_SIG_FORCE is not set, "
            "so the kernel may taint itself when they load.")
    if sig_all and unsigned:
        warnings.append(
            "CONFIG_MODULE_SIG_ALL is set, but external modules were built with "
            "the external-module target and have no signature.")
    if unverified_external:
        warnings.append(
            f"{unverified_external} external-module-export CRC(s) were not checked "
            "because vendor-modules/op13-vendor.symvers is absent.")
    if first_stage is not None:
        missing_first = [row["module_name"] for row in prereq_rows if row["first_stage"] == "no"]
        if missing_first:
            warnings.append(
                "In-tree prerequisites not in the packaged first-stage load list: "
                + ", ".join(missing_first))

    # Reports.
    modules_tsv = vendor_dir / "modules.tsv"
    with modules_tsv.open("w", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(["order", "module_path", "module_name", "sha256", "size",
                         "vermagic", "signer", "depends", "external_depends",
                         "in_tree_depends", "crc_symbols_checked"])
        for index, name in enumerate(load_order, 1):
            record = records[name]
            writer.writerow([
                index, record["path"], record["module_name"], record["sha256"],
                record["size"], record["vermagic"], record["signer"],
                ",".join(record["depends"]), ",".join(record["external_depends"]),
                ",".join(record["in_tree_depends"]), crc_counts[name],
            ])

    with (vendor_dir / "in-tree-prerequisites.tsv").open("w", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(["order", "module_name", "dependency_key", "first_stage", "installed_path"])
        for index, row in enumerate(prereq_rows, 1):
            writer.writerow([index, row["module_name"], row["dependency_key"],
                             row["first_stage"], row["installed_path"]])

    load_order_lines = [
        "# OnePlus service modules and msm_drm.ko dependency-first load order",
        f"# release={release}",
        f"# vermagic={expected_vermagic or records['msm_drm']['vermagic']}",
        "# Load these in-tree prerequisites first (in the matching first-stage boot):",
        "#   " + (" ".join(prereq_names) if prereq_names else "(none)"),
        "# External modules:",
    ]
    load_order_lines.extend(records[name]["path"] for name in load_order)
    (vendor_dir / "load-order.txt").write_text("\n".join(load_order_lines) + "\n")

    with (vendor_dir / "device-manifest.tsv").open("w", newline="") as stream:
        stream.write(f"# release={release}\n")
        stream.write(f"# vermagic={expected_vermagic or records['msm_drm']['vermagic']}\n")
        stream.write(f"# prerequisites={','.join(prereq_names)}\n")
        stream.write(f"# sig_force={1 if sig_force else 0}\n")
        stream.write(f"# unsigned={','.join(unsigned)}\n")
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(["order", "module_path", "module_name", "sha256",
                         "vermagic", "signer", "size"])
        for index, name in enumerate(load_order, 1):
            record = records[name]
            writer.writerow([index, record["path"], record["module_name"],
                             record["sha256"], record["vermagic"],
                             record["signer"], record["size"]])

    report = {
        "kernel_release": release,
        "expected_vermagic": expected_vermagic or records["msm_drm"]["vermagic"],
        "vermagic_check": "full-in-tree-match" if expected_vermagic else "release-prefix",
        "vermagic_mismatches": 0,
        "module_count": len(load_order),
        "modules": [
            {
                "order": index,
                "module_path": records[name]["path"],
                "module_name": records[name]["module_name"],
                "sha256": records[name]["sha256"],
                "size": records[name]["size"],
                "vermagic": records[name]["vermagic"],
                "signer": records[name]["signer"],
                "depends": records[name]["depends"],
                "external_depends": records[name]["external_depends"],
                "in_tree_depends": records[name]["in_tree_depends"],
                "crc_symbols_checked": crc_counts[name],
            }
            for index, name in enumerate(load_order, 1)
        ],
        "load_order": [records[name]["path"] for name in load_order],
        "in_tree_prerequisites": prereq_rows,
        "crc_symbols_checked": crc_checked,
        "unverified_external_crc": unverified_external,
        "crc_mismatches": 0,
        "module_sig_force": sig_force,
        "module_sig_all": sig_all,
        "signed_modules": [records[name]["path"] for name in load_order
                           if records[name]["signer"]],
        "unsigned_modules": unsigned,
        "device_release_checked": args.device_release.strip() if args.device_release else None,
        "warnings": warnings,
        "device_test": {
            "script": "vendor-modules/device-module-check.sh",
            "default_mode": "check-only",
            "load_flag": "--load",
            "module_loaded_on_device": False,
        },
        "limitations": [
            "This verifies same-build metadata, CRCs, and files before loading.",
            "It does not prove probe success, hardware behavior, or SELinux policy.",
            "Unsigned external modules can taint a kernel without MODULE_SIG_FORCE.",
        ],
    }
    (vendor_dir / "service-modules.json").write_text(json.dumps(report, indent=2) + "\n")

    print(f"Service module verification: {len(load_order)} modules, release {release}")
    print(f"Vermagic check: {report['vermagic_check']}")
    print(f"CRC symbols checked: {crc_checked}, mismatches: 0"
          + (f", unverified external: {unverified_external}" if unverified_external else ""))
    print("Signing: " + (f"{len(unsigned)} unsigned module(s); CONFIG_MODULE_SIG_FORCE="
                         f"{'y' if sig_force else 'not set'}" if unsigned else "all signed"))
    print("In-tree prerequisites: " + (", ".join(prereq_names) if prereq_names else "(none)"))
    print("Load order:")
    for index, name in enumerate(load_order, 1):
        print(f"  {index}. {records[name]['path']} ({records[name]['module_name']})")
    print(f"Reports: {modules_tsv}, {vendor_dir / 'load-order.txt'}, "
          f"{vendor_dir / 'device-manifest.tsv'}, {vendor_dir / 'service-modules.json'}")
    for warning in warnings:
        print("Warning: " + warning)


def path_name(records, name):
    return records[name]["path"]


if __name__ == "__main__":
    main()
