#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Test the final OnePlus 13 wiring, including properties replaced by overlays."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import functools
from pathlib import Path
import subprocess
import tempfile

from port_inputs import bindings, write_bindings


def available(node, props, read):
    # of_device_is_available() accepts an omitted status or "ok"/"okay".
    return "status" not in props or read(node, "status") in ("ok", "okay")


def check_ufs_supplier(tree, node, active_regs, properties, read):
    resource, _, leaf = node.rpartition("/")
    if not leaf or resource not in active_regs:
        raise SystemExit(
            f"{tree.name} UFS supplier {node} needs an enabled "
            "direct apps_rsc RPMh regulator child")
    if (read(resource, "compatible") != "qcom,rpmh-vrm-regulator" or
            read(resource, "qcom,resource-name") != resource.split("rpmh-regulator-")[-1]):
        raise SystemExit(f"{tree.name} unexpected UFS RPMh resource {resource}")
    # rpmh_regulator_allocate_vreg() skips unavailable children and nodes
    # with their own compatible. A valid phandle alone cannot supply UFS.
    props = properties(node)
    if not available(node, props, read):
        raise SystemExit(f"{tree.name} disabled UFS regulator {node}")
    if ("compatible" in props or "regulator-name" not in props or
            not read(node, "regulator-name")):
        raise SystemExit(f"{tree.name} invalid UFS regulator {node}")


def check(tree):
    @functools.lru_cache(None)
    def read(path, key, kind="s"):
        return subprocess.check_output(
            ["fdtget", "-t", kind, tree, path, key], text=True).strip()

    @functools.lru_cache(None)
    def properties(node):
        return set(subprocess.check_output(
            ["fdtget", "-p", tree, node], text=True).split())

    def path(label):
        return read("/__symbols__", label)

    def ph(label):
        return int(read(path(label), "phandle", "u"))

    def expect(label, key, *cells):
        actual = [int(n) for n in read(path(label), key, "u").split()]
        wanted = [ph(x) if isinstance(x, str) else x for x in cells]
        if actual != wanted:
            raise SystemExit(f"{tree.name} {label}.{key} {actual} != {wanted}")

    def strings(label, key, values):
        result = read(path(label), key)
        if result not in values:
            raise SystemExit(f"{tree.name} unexpected {label}.{key} {result}")

    def node_ph(node):
        return int(read(node, "phandle", "u"))

    def expect_node(node, key, *cells):
        actual = [int(n) for n in read(node, key, "u").split()]
        wanted = []
        for value in cells:
            if isinstance(value, str):
                wanted.append(node_ph(value) if value.startswith("/") else ph(value))
            else:
                wanted.append(value)
        if actual != wanted:
            raise SystemExit(f"{tree.name} {node}.{key} {actual} != {wanted}")

    # The partial DMA heap implementation must not publish secure CMA
    # under an ordinary allocator. Check the only allowed CMA binding.
    heap_parent = path("soc") + "/qcom,dma-heaps"
    display = heap_parent + "/qcom,display"
    region = path("non_secure_display_memory")
    if (read(heap_parent, "compatible") != "qcom,dma-heaps" or
            read(display, "qcom,dma-heap-name") != "qcom,display" or
            int(read(display, "qcom,dma-heap-type", "u")) != 2 or
            int(read(display, "memory-region", "u")) != ph("non_secure_display_memory") or
            region.rsplit("/", 1)[1] != "non_secure_display_region" or
            read(region, "compatible") != "shared-dma-pool"):
        raise SystemExit(f"{tree.name} display DMA heap binding mismatch")
    region_props = set(subprocess.check_output(
        ["fdtget", "-p", tree, region], text=True).split())
    display_props = set(subprocess.check_output(
        ["fdtget", "-p", tree, display], text=True).split())
    if ("reusable" not in region_props or "no-map" in region_props or
            {"qcom,token", "qcom,uncached-heap"} & display_props):
        raise SystemExit(f"{tree.name} display heap is not the verified non-secure CMA pool")

    # The recovery console stays first. Four 256 KiB crash records follow
    # the shortened pmsg ring in the same no-map reservation.
    expect("reserved_memory", "#address-cells", 2)
    expect("reserved_memory", "#size-cells", 2)
    strings("ramoops_mem", "compatible", ["ramoops"])
    expect("ramoops_mem", "reg", 8, 0x80000000, 0, 0x240000)
    for key, value in (("console-size", 0x40000), ("pmsg-size", 0x100000),
                       ("record-size", 0x40000), ("ftrace-size", 0),
                       ("mem-type", 0), ("ecc-size", 0)):
        expect("ramoops_mem", key, value)
    props = properties(path("ramoops_mem"))
    if (not {"no-map", "oneplus,dmesg-last"} <= props or
            {"size", "alloc-ranges", "reusable"} & props or
            not available(path("ramoops_mem"), props, read)):
        raise SystemExit(f"{tree.name} unsafe ramoops reservation")
    if read(path("soc") + "/qcom_ramoops", "status") != "disabled":
        raise SystemExit(f"{tree.name} duplicate legacy ramoops device")
    psci = path("soc") + "/psci"
    props = properties(psci)
    if ("oneplus,ramoops-warm-reset" not in props or
            not available(psci, props, read) or
            "arm,psci-1.0" not in read(psci, "compatible").split()):
        raise SystemExit(f"{tree.name} missing Dodge PSCI reset policy")

    # ACK nvmem rejects bits = <5 5> on a one-byte cell. The vendor nvmem
    # code read two bytes, so keep two bytes for sm1510_present.
    sdam = (path("soc") + "/qcom,spmi@c42d000/qcom,pmk8550@0/"
            "sdam@7000/sm1510_present@5d")
    if [int(n) for n in read(sdam, "reg", "u").split()] != [0x5d, 2]:
        raise SystemExit(f"{tree.name} wrong sm1510_present reg")

    # CPUCP AP mailbox and SCMI buffers must translate to the documented
    # physical window using /soc's actual cell widths, not vendor guesses.
    expect("soc", "#address-cells", 1)
    expect("soc", "#size-cells", 1)
    strings("cpucp", "compatible", ["oneplus,dodge-cpucp-v2 qcom,cpucp-v2"])
    expect("cpucp", "reg", 0x16430000, 0x4c08, 0x17830000, 0x300)
    strings("cpucp", "reg-names", ["rx tx"])
    expect("cpucp", "#mbox-cells", 1)
    expect("cpucp", "interrupts", 0, 26, 4)
    for node in ("pdp0", "pdp1"):
        strings(node, "compatible", ["qcom,cpucp-v2"])
    expect("pdp0", "qcom,rx-chans", 0x10)
    expect("pdp1", "qcom,rx-chans", 0x20)
    expect("mmio_sram", "#address-cells", 1)
    expect("mmio_sram", "#size-cells", 1)
    expect("mmio_sram", "reg", 0x17b4e000, 0x400)
    expect("mmio_sram", "ranges", 0, 0x17b4e000, 0x400)
    strings("cpu_scp_lpri", "compatible", ["arm,scmi-shmem"])
    strings("cpucp_rx", "compatible", ["arm,scmi-shmem"])
    expect("cpu_scp_lpri", "reg", 0, 0x200)
    expect("cpucp_rx", "reg", 0x200, 0x200)
    strings("scmi", "compatible", ["arm,scmi"])
    strings("scmi", "mbox-names", ["tx rx"])
    expect("scmi", "mboxes", "cpucp", 0, "cpucp", 2)
    expect("scmi", "shmem", "cpu_scp_lpri", "cpucp_rx")
    expect("scmi_perf", "reg", 0x13)
    expect("scmi_clk", "reg", 0x14)
    for i in range(8):
        expect(f"CPU{i}", "clocks", "scmi_perf", int(i >= 6))

    rsc = path("apps_rsc")
    strings("apps_rsc", "compatible", ["qcom,rpmh-rsc"])
    if not available(rsc, properties(rsc), read):
        raise SystemExit(f"{tree.name} disabled apps_rsc")
    for node in ("apps_bcm_voter", "rpmhcc", "rpmhpd"):
        if (path(node).rsplit("/", 1)[0] != rsc or
                not available(path(node), properties(path(node)), read)):
            raise SystemExit(f"RSC cannot populate {node}")
    rsc_children = subprocess.check_output(
        ["fdtget", "-l", str(tree), rsc], text=True).split()
    drv_children = subprocess.check_output(
        ["fdtget", "-l", str(tree), rsc + "/drv@2"], text=True).split()
    # ACK 6.18 rpmh-rsc uses devm_of_platform_populate(&pdev->dev) with the
    # strict default walk. Only direct children with compatible become
    # platform devices; the vendor drv@2 container is never populated.
    if any(name.startswith(("rpmh-regulator-", "regulators-"))
           for name in drv_children):
        raise SystemExit(
            f"{tree.name} keeps RPMh regulators under non-populated drv@2")
    if any(name.startswith("regulators-") for name in rsc_children):
        raise SystemExit(
            f"{tree.name} has wrapper nodes that ACK 6.18 will not recurse into")
    regulator_compatibles = {
        "qcom,rpmh-vrm-regulator", "qcom,rpmh-arc-regulator",
        "qcom,rpmh-xob-regulator", "qcom,rpmh-pbs-regulator",
    }
    direct_regs = {name for name in rsc_children
                   if name.startswith("rpmh-regulator-")}
    if len(direct_regs) != 78:
        raise SystemExit(
            f"{tree.name} expected 78 direct RPMh regulators, found {len(direct_regs)}")
    active_regs = set()
    for name in sorted(direct_regs):
        node = rsc + "/" + name
        props = properties(node)
        if "compatible" not in props:
            raise SystemExit(f"{tree.name} missing compatible at {node}")
        actual = read(node, "compatible")
        if actual not in regulator_compatibles:
            raise SystemExit(
                f"{tree.name} wrong compatible at {node}: {actual}")
        if "qcom,resource-name" not in props or not read(node, "qcom,resource-name"):
            raise SystemExit(f"{tree.name} missing RPMh resource-name at {node}")
        if available(node, props, read):
            active_regs.add(node)
    for name, compatible in (
            ("rpmh-regulator-cxlvl", "qcom,rpmh-arc-regulator"),
            ("rpmh-regulator-mmcxlvl", "qcom,rpmh-arc-regulator"),
            ("rpmh-regulator-mxclvl", "qcom,rpmh-arc-regulator"),
            ("rpmh-regulator-gmxclvl", "qcom,rpmh-arc-regulator"),
            ("rpmh-regulator-mxlvl", "qcom,rpmh-arc-regulator"),
            ("rpmh-regulator-ldof1", "qcom,rpmh-vrm-regulator"),
            ("rpmh-regulator-ldog3", "qcom,rpmh-vrm-regulator"),
            ("rpmh-regulator-ldob9", "qcom,rpmh-vrm-regulator"),
            ("rpmh-regulator-vrm-wcal", "qcom,rpmh-pbs-regulator")):
        if rsc + "/" + name not in active_regs:
            raise SystemExit(
                f"{tree.name} missing or disabled legacy regulator node {name}")
        node = rsc + "/" + name
        actual = read(node, "compatible")
        if actual != compatible:
            raise SystemExit(f"{tree.name} wrong compatible at {node}: {actual}")
    for dma in ("gpi_dma1", "gpi_dma2"):
        expect(dma, "#dma-cells", 3)
        expect(dma, "dma-channel-mask", 0x1e)
        expect(dma, "dma-channels", 12)
    strings("qupv3_se4_spi", "compatible", ["qcom,geni-spi"])
    strings("qupv3_se4_spi", "status", ["ok", "okay"])
    expect("qupv3_se4_spi", "dmas", "gpi_dma1", 0, 4, 1, "gpi_dma1", 1, 4, 1)
    expect("qupv3_se4_spi", "clocks", "gcc", 96)
    touch = path("qupv3_se4_spi") + "/synaptics_tcm_hbp@0"
    if (read(touch, "compatible") != "synaptics,tcm-spi-hbp" or
            int(read(touch, "vdd-supply", "u")) != ph("L4B") or
            read(touch, "spi-max-frequency", "u") != "19000000"):
        raise SystemExit(f"Touchscreen connection mismatch in {tree.name}")
    expect("L4B", "regulator-min-microvolt", 1800000)
    strings("qupv3_se0_i2c", "compatible", ["qcom,geni-i2c"])
    expect("qupv3_se0_i2c", "clock-frequency", 400000)
    if read(path("qupv3_se0_i2c") + "/nq@28", "compatible") != "qcom,sn-nci":
        raise SystemExit(f"NFC connection mismatch in {tree.name}")
    strings("qupv3_hub_i2c9", "compatible", ["qcom,geni-i2c-master-hub"])
    expect("qupv3_hub_i2c9", "clock-frequency", 400000)
    expect("qupv3_hub_i2c3", "clock-frequency", 400000)
    expect("oplus_nu1669", "reg", 0x36)
    strings("oplus_nu1669", "compatible", ["oplus,rx-nu1669"])
    # sun-v2 moves eight DSP/DDR sensors from TSENS1 to TSENS3.
    soc, revision = map(int, read("/", "qcom,msm-id", "u").split())
    # Alternate thermal profile bases set bit 24 of the SoC ID.
    if soc & 0xffffff not in (618, 639) or revision not in (0x10000, 0x20000):
        raise SystemExit(f"Unexpected SoC {soc}, revision {revision} in {tree.name}")
    counts = (15, 7, 16, 9) if revision == 0x20000 else (15, 15, 16, 1)
    for index, count in enumerate(counts):
        label = f"tsens{index}"
        strings(label, "compatible", ["qcom,tsens-v2"])
        expect(label, "#qcom,sensors", count)
    strings("aop_cmd_db_mem", "compatible", ["qcom,cmd-db"])
    expect("aop_cmd_db_mem", "reg", 0, 0x81c60000, 0, 0x20000)
    # Stop the merged AOP/TME/UEFI dump before the OPLUS UEFI log region.
    expect("aop_tme_uefi_merged_mem", "reg", 0, 0x81c80000, 0, 0x64000)
    strings("apps_rsc", "reg-names", ["drv-0 drv-1 drv-2"])
    expect("apps_rsc", "qcom,tcs-offset", 0xd00)
    expect("apps_rsc", "qcom,drv-id", 2)
    expect("apps_rsc", "qcom,tcs-config", 2, 3, 0, 2, 1, 2, 3, 0)
    expect("rpmhcc", "clocks", "xo_board")
    expect("xo_board", "clock-frequency", 76800000)
    strings("gcc", "compatible", ["qcom,sm8750-gcc syscon"])
    expect("gcc", "clocks", "rpmhcc", 0, "rpmhcc", 1, "sleep_clk", "pcie_0_pipe_clk",
           "ufsphy_mem", 0, "ufsphy_mem", 1, "ufsphy_mem", 2, "usb_qmp_dp_phy", 0)
    strings("rpmhpd", "compatible", ["qcom,sm8750-rpmhpd"])
    expect("rpmhpd", "#power-domain-cells", 1)
    expect("rpmhpd", "operating-points-v2", "rpmhpd_opps")
    expect("gcc", "power-domains", "rpmhpd", 0, "rpmhpd", 8)
    expect("gcc", "#power-domain-cells", 1)
    for node in ("aggre1_noc", "aggre2_noc", "clk_virt", "config_noc", "cnoc_main",
                 "gem_noc", "mc_virt", "system_noc", "lpass_ag_noc", "lpass_lpiaon_noc",
                 "lpass_lpicx_noc", "mmss_noc", "nsp_noc", "pcie_noc"):
        expect(node, "#interconnect-cells", 2)
        expect(node, "qcom,bcm-voters", "apps_bcm_voter")
    expect("aggre1_noc", "clocks", "gcc", 1, "gcc", 3)
    strings("qcom_scm", "compatible", ["qcom,scm-sm8750 qcom,scm"])
    expect("qcom_scm", "interconnects", "aggre2_noc", 2, 7, "mc_virt", 1, 7)
    expect("qupv3_se4_spi", "interconnects", "clk_virt", 1, 7, "clk_virt", 4, 7,
           "gem_noc", 2, 7, "config_noc", 19, 7, "aggre1_noc", 1, 7, "mc_virt", 1, 7)
    for node in ("ufshc_mem", "ufsphy_mem"):
        strings(node, "status", ["ok", "okay"])
    strings("ufsphy_mem", "compatible", ["oneplus,dodge-qmp-ufs-phy qcom,sm8750-qmp-ufs-phy"])
    strings("ufshc_mem", "compatible", ["qcom,sm8750-ufshc qcom,ufshc jedec,ufs-2.0"])
    strings("ufshc_mem", "clock-names", ["core_clk bus_aggr_clk iface_clk core_clk_unipro "
                                         "ice_core_clk ref_clk tx_lane0_sync_clk "
                                         "rx_lane0_sync_clk rx_lane1_sync_clk"])
    strings("ufshc_mem", "reg-names", ["ufs_mem ice mcq_sqd mcq_vs"])
    expect("ufshc_mem", "reg", 0x1d84000, 0x3000, 0x1d88000, 0x18000,
           0x1da5000, 0x2000, 0x1da4000, 0x10)
    expect("ufshc_mem", "lanes-per-direction", 2)
    strings("ufshc_mem", "reset-names", ["rst"])
    strings("ufshc_mem", "phy-names", ["ufsphy"])
    strings("ufsphy_mem", "clock-names", ["ref ref_aux qref"])
    strings("ufsphy_mem", "reset-names", ["ufsphy"])
    expect("ufshc_mem", "resets", "gcc", 21)
    expect("ufshc_mem", "reset-gpios", "tlmm", 215, 1)
    expect("ufshc_mem", "phys", "ufsphy_mem")
    expect("ufshc_mem", "iommus", "apps_smmu", 0x60, 0)
    expect("ufshc_mem", "power-domains", "gcc", 3)
    strings("ufshc_mem", "interconnect-names", ["ufs-ddr cpu-ufs"])
    expect("ufshc_mem", "interconnects", "aggre1_noc", 4, 7, "mc_virt", 1, 7,
           "gem_noc", 2, 3, "config_noc", 26, 3)
    props = subprocess.check_output(["fdtget", "-p", tree, path("ufshc_mem")], text=True)
    if "qcom,ice-use-hwkm" not in props.split():
        raise SystemExit(f"{tree.name} missing UFS wrapped-key DT property")
    if "freq-table-hz" in props.split():
        raise SystemExit(f"{tree.name} has incompatible legacy UFS frequencies")
    expect("ufshc_mem", "operating-points-v2", "dodge_ufs_opps")
    expect("ufshc_mem", "required-opps", "rpmhpd_opp_nom")
    for opp, freq, rail, level in (("dodge_ufs_low", 100000000, "rpmhpd_opp_low_svs", 64),
                                   ("dodge_ufs_nom", 403000000, "rpmhpd_opp_nom", 256)):
        expect(rail, "opp-level", level)
        expect(opp, "required-opps", rail)
        expect(opp, "opp-hz", 0, freq, 0, 0, 0, 0, 0, freq, 0, freq, 0, 0, 0, 0, 0, 0, 0, 0)
    expect("ufshc_mem", "clocks", "gcc", 138, "gcc", 1, "gcc", 137, "gcc", 153,
           "gcc", 141, "rpmhcc", 4, "gcc", 151, "gcc", 147, "gcc", 149)
    expect("ufsphy_mem", "resets", "ufshc_mem", 0)
    expect("ufsphy_mem", "power-domains", "gcc", 2)
    expect("ufsphy_mem", "clocks", "rpmhcc", 0, "gcc", 144, "tcsrcc", 1)
    ufs_suppliers = set()
    for consumer, prop, label in (
            ("ufshc_mem", "vcc-supply", "pm_humu_l17"),
            ("ufshc_mem", "vccq-supply", "pm_v8d_l1"),
            ("ufshc_mem", "qcom,vccq-proxy-vote-supply", "pm_v8d_l1"),
            ("ufshc_mem", "qcom,vddp-ref-clk-supply", "pm_v8i_l2"),
            ("ufshc_mem", "qcom,vccq-parent-supply", "pm_v8i_s7"),
            ("ufsphy_mem", "vdda-phy-supply", "pm_v6j_l1"),
            ("ufsphy_mem", "vdda-pll-supply", "pm_v8g_l3"),
            ("ufsphy_mem", "vdda-qref-supply", "pm_v8i_l3"),
            ("ufsphy_mem", "vdda-refgen-supply", "pm_v6f_l1")):
        expect(consumer, prop, label)
        check_ufs_supplier(tree, path(label), active_regs, properties, read)
        ufs_suppliers.add(ph(label))
    if len(ufs_suppliers) != 8:
        raise SystemExit(f"{tree.name} expected 8 distinct UFS supply regulators")
    strings("usb0", "compatible", ["qcom,dwc3"])
    expect("usb0", "resets", "gcc", 22)
    expect("usb0", "power-domains", "gcc", 4)
    expect("usb0", "interconnects", "aggre1_noc", 5, 7, "mc_virt", 1, 7,
           "gem_noc", 2, 7, "config_noc", 27, 7)
    # ACK qmp_combo_phy_xlate accepts USB3 index 0 and DP index 1.
    strings("dwc3_0", "phy-names", ["usb2-phy usb3-phy"])
    strings("usb_qmp_dp_phy", "compatible", ["qcom,sm8750-qmp-usb3-dp-phy"])
    expect("eusb2_phy0", "#phy-cells", 0)
    expect("usb_qmp_dp_phy", "#phy-cells", 1)
    expect("dwc3_0", "phys", "eusb2_phy0", "usb_qmp_dp_phy", 0)
    expect("eusb2_phy0", "phys", "pmih010x_eusb2_repeater")
    expect("eusb2_phy0", "clocks", "tcsrcc", 2)
    expect("usb_qmp_dp_phy", "resets", "gcc", 25, "gcc", 23)
    expect("usb_qmp_dp_phy", "power-domains", "gcc", 5)
    strings("pmih010x_eusb2_repeater", "compatible", ["qcom,pmih010x-eusb2-repeater"])
    expect("pmih010x_eusb2_repeater", "vdd18-supply", "pm_humu_l15")
    expect("pmih010x_eusb2_repeater", "vdd3-supply", "pm_humu_l5")
    strings("gpucc", "compatible", ["qcom,sun-gpucc syscon"])
    expect("gpucc", "#clock-cells", 1)
    expect("gpucc", "#reset-cells", 1)
    expect("gpucc", "#power-domain-cells", 1)
    expect("gpucc", "reg", 0x3d90000, 0x9800)
    expect("gpucc", "clocks", "rpmhcc", 0, "gcc", 35, "gcc", 36)
    strings("gpucc", "clock-names", ["bi_tcxo gpll0_out_main gpll0_out_main_div"])
    strings("gxclkctl", "compatible", ["qcom,sun-gx_clkctl"])
    expect("gxclkctl", "power-domains", "gpucc", 0)
    strings("dispcc", "compatible", ["qcom,sun-dispcc syscon"])
    expect("dispcc", "#clock-cells", 1)
    expect("dispcc", "#reset-cells", 1)
    expect("dispcc", "#power-domain-cells", 1)
    expect("dispcc", "reg", 0xaf00000, 0x20000)
    expect("dispcc", "clocks", "rpmhcc", 0, "rpmhcc", 1, "sleep_clk",
           "gcc", 15)
    strings("dispcc", "clock-names",
            ["bi_tcxo bi_tcxo_ao sleep_clk iface"])
    expect("dispcc", "qcom,disp_crm-crmc", "dispcc_crmc")
    strings("dispcc_mx", "compatible", ["qcom,sun-dispcc_mx"])
    expect("dispcc_mx", "#clock-cells", 1)
    expect("dispcc_mx", "clocks", "rpmhcc", 0, "sleep_clk")
    strings("dispcc_mx", "clock-names", ["bi_tcxo sleep_clk"])

    # Vendor display overlay wiring. These nodes come from the overlay, so
    # check them by path instead of relying on __symbols__ entries.
    soc = path("soc")
    mdss = soc + "/qcom,mdss_mdp@ae00000"
    ctrl0 = soc + "/qcom,mdss_dsi_ctrl0@ae94000"
    ctrl1 = soc + "/qcom,mdss_dsi_ctrl1@ae96000"
    phy0 = soc + "/qcom,mdss_dsi_phy0@ae95500"
    phy1 = soc + "/qcom,mdss_dsi_phy1@ae97500"
    primary = soc + "/qcom,dsi-display-primary"
    for node, compatible in (
            (mdss, "qcom,sde-kms"),
            (ctrl0, "qcom,dsi-ctrl-hw-v2.9"),
            (ctrl1, "qcom,dsi-ctrl-hw-v2.9"),
            (phy0, "qcom,dsi-phy-v7.2"),
            (phy1, "qcom,dsi-phy-v7.2"),
            (primary, "qcom,dsi-display")):
        value = read(node, "compatible")
        if value != compatible:
            raise SystemExit(f"{tree.name} wrong display compatible at {node}: {value}")
    expect_node(primary, "qcom,dsi-ctrl", ctrl0, ctrl1)
    expect_node(primary, "qcom,dsi-phy", phy0, phy1)
    expect_node(primary, "qcom,mdp", mdss)
    default_panel = mdss + "/qcom,mdss_dsi_vtdr6130_fhd_plus_vid"
    expect_node(primary, "qcom,dsi-default-panel", default_panel)
    panel_names = (
        ("qcom,mdss_dsi_panel_AA545_P_3_A0005_dsc_cmd",
         "AA545 P 3 A0005 dsc cmd mode panel"),
        ("qcom,mdss_dsi_panel_BF262_P_3_A0021_dsc_cmd",
         "BF262 P 3 A0021 dsc cmd mode panel"),
        ("qcom,mdss_dsi_panel_AA569_P_3_A0019_dsc_cmd_evb",
         "AA569 P 3 A0019 dsc cmd mode panel"),
        ("qcom,mdss_dsi_panel_AA569_P_3_A0019_dsc_cmd_evt",
         "AA569 P 3 A0019 dsc cmd mode panel"),
        ("qcom,mdss_dsi_panel_AA569_P_3_A0019_dsc_cmd",
         "AA569 P 3 A0019 dsc cmd mode panel"))
    for name, panel_name in panel_names:
        node = mdss + "/" + name
        value = read(node, "qcom,mdss-dsi-panel-name")
        if value != panel_name:
            raise SystemExit(f"{tree.name} wrong panel name at {node}: {value}")
    oplus_display = soc + "/oplus,dsi-display-dev"
    panel_list = [int(n) for n in read(
        oplus_display, "oplus,dsi-panel-primary", "u").split()]
    wanted_panels = [node_ph(default_panel)] + [
        node_ph(mdss + "/" + name) for name, _ in panel_names]
    if panel_list != wanted_panels:
        raise SystemExit(f"{tree.name} unexpected OPLUS panel list {panel_list}")
    for node in (soc + "/oplus_dsi_panel_custom_pwr_supply",
                 soc + "/dsi_panel_pwr_supply"):
        children = subprocess.check_output(
            ["fdtget", "-l", str(tree), node], text=True).split()
        if "qcom,panel-supply-entry@0" not in children:
            raise SystemExit(f"{tree.name} missing panel supply entry at {node}")
    unsec = soc + "/qcom,smmu_sde_unsec_cb"
    sec = soc + "/qcom,smmu_sde_sec_cb"
    iommu_part = soc + "/smmu_sde_iommu_region_partition"
    expect_node(unsec, "iommus", "apps_smmu", 0x800, 0x2)
    expect_node(sec, "iommus", "apps_smmu", 0x801, 0)
    expect_node(sec, "qcom,iommu-vmid", 0xa)
    expect_node(unsec, "memory-region", iommu_part)
    expect_node(sec, "memory-region", iommu_part)
    expect_node(iommu_part, "iommu-addresses",
                unsec, 0, 0x60000,
                unsec, 0xd4e23000, 0x2dd000,
                unsec, 0xd2880000, 0x5780000,
                unsec, 0xa3500000, 0x2c80000,
                unsec, 0xfc800000, 0x2b00000,
                sec, 0, 0x20000)
    expect_node(path("reserved_memory") + "/splash_region", "reg",
                0, 0xfc800000, 0, 0x02b00000)
    expect_node(soc + "/disp_rdump_region@0xd5500000", "reg",
                0xfc800000, 0x00800000)

    # Static reserved-memory ranges must not overlap each other.
    reserved = path("reserved_memory")
    regions = []
    for child in subprocess.check_output(
            ["fdtget", "-l", str(tree), reserved], text=True).split():
        node = reserved + "/" + child
        props = set(subprocess.check_output(
            ["fdtget", "-p", str(tree), node], text=True).split())
        if "reg" not in props:
            continue
        values = [int(n) for n in read(node, "reg", "u").split()]
        if len(values) != 4:
            raise SystemExit(f"{tree.name} unexpected reserved-memory reg at {node}")
        start = (values[0] << 32) | values[1]
        size = (values[2] << 32) | values[3]
        if size == 0:
            continue
        end = start + size
        for other_start, other_end, other in regions:
            if start < other_end and other_start < end:
                raise SystemExit(f"{tree.name} reserved-memory overlap: {node} and {other}")
        regions.append((start, end, node))
    strings("camcc", "compatible", ["qcom,sun-camcc syscon"])
    expect("camcc", "#clock-cells", 1)
    expect("camcc", "#reset-cells", 1)
    expect("camcc", "reg", 0xade0000, 0x20000)
    expect("camcc", "clocks", "rpmhcc", 0, "rpmhcc", 1, "sleep_clk",
           "gcc", 6)
    strings("camcc", "clock-names",
            ["bi_tcxo bi_tcxo_ao sleep_clk iface"])
    expect("camcc", "qcom,cam_crm-crmc", "camcc_crmc")
    strings("cambistmclkcc", "compatible",
            ["qcom,sun-cambistmclkcc syscon",
             "qcom,sun-cambistmclkcc-v2 syscon"])
    expect("cambistmclkcc", "#clock-cells", 1)
    expect("cambistmclkcc", "#reset-cells", 1)
    expect("cambistmclkcc", "reg", 0x1760000, 0x6000)
    expect("cambistmclkcc", "clocks", "rpmhcc", 0, "sleep_clk", "gcc", 5)
    strings("cambistmclkcc", "clock-names", ["bi_tcxo sleep_clk iface"])
    strings("videocc", "compatible",
            ["qcom,sun-videocc syscon", "qcom,sun-videocc-v2 syscon"])
    expect("videocc", "#clock-cells", 1)
    expect("videocc", "#reset-cells", 1)
    expect("videocc", "#power-domain-cells", 1)
    expect("videocc", "reg", 0xaaf0000, 0x10000)
    expect("videocc", "clocks", "rpmhcc", 0, "rpmhcc", 1, "sleep_clk",
           "gcc", 167)
    strings("videocc", "clock-names",
            ["bi_tcxo bi_tcxo_ao sleep_clk iface"])
    strings("evacc", "compatible",
            ["qcom,sun-evacc syscon", "qcom,sun-evacc-v2 syscon"])
    expect("evacc", "#clock-cells", 1)
    expect("evacc", "#reset-cells", 1)
    expect("evacc", "reg", 0xabf0000, 0x10000)
    expect("evacc", "clocks", "rpmhcc", 0, "rpmhcc", 1, "sleep_clk",
           "gcc", 17)
    strings("evacc", "clock-names",
            ["bi_tcxo bi_tcxo_ao sleep_clk iface"])
    strings("debugcc", "compatible", ["qcom,sun-debugcc"])
    strings("debugcc", "clock-names",
            ["xo_clk_src cambistmclkcc camcc dispcc evacc gcc gpucc gxclkctl tcsrcc videocc"])
    for prop, label in (("qcom,apsscc", "apsscc"), ("qcom,gcc", "gcc"),
                        ("qcom,gpucc", "gpucc"), ("qcom,gxclkctl", "gxclkctldebugcc"),
                        ("qcom,videocc", "videocc"), ("qcom,evacc", "evacc"),
                        ("qcom,dispcc", "dispcc"), ("qcom,camcc", "camcc"),
                        ("qcom,cambistmclkcc", "cambistmclkcc"), ("qcom,mccc", "mccc")):
        expect("debugcc", prop, label)
    return (f"RPMh active={len(active_regs)}/{len(direct_regs)} "
            f"UFS regulators={len(ufs_suppliers)}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("dist", type=Path)
    parser.add_argument("--overlay-tool", default="fdtoverlay")
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()

    def verify(case):
        board, project, ids, suffix = case
        overlay = f"dodge-{project}-sun-overlay{suffix}.dtbo"
        # Project IDs are bootloader metadata on the overlay root.
        actual = subprocess.check_output(
            ["fdtget", "-tu", args.dist / overlay, "/", "oplus,project-id"],
            text=True).strip()
        if actual != ids:
            raise SystemExit(f"Unexpected project IDs {actual} in {overlay}")
        merged = Path(temp) / f"{board}-{overlay}.dtb"
        subprocess.run([args.overlay_tool, "-i", args.dist / (board + ".dtb"),
                        "-o", merged, args.dist / overlay], check=True)
        summary = check(merged)
        return f"PASS {board} + {overlay} {summary}", bindings(merged, f"{board}+{overlay}")

    cases = [(board, project, ids, suffix)
             for board in ("sun", "sun-v2", "sun-tp", "sun-tp-v2",
                           "sunp", "sunp-v2", "sunp-tp", "sunp-tp-v2")
             for project, ids in (("23821", "23821"), ("23893", "23893 23894 23895"))
             for suffix in ("", "-T0")]
    rows = []
    with tempfile.TemporaryDirectory() as temp:
        with ThreadPoolExecutor(max_workers=min(args.jobs, 6)) as pool:
            for line, result in pool.map(verify, cases):
                print(line, flush=True)
                rows.extend(result)
    write_bindings(args.dist / "boot-port-dt-bindings.tsv", rows)


if __name__ == "__main__":
    main()
