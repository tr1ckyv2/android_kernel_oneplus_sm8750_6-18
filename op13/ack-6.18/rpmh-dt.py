#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Place Sun RPMh regulator nodes directly under apps_rsc.

ACK 6.18 rpmh-rsc calls devm_of_platform_populate(&pdev->dev) with the
strict default match table.  Only direct children of apps_rsc with a
compatible become platform devices; the vendor drv@2 container has no
compatible and is not populated.  Keep the vendor sources untouched and
move every regulator block in the staged device-tree tree.
"""
from pathlib import Path
import re
import sys

root = Path(sys.argv[1])
if not re.search(r"(?m)^\s*apps_rsc\s*:",
                 (root / "qcom/sun.dtsi").read_text(encoding="utf-8")):
    raise SystemExit("apps_rsc label missing from qcom/sun.dtsi")
node_pattern = re.compile(
    r"(?m)^\s*(?:[A-Za-z_]\w*:\s*)*rpmh-regulator-[A-Za-z0-9_-]+\s*\{")
files = (
    "qcom/sun-regulators.dtsi",
    "oplus/sensor/dodge-sensor-23821.dtsi",
    "oplus/sensor/dodge-sensor-23821-T0.dtsi",
)
for relative in files:
    path = root / relative
    source = path.read_text(encoding="utf-8")
    nodes = node_pattern.findall(source)
    if not nodes:
        raise SystemExit(f"No RPMh regulator nodes in {relative}")
    if source.count("&apps_rsc_drv2 {") != 1:
        raise SystemExit(f"Expected one &apps_rsc_drv2 block in {relative}")
    result = source.replace("&apps_rsc_drv2 {", "&apps_rsc {")
    if "&apps_rsc_drv2" in result:
        raise SystemExit(f"Unexpected remaining &apps_rsc_drv2 in {relative}")
    path.write_text(result, encoding="utf-8")
    print(f"{relative}: moved {len(nodes)} RPMh regulator nodes under apps_rsc")
