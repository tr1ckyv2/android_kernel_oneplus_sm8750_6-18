#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Translate the private Sun QUP copy to the SM8750 GENI and GPI bindings."""
from pathlib import Path
import re
import sys

root = Path(sys.argv[1])
path = root / "qcom/sun-qupv3.dtsi"
source = path.read_text()
for n in (1, 2):
    start = source.index(f"gpi_dma{n}:")
    end = source.index("};", start)
    node = source[start:end]
    for key in ("qcom,max-num-gpii = <12>", "qcom,gpii-mask = <0x1e>", "#dma-cells = <5>"):
        if key not in node:
            raise SystemExit(f"Unexpected GPI {n} binding: {key}")
    node = node.replace('"qcom,gpi-dma"', '"qcom,sm8750-gpi-dma", "qcom,sm6350-gpi-dma"')
    node = node.replace("qcom,max-num-gpii", "dma-channels").replace("qcom,gpii-mask", "dma-channel-mask")
    source = source[:start] + node.replace("#dma-cells = <5>", "#dma-cells = <3>") + source[end:]

# ACK takes direction, SE and protocol. Ring sizing and vendor flags are not cells.
source, count = re.subn(r'(<&gpi_dma[12]\s+[01]\s+\d+\s+\d+)\s+\d+\s+\d+>', r'\1>', source)
if count != 72:
    raise SystemExit(f"Unexpected Sun DMA tuple count: {count}")
prefix, hub = source.split("qupv3_0_i2c_hub:", 1)
for old, new in [("i2c-geni", "geni-i2c"), ("spi-geni", "geni-spi"),
                 ("msm-geni-serial-hs", "geni-uart")]:
    pattern = rf'compatible = "qcom,{old}";[^{{}}]+?clock-names = "se-clk";'
    prefix = re.sub(pattern, lambda m: m[0].replace(old, new).replace('"se-clk"', '"se"'), prefix)
if any(f'"qcom,{name}"' in prefix for name in ("i2c-geni", "spi-geni", "msm-geni-serial-hs")):
    raise SystemExit("Unhandled GENI child")
hub = hub.replace('"qcom,geni-se-qup"', '"qcom,geni-se-i2c-master-hub"')
hub = hub.replace('"qcom,i2c-geni"', '"qcom,geni-i2c-master-hub"')
hub = hub.replace('"se-clk", "core-clk"', '"se", "core"')
start = hub.index("/* Upstream common driver")
end = hub.index("ranges;", start)
hub = hub[:start] + 'clock-names = "s-ahb";\n\t\tclocks = <&gcc GCC_QUPV3_I2C_S_AHB_CLK>;\n\t\t' + hub[end:]
result = prefix + "qupv3_0_i2c_hub:" + hub
for binding, expected in (("geni-i2c", 14), ("geni-spi", 13), ("geni-uart", 3),
                          ("geni-i2c-master-hub", 10), ("sm8750-gpi-dma", 2)):
    if result.count(f'"qcom,{binding}"') != expected:
        raise SystemExit(f"Unexpected {binding} count, expected {expected}")
path.write_text(result)
