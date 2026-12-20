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
# Include only the domain indices. The vendor level header remains in use.
domains = (ack / root / "power/qcom,rpmhpd.h").read_text()
for key in ("RPMHPD_CX", "RPMHPD_MX", "RPMHPD_MMCX", "RPMHPD_MXC"):
    match = re.search(rf"^#define\s+{key}\s+(\d+)$", domains, re.M)
    if not match:
        raise SystemExit(f"Missing ACK power domain {key}")
    header.append(f"#define {key} {match[1]}")

(out / 'dodge-bindings.h').write_text('\n'.join(header) + '\n')


# The Sun AP providers share consumers across multiple include files. Switch
# their specifier width and all consumers together, preserving offload IDs.
def tag_path(match):
    path = match[0]
    endpoints = re.findall(r'&\w+\s+(?:MASTER|SLAVE)_\w+', path)
    if len(endpoints) != 2 or path.count('&') != 2:
        raise SystemExit(f"Unexpected Sun ICC path {path}")
    tag = ('QCOM_ICC_TAG_ACTIVE_ONLY' if 'SLAVE_UFS_MEM_CFG' in path
           else 'QCOM_ICC_TAG_ALWAYS')
    return re.sub(r'\b(?:MASTER|SLAVE)_\w+', lambda m: f'{m[0]} {tag}', path)


def tag_links(match):
    value = match[0]
    tagged = re.sub(r'<[^<>]+>', tag_path, value)
    if tagged == value:
        raise SystemExit(f"Untranslated Sun ICC links {value}")
    return tagged


for name in ('sun', 'sun-qupv3', 'sun-thermal', 'sun-usb', 'sun-pcie', 'msm-arm-smmu-sun'):
    path = out / 'qcom' / (name + '.dtsi')
    data = path.read_text()
    if name == 'sun':
        data, count = re.subn(r'#interconnect-cells\s*=\s*<1>;', '#interconnect-cells = <2>;', data)
        if count != 14:
            raise SystemExit(f'Expected 14 Sun ICC providers, found {count}')
        # The ACK provider has a single AP BCM voter. Vendor CRM and camera
        # endpoints must not become dependencies of AP storage or SCM.
        data = re.sub(r'qcom,bcm-voter-names\s*=\s*"hlos"[^;]*;', '', data)
        data = re.sub(r'qcom,bcm-voters\s*=\s*<&apps_bcm_voter>[^;]*;',
                      'qcom,bcm-voters = <&apps_bcm_voter>;', data)
    data, count = re.subn(r'\binterconnects\s*=[^;]+;', tag_links, data)
    if not count:
        raise SystemExit(f'No Sun ICC consumers in {name}')
    path.write_text(data)
