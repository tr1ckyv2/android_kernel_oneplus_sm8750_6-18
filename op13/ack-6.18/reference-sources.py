#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Cache pinned OnePlus hardware source inputs. Never execute the inputs."""
import argparse
import fcntl
import json
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent


def git(root, *args, capture=False):
    result = subprocess.run(["git", "-C", str(root), *args], check=True,
                            text=True, stdout=subprocess.PIPE if capture else None)
    return result.stdout.strip() if capture else None


def verify(root, entry, *, check_files=True):
    if git(root, "rev-parse", "HEAD", capture=True) != entry["commit"]:
        raise SystemExit(f"Unexpected source revision: {root}")
    # The cache is a read-only reference for port development.
    if git(root, "status", "--porcelain", capture=True):
        raise SystemExit(f"Reference worktree has local changes: {root}")
    for path in entry["required"] if check_files else ():
        if not (root / path).is_file():
            raise SystemExit(f"Missing expected hardware source: {root / path}")


def prepare(cache, entry):
    component, revision = entry["component"], entry["commit"]
    if not re.fullmatch(r"[a-z0-9-]+", component) or not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise SystemExit("Invalid reference source manifest")
    if not re.fullmatch(r"OnePlusOSS/[A-Za-z0-9_]+", entry["repository"]):
        raise SystemExit("Unexpected hardware source origin")
    url = "https://github.com/" + entry["repository"] + ".git"
    root = cache / f"{component}-{revision}"
    if root.exists():
        if git(root, "remote", "get-url", "origin", capture=True) != url:
            raise SystemExit(f"Unexpected source origin: {root}")
        verify(root, entry, check_files=False)
        selected = git(root, "sparse-checkout", "list", capture=True).splitlines()
        if set(selected) != set(entry["paths"]):
            git(root, "sparse-checkout", "set", "--", *entry["paths"])
        verify(root, entry)
        print(f"Reusing {component} at {revision}", flush=True)
        return root
    print(f"Caching {component} at {revision}", flush=True)
    with tempfile.TemporaryDirectory(prefix=".reference-", dir=cache) as temp:
        checkout = Path(temp) / "source"
        checkout.mkdir()
        git(checkout, "init", "-q")
        git(checkout, "remote", "add", "origin", url)
        git(checkout, "config", "remote.origin.promisor", "true")
        git(checkout, "config", "remote.origin.partialclonefilter", "blob:none")
        git(checkout, "sparse-checkout", "init", "--cone")
        git(checkout, "sparse-checkout", "set", "--", *entry["paths"])
        git(checkout, "-c", "http.version=HTTP/1.1", "fetch", "--depth=1",
            "--no-tags", "--filter=blob:none", "origin", revision)
        git(checkout, "checkout", "-q", "--detach", "FETCH_HEAD")
        verify(checkout, entry)
        checkout.rename(root)
    return root


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    manifest = json.loads((HERE / "reference-sources.json").read_text())
    cache = args.cache.resolve()
    cache.mkdir(parents=True, exist_ok=True)
    with (cache / ".lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        rows = ["component\trepository\trevision\tstatus"]
        for entry in manifest["sources"]:
            prepare(cache, entry)
            rows.append("\t".join([entry["component"], entry["repository"],
                                    entry["commit"], "verified-reference"]))
        args.report.write_text("\n".join(rows) + "\n")


if __name__ == "__main__":
    main()
