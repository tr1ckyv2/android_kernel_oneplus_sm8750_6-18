#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Find candidate driver sources for DT compatibles. No runtime claims."""
from collections import defaultdict
from pathlib import Path
import argparse
import csv
import hashlib
import json
import os
import tempfile
import re
import struct
import sys

def collect(tree, variants):
    data = tree.read_bytes()
    magic, size, pos, strings = struct.unpack_from(">4I", data)
    if magic != 0xd00dfeed or size > len(data):
        raise ValueError(f"Invalid FDT {tree}")
    while pos < size:
        tag, = struct.unpack_from(">I", data, pos)
        pos += 4
        if tag == 1:  # FDT_BEGIN_NODE
            pos = (data.index(b"\0", pos) + 4) & ~3
        elif tag == 3:  # FDT_PROP
            length, offset = struct.unpack_from(">2I", data, pos)
            pos += 8
            if data.startswith(b"compatible\0", strings + offset):
                for raw in data[pos:pos + length].split(b"\0"):
                    if raw:
                        variants[raw.decode(errors="replace")].add(tree.name)
            pos = (pos + length + 3) & ~3
        elif tag == 9:
            return
        elif tag not in (2, 4):
            raise ValueError(f"Unexpected FDT token {tag} in {tree}")
    raise ValueError(f"Unterminated FDT {tree}")


def drivers(root, wanted=None):
    pattern = re.compile(rb'\.compatible\s*=\s*"([^"]+)"')
    hits = defaultdict(set)
    for suffix in ("*.c", "*.h"):
        for path in root.rglob(suffix):
            if path.is_symlink() or not path.is_file():
                continue
            for token in pattern.findall(path.read_bytes()):
                name = token.decode(errors="replace")
                if wanted is None or name in wanted:
                    hits[name].add(str(path.relative_to(root)))
    return hits


def reference_index(cache, entry, variants):
    name, commit = entry["component"], entry["commit"]
    root = cache / f"{name}-{commit}"
    search = root / ("drivers" if name.endswith("-soc") else "vendor")
    if not search.is_dir():
        raise SystemExit(f"Missing reference source directory {search}")
    # Immutable source commits make the literal-compatible index reusable.
    scope = hashlib.sha256("\n".join(sorted(entry["paths"])).encode()).hexdigest()[:16]
    index = cache / f"{name}-{commit}-{scope}-compat-v1.json"
    if index.is_file():
        raw = json.loads(index.read_text())
    else:
        raw = {compat: sorted(paths) for compat, paths in drivers(search).items()}
        with tempfile.NamedTemporaryFile(mode="w", dir=cache, delete=False) as tmp:
            json.dump(raw, tmp, sort_keys=True)
            temporary = tmp.name
        os.replace(temporary, index)
    return {compat: raw.get(compat, []) for compat in variants}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ack", type=Path)
    parser.add_argument("trees", type=Path)
    parser.add_argument("--lineage", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--reference-cache", type=Path)
    args = parser.parse_args()
    variants = defaultdict(set)
    for tree in sorted(args.trees.glob("*.dtb*")):
        if tree.suffix in (".dtb", ".dtbo"):
            collect(tree, variants)
    if not variants:
        raise SystemExit("No DT compatibles found")
    roots = {"ack": args.ack / "drivers", "lineage": args.lineage / "drivers",
             "vendor": args.lineage.with_name(args.lineage.name + "-modules")}
    candidates = {key: drivers(root, variants) for key, root in roots.items() if root.is_dir()}
    if args.reference_cache:
        manifest = json.loads(Path(__file__).with_name("reference-sources.json").read_text())
        for entry in manifest["sources"]:
            candidates[entry["component"]] = reference_index(args.reference_cache, entry, variants)
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(["compatible", "trees", *candidates])
    for name in sorted(variants):
        writer.writerow([name, ",".join(sorted(variants[name])),
                         *[" ".join(sorted(hits[name])) for hits in candidates.values()]])


if __name__ == "__main__":
    main()
