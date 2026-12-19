#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Prepare same-build AOSP kernel and first-stage ramdisk module inputs.

This never accesses a device or constructs/flashes a partition image.
"""
import argparse
import csv
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


def module_path(raw):
    path = Path(raw)
    if path.is_absolute() or ".." in path.parts or path.suffix != ".ko":
        raise SystemExit(f"Invalid module path {raw}")
    return path


def release_string(out):
    release = (out / "include/config/kernel.release").read_text().strip()
    if not re.fullmatch(r"[A-Za-z0-9._+-]+", release):
        raise SystemExit(f"Unexpected kernel release: {release}")
    return release


def read_graph(package):
    graph = {}
    with (package / "dependencies.tsv").open() as f:
        for row in csv.DictReader(f, delimiter="\t"):
            path = module_path(row["module"])
            if path in graph:
                raise SystemExit(f"Duplicate dependency row: {path}")
            graph[path] = [module_path(x) for x in row["hard_dependencies"].split(",") if x]
    return graph


def first_stage(package):
    graph = read_graph(package)
    roots = []
    with (package / "first-stage-roots.tsv").open() as f:
        for row in csv.DictReader(f, delimiter="\t"):
            if row["status"] == "module":
                roots.append(module_path(row["module"]))
            elif row["status"] != "built-in":
                raise SystemExit(f"Invalid first stage status: {row}")
    visiting, done, ordered = set(), set(), []

    def visit(path):
        if path in done:
            return
        if path in visiting:
            raise SystemExit(f"First-stage dependency cycle: {path}")
        if path not in graph:
            raise SystemExit(f"First-stage dependency absent: {path}")
        visiting.add(path)
        for dep in graph[path]:
            visit(dep)
        visiting.remove(path)
        done.add(path)
        ordered.append(path)

    for root in roots:
        visit(root)
    if not roots or not ordered:
        raise SystemExit("Empty first-stage module set")
    names = [p.name.replace("-", "_") for p in ordered]
    if len(set(names)) != len(names):
        raise SystemExit("Ambiguous flat first-stage module names")
    return ordered


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            sha.update(block)
    return sha.hexdigest()


def depmod(root, release, out, report):
    result = subprocess.run(
        ["depmod", "-b", str(root), "-F", str(out / "System.map"), "-e", release],
        text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    report.write_text(result.stdout)
    if result.returncode or re.search(
            r"needs unknown symbol|disagrees about version|ERROR:", result.stdout, re.I):
        raise SystemExit(f"depmod validation failed; see {report}")
    directory = root / "lib/modules" / release
    if not (directory / "modules.dep").is_file():
        raise SystemExit("depmod did not generate modules.dep")


def installed_manifest(out, dist, installed, release):
    """Validate the entire uncompressed same-build module set and hard graph."""
    expected = {Path("kernel") / module_path(str(Path(line).with_suffix(".ko")))
                for line in (out / "modules.order").read_text().splitlines() if line}
    actual = {p.relative_to(installed) for p in installed.rglob("*.ko")}
    if expected != actual:
        raise SystemExit("Installed module set differs from Kbuild modules.order: "
                         f"missing={sorted(expected - actual)}, extra={sorted(actual - expected)}")
    names = [p.name.replace("-", "_") for p in actual]
    if len(names) != len(set(names)):
        raise SystemExit("Ambiguous installed module names")
    graph = {}
    for line in (installed / "modules.dep").read_text().splitlines():
        module, colon, dependencies = line.partition(":")
        path = module_path(module)
        deps = [module_path(dep) for dep in dependencies.split()]
        if not colon or path in graph or path not in actual or set(deps) - actual:
            raise SystemExit(f"Invalid installed modules.dep row: {line}")
        graph[path] = deps
    if set(graph) != actual:
        raise SystemExit("Incomplete installed modules.dep")
    config = set((out / ".config").read_text().splitlines())
    require_signer = bool(config & {"CONFIG_MODULE_SIG_FORCE=y", "CONFIG_MODULE_SIG_ALL=y"})
    metadata = {}
    for path in sorted(actual):
        source = installed / path
        if source.is_symlink() or not source.resolve().is_relative_to(installed.resolve()):
            raise SystemExit(f"Invalid installed module file: {path}")
        vermagic = subprocess.check_output(["modinfo", "-F", "vermagic", source],
                                           text=True).strip()
        if not vermagic or vermagic.split()[0] != release:
            raise SystemExit(f"Wrong module release: {path}: {vermagic}")
        signer = subprocess.check_output(["modinfo", "-F", "signer", source],
                                         text=True).strip()
        if require_signer and not signer:
            raise SystemExit(f"Required module signature missing: {path}")
        metadata[path] = (digest(source), vermagic, signer)
    with (dist / "aosp-all-modules.tsv").open("w") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(["module", "installed_path", "sha256", "vermagic", "signer",
                         "hard_dependencies"])
        for path, info in metadata.items():
            writer.writerow([path.name, path.as_posix(), *info,
                             ",".join(dep.as_posix() for dep in graph[path])])
    return metadata


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("dist", type=Path)
    parser.add_argument("install_root", type=Path)
    args = parser.parse_args()
    out, dist, root = args.out.resolve(), args.dist.resolve(), args.install_root.resolve()
    release = release_string(out)
    installed = root / "lib/modules" / release
    if not installed.is_dir():
        raise SystemExit(f"No same-build installed modules: {installed}")

    # Kbuild creates host-only build/source symlinks. They must not be in
    # the AOSP inputs. Leave all module signatures and data untouched.
    for name in ("build", "source"):
        host_link = installed / name
        if host_link.is_symlink():
            host_link.unlink()
    depmod(root, release, out, dist / "aosp-all-depmod.log")
    metadata = installed_manifest(out, dist, installed, release)
    package = dist / "storage-modules"
    ordered = first_stage(package)
    dest = dist / "aosp-first-stage" / "lib/modules"
    with tempfile.TemporaryDirectory(prefix="dodge-first-stage-", dir=dist) as temp:
        stage = Path(temp)
        flat = stage / "lib/modules" / release
        flat.mkdir(parents=True)
        rows = []
        for path in ordered:
            # Kbuild modules_install signs/strips in the correct order;
            # use that output, not intermediate .ko files.
            source = installed / "kernel" / path
            selected = package / path
            if not source.is_file() or not selected.is_file():
                raise SystemExit(f"Missing installed first-stage module {path}")
            sha, vermagic, signer = metadata[Path("kernel") / path]
            if sha != digest(selected):
                raise SystemExit(f"Module package differs from modules_install: {path}")
            shutil.copyfile(source, flat / path.name)
            rows.append((path.name, path.as_posix(), sha, vermagic, signer))

        for name in ("modules.builtin", "modules.builtin.modinfo"):
            shutil.copyfile(out / name, flat / name)
        (flat / "modules.order").write_text("".join(p.name + "\n" for p in ordered))
        depmod(stage, release, out, dist / "aosp-first-stage-depmod.log")
        # AOSP's vendor ramdisk uses a flat /lib/modules and text modules.load.
        (flat / "modules.load").write_text("".join(p.name + "\n" for p in ordered))
        shutil.copytree(flat, dest)
        with (dist / "aosp-first-stage-modules.tsv").open("w") as f:
            writer = csv.writer(f, delimiter="\t", lineterminator="\n")
            writer.writerow(["module", "source", "sha256", "vermagic", "signer"])
            writer.writerows(rows)

    # Check the flat directory after relocation; absolute or missing entries
    # would otherwise produce a first-stage loading failure.
    for line in (dest / "modules.dep").read_text().splitlines():
        module, _, deps = line.partition(":")
        for item in [module, *deps.split()]:
            entry = module_path(item)
            if len(entry.parts) != 1 or not (dest / entry).is_file():
                raise SystemExit(f"Invalid relocated modules.dep entry: {item}")
    print(f"AOSP first-stage inputs: {len(ordered)} modules, {release}")
    print("ROM and device-specific external modules are still required before boot.")


if __name__ == "__main__":
    main()
