#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check raw Dodge pstore files, or save logs with an already authorized adb."""

import argparse
from pathlib import Path
import subprocess
import sys


SAMPLE = (b"DODGE-RAMCHECK:v1:0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
          b"abcdefghijklmnopqrstuvwxyz~U~U~U~U\n")
ANCHORS = {
    "ramcheck": SAMPLE,
    "QSEECOMD": b"QSEECOMD: \0smcinvoke: retry_count=",
    "SMMU": b"arm-smmu 15000000.apps-smmu: Unhandled context fault",
}


def measure(data, pattern):
    """Estimate directional errors only on likely copies of a known string."""
    width = len(pattern)
    if len(data) < width:
        return (0, 0, 0)
    expected = int.from_bytes(pattern, "little")
    ones = expected.bit_count()
    zeros = 8 * width - ones
    # A damaged ring cursor can split a record across the two file ends.
    ring = data + data[:width - 1]
    count = lost = gained = 0
    i = 0
    while i < len(data):
        actual = int.from_bytes(ring[i:i + width], "little")
        extra = (actual & ~expected).bit_count()
        missing = (expected & ~actual).bit_count()
        # Empirical limits for the asymmetric damage seen on dodge. Reject
        # blank windows, unrelated text and random data. This is no decoder.
        if extra <= zeros // 18 and missing <= ones // 2:
            count += 1
            lost += missing
            gained += extra
            i += width
        else:
            i += 1
    return count, lost, gained


def report(path):
    data = path.read_bytes()
    print(f"{path} ({len(data)} bytes)")
    found = False
    for tag, pattern in ANCHORS.items():
        count, lost, gained = measure(data, pattern)
        if not count:
            continue
        ones = int.from_bytes(pattern, "little").bit_count()
        zeros = len(pattern) * 8 - ones
        print(f"  {tag} matches={count}  "
              f"1->0={lost / (ones * count):.2%}  "
              f"0->1={gained / (zeros * count):.2%}")
        found = True
    if not found:
        print("  No recognizable sample. Retention unknown.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--pull", type=Path, metavar="NEW_DIR",
                      help="save and check /sys/fs/pstore from recovery")
    mode.add_argument("--live", type=Path, metavar="NEW_FILE",
                      help="wait for adb and stream dmesg -w until disconnect or Ctrl+C")
    parser.add_argument("files", nargs="*", type=Path, help="raw pstore files")
    args = parser.parse_args()
    if bool(args.files) == bool(args.pull or args.live):
        parser.error("choose input files, --pull or --live")
    if args.live:
        with args.live.open("xb") as stream:
            subprocess.run(["adb", "wait-for-device"], check=True)
            proc = subprocess.run(["adb", "shell", "-T", "dmesg", "-w"], stdout=stream)
        if proc.returncode or not args.live.stat().st_size:
            sys.exit("Live stream stopped or unavailable. Check adb permissions and output.")
        return
    if args.pull:
        args.pull.mkdir(parents=True, exist_ok=False)
        subprocess.run(["adb", "pull", "/sys/fs/pstore", str(args.pull)], check=True)
        args.files = sorted(p for p in args.pull.rglob("*ramoops*") if p.is_file())
        if not args.files:
            sys.exit("No ramoops files in the recovery snapshot.")
    for path in args.files:
        report(path)


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
