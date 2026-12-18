#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Verify vendor clock IDs and TLMM layout before compiling the ACK objects."""
from pathlib import Path
import re
import sys

lineage = Path(__file__).resolve().parents[2]
ack = Path(sys.argv[1]).resolve()
clk = Path("drivers/clk/qcom")
pins = Path("drivers/pinctrl/qcom/pinctrl-sun.c")
bindings = Path("include/dt-bindings/clock")
downstream = (lineage / clk / "clk-rpmh.c").read_text()
upstream = (ack / clk / "clk-rpmh.c").read_text()


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def constants(text):
    return {k: int(v) for k, v in re.findall(
        r"^#define\s+((?:SUN|RPMH)_\w+)[ \t]+(\d+)\s*$", text, re.M)}


def table(text, name, ids):
    body = text.split(name + "[] = {", 1)[1].split("};", 1)[0]
    result = {}
    for symbol, clock in re.findall(r"\[(\w+)\]\s*=\s*&([\w]+)\.hw", body):
        index = ids[symbol]
        require(index not in result, f"Duplicate clock ID {index} in {name}")
        result[index] = clock
    return result


old_ids = constants((lineage / bindings / "qcom,rpmh.h").read_text())
new_ids = constants((ack / bindings / "qcom,rpmh.h").read_text())
new_ids.update(constants(upstream))
old = table(downstream, "pineapple_rpmh_clocks", old_ids)
new = table(upstream, "sun_rpmh_clocks", new_ids)
require(len(old) == 25 and old.keys() == new.keys(), "Sun RPMh clock ID mismatch")
for number, name in old.items():
    expected = name.replace("pineapple_bi_tcxo", "sun_tcxo")
    expected = re.sub(r"_(a2|a3)(?=_ao$|$)", "_sun", expected) if number in (
        17, 18, 19, 20, 21, 22, 29, 30) else expected
    require(new[number] == expected, f"Wrong clock at {number}: {new[number]}")

before, after = (root / pins for root in (lineage, ack))
original, port = before.read_text(), after.read_text()
for key in ("sun_pins", "sun_groups", "sun_pdc_map"):
    def extract(text):
        return text.split(key + "[] = {", 1)[1].split("};", 1)[0]
    require(extract(original) == extract(port), f"Changed {key} table")
require("#define REG_BASE 0x100000" in port, "Expected the downstream TLMM base")
tcsr = clk / "tcsrcc-sun.c"
def gates(root):
    text = (root / tcsr).read_text()
    return text.split("static struct clk_branch ", 1)[1].split(
        "static int tcsr_cc_sun_probe", 1)[0]
require(gates(lineage) == gates(ack), "Changed TCSR clock or register layout")
print("Verified 25 RPMh slots, Sun pin and PDC tables, and TCSR clock gates")
