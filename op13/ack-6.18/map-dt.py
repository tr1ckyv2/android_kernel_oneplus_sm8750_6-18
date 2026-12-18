#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compile base and overlay consumers against the same ACK provider IDs."""
from pathlib import Path
import re
import sys

lineage = Path(__file__).resolve().parents[2]
ack, out = map(Path, sys.argv[1:])
root = Path('include/dt-bindings')
header = ['/* SPDX-License-Identifier: GPL-2.0-only */']


def ids(path):
    return {k: int(v) for k, v in re.findall(
        r'^#define[ \t]+((?:GCC|MASTER|SLAVE)_\w+)[ \t]+(\d+)\s*$',
        path.read_text(), re.M)}


for vendor, upstream in [
    ('clock/qcom,gcc-sun.h', 'clock/qcom,sm8750-gcc.h'),
    ('interconnect/qcom,sun.h', 'interconnect/qcom,sm8750-rpmh.h'),
]:
    old, new = ids(lineage / root / vendor), ids(ack / root / upstream)
    # Camera, display and PCIe offload voters use a separate ID space.
    # Never reassign them to the AP voter just to make a path resolve.
    shared = {k for k, v in old.items() if v < 1000}
    if not shared or shared - new.keys():
        raise SystemExit(f'Unmapped AP bindings in {vendor}: {shared - new.keys()}')
    header.append(f'#include <dt-bindings/{vendor}>')
    changes = 0
    for key in sorted(shared):
        if old[key] != new[key]:
            header.extend([f'#undef {key}', f'#define {key} {new[key]}'])
            changes += 1
    print(f'{vendor}: checked {len(shared)} AP IDs, translated {changes}')
(out / 'dodge-bindings.h').write_text('\n'.join(header) + '\n')
