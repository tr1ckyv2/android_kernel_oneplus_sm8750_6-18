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
gpu_source = Path("drivers/clk/qcom/gpucc-sun.c")
for name in ("qcom,gpucc-sun.h", "qcom,gxclkctl-sun.h"):
    rel = bindings / name
    require((ack / rel).read_bytes() == (lineage / rel).read_bytes(),
            f"Changed {name} binding")
original_gpu = (lineage / gpu_source).read_text()
ported_gpu = (ack / gpu_source).read_text()
for table in ("gpu_cc_sun_clocks", "gpu_cc_sun_gdscs", "gx_clkctl_gdscs",
              "gpu_cc_sun_resets"):
    def rows(text):
        return text.split(table + "[] = {", 1)[1].split("};", 1)[0]
    require(rows(original_gpu) == rows(ported_gpu), f"Changed {table} table")
for token in ("vdd_data", "DEFINE_VDD", "clk_regulators", "qcom_cc_sync_state",
              "enable_safe_config", "HW_CLK_CTRL_MODE", "cal_l", "DISABLE_TO_OFF",
              "vdd-level.h"):
    require(token not in ported_gpu, f"ACK-incompatible token {token} in gpucc-sun.c")
require('{ .compatible = "qcom,sun-gpucc" }' in ported_gpu,
        "Missing Sun GPU clock compatible")
require('{ .compatible = "qcom,sun-gx_clkctl" }' in ported_gpu,
        "Missing Sun GX clock control compatible")
dispcc_source = Path("drivers/clk/qcom/dispcc-sun.c")
rel = bindings / "qcom,dispcc-sun.h"
require((ack / rel).read_bytes() == (lineage / rel).read_bytes(),
        "Changed qcom,dispcc-sun.h binding")
original_disp = (lineage / dispcc_source).read_text()
ported_disp = (ack / dispcc_source).read_text()
for table in ("disp_cc_sun_clocks", "disp_cc_mx_sun_clocks",
              "disp_cc_sun_gdscs", "disp_cc_sun_resets"):
    def disp_rows(text, table=table):
        return text.split(table + "[] = {", 1)[1].split("};", 1)[0]
    require(disp_rows(original_disp) == disp_rows(ported_disp),
            f"Changed {table} table")
for token in ("vdd_data", "DEFINE_VDD", "clk_regulators", "qcom_cc_runtime",
              "qcom_cc_sync_state", "enable_safe_config", "HW_CLK_CTRL_MODE",
              "HW_CTRL_SKIP_DIS", "cal_l", "DISABLE_TO_OFF", "vdd-level.h",
              "clk_crm", "disp_crm", "crmb_ops", ".crm"):
    require(token not in ported_disp,
            f"ACK-incompatible token {token} in dispcc-sun.c")
require('{ .compatible = "qcom,sun-dispcc" }' in ported_disp,
        "Missing Sun display clock compatible")
require('{ .compatible = "qcom,sun-dispcc_mx" }' in ported_disp,
        "Missing Sun display MX clock compatible")
for name in ("qcom,camcc-sun.h", "qcom,cambistmclkcc-sun.h"):
    rel = bindings / name
    require((ack / rel).read_bytes() == (lineage / rel).read_bytes(),
            f"Changed {name} binding")
for source_name, tables, tokens, compatibles in (
    ("drivers/clk/qcom/camcc-sun.c",
     ("cam_cc_sun_clocks", "cam_cc_sun_resets"),
     ("vdd_data", "DEFINE_VDD", "clk_regulators", "qcom_cc_runtime",
      "qcom_cc_sync_state", "enable_safe_config", "HW_CLK_CTRL_MODE",
      "ENABLE_IN_PREPARE", "DISABLE_TO_OFF", "vdd-level.h", "cal_l",
      "cam_crm", "clk_crm", "crmb_ops", "crmc_ops", "clk_branch2_crm_ops",
      "clk_alpha_pll_crm"),
     ('{ .compatible = "qcom,sun-camcc" }',)),
    ("drivers/clk/qcom/cambistmclkcc-sun.c",
     ("cam_bist_mclk_cc_sun_clocks",),
     ("vdd_data", "DEFINE_VDD", "clk_regulators", "qcom_cc_runtime",
      "qcom_cc_sync_state", "enable_safe_config", "HW_CLK_CTRL_MODE",
      "DISABLE_TO_OFF", "vdd-level.h", "cal_l", "RIVIAN_EVO",
      "clk_alpha_pll_rivian_evo", "clk_rivian_evo_pll_configure"),
     ('{ .compatible = "qcom,sun-cambistmclkcc" }',
      '{ .compatible = "qcom,sun-cambistmclkcc-v2" }')),
):
    original_cam = (lineage / source_name).read_text()
    ported_cam = (ack / source_name).read_text()
    for table in tables:
        def cam_rows(text, table=table):
            return text.split(table + "[] = {", 1)[1].split("};", 1)[0]
        require(cam_rows(original_cam) == cam_rows(ported_cam),
                f"Changed {table} table")
    for token in tokens:
        require(token not in ported_cam,
                f"ACK-incompatible token {token} in {source_name}")
    for compatible in compatibles:
        require(compatible in ported_cam,
                f"Missing compatible {compatible} in {source_name}")
cambist_source = (ack / "drivers/clk/qcom/cambistmclkcc-sun.c").read_text()
require("clk_alpha_pll_regs[CLK_ALPHA_PLL_TYPE_RIVIAN_ELU]" in cambist_source,
        "Missing RIVIAN ELU register map")
require("clk_rivian_elu_pll_configure" in cambist_source,
        "Missing RIVIAN ELU configure call")
pll_h = (ack / "drivers/clk/qcom/clk-alpha-pll.h").read_text()
pll_c = (ack / "drivers/clk/qcom/clk-alpha-pll.c").read_text()
require("CLK_ALPHA_PLL_TYPE_RIVIAN_ELU" in pll_h and
        "#define clk_alpha_pll_rivian_elu_ops clk_alpha_pll_rivian_evo_ops" in pll_h,
        "Missing RIVIAN ELU header support")
require("clk_rivian_elu_pll_configure" in pll_h and
        "clk_rivian_elu_pll_configure" in pll_c,
        "Missing RIVIAN ELU PLL support")
elu_regs = pll_c.split("[CLK_ALPHA_PLL_TYPE_RIVIAN_ELU] = {", 1)[1].split("},", 1)[0]
for row in ("[PLL_OFF_CONFIG_CTL] = 0x1c,", "[PLL_OFF_CONFIG_CTL_U2] = 0x28,",
            "[PLL_OFF_TEST_CTL] = 0x2c,", "[PLL_OFF_TEST_CTL_U] = 0x30,"):
    require(row in elu_regs, f"Missing RIVIAN ELU register {row}")
for name in ("qcom,videocc-sun.h", "qcom,evacc-sun.h"):
    rel = bindings / name
    require((ack / rel).read_bytes() == (lineage / rel).read_bytes(),
            f"Changed {name} binding")
for source_name, tables, tokens, compatibles in (
    ("drivers/clk/qcom/videocc-sun.c",
     ("video_cc_sun_clocks", "video_cc_sun_resets", "video_cc_sun_gdscs"),
     ("vdd_data", "DEFINE_VDD", "clk_regulators", "qcom_cc_runtime",
      "qcom_cc_sync_state", "enable_safe_config", "HW_CLK_CTRL_MODE",
      "DISABLE_TO_OFF", "vdd-level.h", "cal_l"),
     ('{ .compatible = "qcom,sun-videocc" }',
      '{ .compatible = "qcom,sun-videocc-v2" }')),
    ("drivers/clk/qcom/evacc-sun.c",
     ("eva_cc_sun_clocks", "eva_cc_sun_resets"),
     ("vdd_data", "DEFINE_VDD", "clk_regulators", "qcom_cc_runtime",
      "qcom_cc_sync_state", "enable_safe_config", "HW_CLK_CTRL_MODE",
      "DISABLE_TO_OFF", "vdd-level.h", "cal_l"),
     ('{ .compatible = "qcom,sun-evacc" }',
      '{ .compatible = "qcom,sun-evacc-v2" }')),
):
    original_ve = (lineage / source_name).read_text()
    ported_ve = (ack / source_name).read_text()
    for table in tables:
        def ve_rows(text, table=table):
            return text.split(table + "[] = {", 1)[1].split("};", 1)[0]
        require(ve_rows(original_ve) == ve_rows(ported_ve),
                f"Changed {table} table")
    for token in tokens:
        require(token not in ported_ve,
                f"ACK-incompatible token {token} in {source_name}")
    for compatible in compatibles:
        require(compatible in ported_ve,
                f"Missing compatible {compatible} in {source_name}")
debug_source = Path("drivers/clk/qcom/debugcc-sun.c")
require('{ .compatible = "qcom,sun-debugcc" }' in (ack / debug_source).read_text(),
        "Missing Sun debug clock compatible")
for token in ("clk_debug_mux_ops", "devm_clk_register_debug_mux",
              "clk_debug_measure_register", "map_debug_bases"):
    require(token in (ack / "drivers/clk/qcom/clk-debug.c").read_text(),
            f"Missing clk-debug symbol {token}")
for token in ("vdd_data", "clk_regulators", "linux/clk/qcom.h",
              "gdsc-debug.h", "trace.h"):
    require(token not in (ack / "drivers/clk/qcom/clk-debug.c").read_text(),
            f"ACK-incompatible token {token} in clk-debug.c")
print("Verified 25 RPMh slots, Sun pin and PDC tables, TCSR gates, GPU, display, camera, video, EVA and debug clock tables, and RIVIAN ELU PLL support")
