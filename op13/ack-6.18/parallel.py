#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Select Kbuild concurrency and report CPU seconds per wall second."""
import os
from pathlib import Path
import resource
import subprocess
import sys
import time


def plan(cpus, available_kib, requested):
    if requested == "auto":
        desired = cpus + cpus // 3
    elif requested in {str(n) for n in range(1, 13)}:
        desired = int(requested)
    else:
        raise ValueError("BUILD_JOBS must be auto or 1..12")
    # Keep the existing 2 GiB per job safeguard. Never pass -j0.
    return max(1, min(desired, cpus * 2, available_kib // 2097152))


def report(message):
    print(message, file=sys.stderr, flush=True)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as stream:
            print("- " + message, file=stream)


def main():
    cpus = int(subprocess.check_output(["nproc"], text=True))
    if len(sys.argv) == 1:
        available = next(int(line.split()[1]) for line in Path("/proc/meminfo").read_text()
                         .splitlines() if line.startswith("MemAvailable:"))
        requested = os.environ.get("BUILD_JOBS") or "auto"
        jobs = plan(cpus, available, requested)
        report(f"{cpus} visible CPUs, {available/1048576:.1f} GiB available, "
               f"requested {requested}, using make -j{jobs}")
        print(jobs)
        return
    phase, *cmd = sys.argv[1:]
    start = time.monotonic()
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    rc = subprocess.call(cmd)
    wall = max(time.monotonic() - start, 0.001)
    end = resource.getrusage(resource.RUSAGE_CHILDREN)
    avg = (end.ru_utime + end.ru_stime - usage.ru_utime - usage.ru_stime) / wall
    report(f"{phase} took {wall:.1f}s, averaged {avg:.2f} of {cpus} CPUs "
           f"({100*avg/cpus:.1f}%), exit {rc}")
    sys.exit(rc if rc >= 0 else 128 - rc)


if __name__ == "__main__":
    main()
