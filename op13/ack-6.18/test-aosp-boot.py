#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run packaging unit tests without a kernel checkout or a device."""
import importlib.util
import csv
import json
from pathlib import Path
import subprocess
import shutil
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent


def load(name):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


collector = load("storage-modules")
bundle = load("aosp-boot-bundle")
coverage = load("boot-readiness")
partition = load("boot-partition-plan")
port_inputs = load("port_inputs")
dt = load("check-dt")
ramoops = load("ramoops")
RELEASE = "6.18.0-dodge-test"


class TestBundle(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.out = self.root / "out"
        self.dist = self.root / "dist"
        self.install = self.dist / "aosp-kernel"
        self.stage = self.install / "lib/modules" / RELEASE
        self.pkg = self.dist / "storage-modules"
        (self.out / "include/config").mkdir(parents=True)
        (self.out / "include/config/kernel.release").write_text(RELEASE + "\n")
        (self.out / ".config").write_text("CONFIG_MODULE_SIG_FORCE=y\n")
        (self.out / "System.map").write_text("")
        (self.out / "modules.builtin").write_text("drivers/builtin.ko\n")
        (self.out / "modules.builtin.modinfo").write_text("")
        self.names = ("root", "dependency", "late")
        (self.out / "modules.order").write_text(
            "".join(f"drivers/{n}.o\n" for n in self.names))
        for name in self.names:
            path = self.stage / "kernel/drivers" / (name + ".ko")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(name.encode())
        self.bad_release = self.bad_signer = False

    def modinfo(self, args, **kwargs):
        field, name = args[2], Path(args[-1]).stem
        if field == "depends":
            return "dependency\n" if name == "root" else "\n"
        if field == "vermagic":
            return ("6.6.0" if self.bad_release else RELEASE) + " SMP\n"
        if field == "signer":
            return "" if self.bad_signer else "Test signer\n"
        self.fail(f"Unexpected modinfo call {args!r}")

    def depmod(self, args, **kwargs):
        root = Path(args[args.index("-b") + 1]) / "lib/modules" / args[-1]
        paths = {p.stem: p.relative_to(root) for p in root.rglob("*.ko")}
        (root / "modules.dep").write_text("".join(
            f"{p}:{' ' + str(paths['dependency']) if n == 'root' else ''}\n"
            for n, p in sorted(paths.items())))
        return subprocess.CompletedProcess(args, 0, stdout="")

    def collect(self):
        with patch.multiple(collector,
                            ROOTS=("root", "builtin", "late"),
                            FIRST_STAGE_ROOTS=("root", "builtin")), \
                patch.object(collector.subprocess, "check_output", self.modinfo):
            collector.collect(self.out, self.pkg, self.stage)

    def pack(self):
        with patch.object(sys, "argv", ["bundle", str(self.out), str(self.dist),
                                       str(self.install)]), \
                patch.object(bundle.subprocess, "check_output", self.modinfo), \
                patch.object(bundle.subprocess, "run", self.depmod):
            bundle.main()

    def test_selected_module_and_order(self):
        self.collect()
        self.assertEqual([p.name for p in bundle.first_stage(self.pkg)],
                         ["dependency.ko", "root.ko"])
        self.pack()
        directory = self.dist / "aosp-first-stage/lib/modules"
        self.assertEqual((directory / "modules.load").read_text(),
                         "dependency.ko\nroot.ko\n")
        self.assertEqual({p.name for p in directory.glob("*.ko")},
                         {"dependency.ko", "root.ko"})
        with patch.object(sys, "argv", ["coverage", str(self.out), str(self.dist)]):
            coverage.main()
        for name in ["first-stage", "recovery", "system-dlkm", "vendor-dlkm", "observed-rom-modules"]:
            self.assertTrue((self.dist / (name + "-coverage.tsv")).is_file())
        with (self.dist / "observed-port-priority.tsv").open() as stream:
            self.assertEqual(len(list(csv.DictReader(stream, delimiter="\t"))), 572)

    def test_sun_reference_clock_roots_and_native_storage(self):
        names = set(map(collector.canonical, collector.FIRST_STAGE_ROOTS))
        required = {"gpucc_sun", "dispcc_sun", "camcc_sun", "cambistmclkcc_sun",
                    "videocc_sun", "evacc_sun", "sdhci_msm", "cqhci"}
        self.assertTrue(required <= names)
        self.assertTrue(required <= coverage.module_names(
            (HERE / "lineage-first-stage.list").read_text().splitlines()))
        self.assertFalse(names & set(map(collector.canonical, collector.LATE_ROOTS)))

    @unittest.skipUnless(shutil.which("cc"), "host C compiler unavailable")
    def test_rpmh_ioctl_and_ddr_bounds(self):
        binary = self.root / "test-rpmh-layout"
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                        str(HERE / "test-rpmh-layout.c"), "-o", str(binary)], check=True)
        subprocess.run([str(binary)], check=True)

    def test_v4_stats_are_late_and_partial_rpmh_is_a_candidate(self):
        early = set(map(collector.canonical, collector.FIRST_STAGE_ROOTS))
        late = set(map(collector.canonical, collector.LATE_ROOTS))
        v4 = {"qcom_cpuss_sleep_stats_v4", "qcom_rpmh_stats_v4"}
        self.assertTrue(v4 <= late)
        self.assertFalse(v4 & early)
        self.assertIn("qcom_cpuss_sleep_stats_v4", coverage.module_names(
            (HERE / "lineage-vendor-dlkm.list").read_text().splitlines()))
        self.assertEqual(coverage.CANDIDATES["qcom_stats"], ("qcom_rpmh_stats_v4",))
        self.assertEqual(coverage.resolve("qcom_stats", lambda name:
                         ("built", name + ".ko") if name in v4 else ("missing", "")),
                         ("candidate-built", "qcom_rpmh_stats_v4.ko"))
        self.assertNotIn("qcom_rpmh_stats_v4", coverage.module_names(
            (HERE / "lineage-dodge-observed.list").read_text().splitlines()))

    def test_smp2p_sleepstate_reference_partition(self):
        self.assertIn("smp2p_sleepstate", collector.LATE_ROOTS)
        self.assertNotIn("smp2p_sleepstate", collector.FIRST_STAGE_ROOTS)
        self.assertIn("smp2p_sleepstate", coverage.module_names(
            (HERE / "lineage-vendor-dlkm.list").read_text().splitlines()))
        self.assertIn("smp2p-sleepstate", port_inputs.GROUPS)

    @unittest.skipUnless(shutil.which("cc"), "host C compiler unavailable")
    def test_iommu_ranges_and_partial_port(self):
        binary = self.root / "test-iommu-ranges"
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                        str(HERE / "test-iommu-ranges.c"), "-o", str(binary)], check=True)
        subprocess.run([str(binary)], check=True)
        self.assertIn("qcom_iommu_util", collector.FIRST_STAGE_ROOTS)
        report = json.loads((HERE / "boot-port-blockers.json").read_text())
        iommu = next(g for g in report["groups"] if g["name"] == "iommu")
        self.assertIn("qcom_iommu_util.ko", iommu["partial_modules"])

    def test_gunyah_native_provider_not_legacy_replacement(self):
        (self.out / ".config").write_text("CONFIG_GUNYAH=y\nCONFIG_GUNYAH_QCOM_TRUSTED_VM=m\n")
        self.dist.mkdir(exist_ok=True)
        coverage.gunyah_native_report(self.out, self.dist,
            {"gunyah_rsc_mgr": "drivers/virt/gunyah/gunyah_rsc_mgr.ko"},
            {"gunyah_qtvm": "drivers/virt/gunyah/gunyah_qtvm.ko"})
        with (self.dist / "gunyah-native-provider.tsv").open() as stream:
            rows = {r["native_module"]: r for r in csv.DictReader(stream, delimiter="\t")}
        self.assertEqual(rows["gunyah_rsc_mgr.ko"]["value"], "y")
        self.assertEqual(rows["gunyah_rsc_mgr.ko"]["build_status"], "built-in")
        self.assertEqual(rows["gunyah_qtvm.ko"]["build_status"], "module")
        self.assertEqual(rows["gunyah_qcom.ko"]["build_status"], "not-found")
        self.assertNotIn("gh_rm_drv", coverage.CANDIDATES)
        self.assertIn("gh_ctrl", collector.LATE_ROOTS)
        self.assertNotIn("gh_ctrl", collector.FIRST_STAGE_ROOTS)
        for name in ("gh_dbl", "gh_msgq", "gh_rm_drv", "qrtr-gunyah"):
            self.assertIn(name, collector.FIRST_STAGE_ROOTS)
            self.assertNotIn(name, collector.LATE_ROOTS)
        report = json.loads((HERE / "boot-port-blockers.json").read_text())
        gunyah = next(g for g in report["groups"] if g["name"] == "gunyah")
        for name in ("gh_dbl.ko", "gh_msgq.ko", "gh_rm_drv.ko"):
            self.assertIn(name, gunyah["partial_modules"])
        qrtr = next(g for g in report["groups"] if g["name"] == "qrtr-gunyah")
        self.assertIn("qrtr_gunyah.ko", qrtr["partial_modules"])

    def test_secure_buffer_first_stage_root_and_partial(self):
        roots = set(map(collector.canonical, collector.FIRST_STAGE_ROOTS))
        for name in ("secure_buffer", "mem_buf", "mem_buf_dev", "mem_buf_msgq"):
            self.assertIn(name, roots)
            self.assertNotIn(name, collector.LATE_ROOTS)
        self.assertTrue((HERE / "secure-buffer.c").is_file())
        for name in ("mem-buf-gh.c", "mem-buf-dev-gh.c", "mem-buf-msgq.c",
                     "mem_buf_dma_buf.c"):
            self.assertTrue((HERE / "mem-buf" / name).is_file())
        config = (HERE / "dodge.config").read_text()
        self.assertIn("CONFIG_ZONE_DEVICE=y", config)
        self.assertIn("CONFIG_QCOM_MEM_BUF=m", config)
        self.assertIn("CONFIG_QCOM_MEM_BUF_MSGQ=m", config)
        report = json.loads((HERE / "boot-port-blockers.json").read_text())
        group = next(g for g in report["groups"] if g["name"] == "mem-buf")
        for module in ("secure_buffer.ko", "mem_buf.ko", "mem_buf_dev.ko",
                       "mem_buf_msgq.ko"):
            self.assertIn(module, group["partial_modules"])

    def test_observed_audit_evidence(self):
        audit = load("observed-audit")
        dist = self.root / "audit-dist"
        (dist / "aosp-first-stage/lib/modules").mkdir(parents=True)
        (dist / "storage-modules").mkdir()
        (dist / "kernel.config").write_text("CONFIG_FOO=m\n# CONFIG_BAR is not set\n")
        (dist / "kernel.release").write_text(RELEASE + "\n")
        (dist / "modules.builtin").write_text("kernel/drivers/builtin.ko\n")
        (dist / "modules.order").write_text("drivers/foo.o\n")
        (dist / "objects.list").write_text("FOO drivers/foo.o\n")
        with (dist / "aosp-all-modules.tsv").open("w") as stream:
            stream.write("module\tinstalled_path\tsha256\tvermagic\tsigner\thard_dependencies\n")
            stream.write(f"foo.ko\tkernel/drivers/foo.ko\tabc123\t{RELEASE} SMP\tTest\t\n")
        (dist / "aosp-first-stage/lib/modules/foo.ko").write_bytes(b"foo")
        (dist / "aosp-first-stage/lib/modules/modules.load").write_text("foo.ko\n")
        observed = self.root / "observed.list"
        observed.write_text("foo.ko\nbuiltin.ko\nmissing.ko\n")
        out = self.root / "audit-out"
        with patch.object(sys, "argv", ["observed-audit", str(dist), "--observed",
                                       str(observed), "--output-dir", str(out)]):
            audit.main()
        with (out / "observed-module-audit.tsv").open() as stream:
            rows = {row["observed_module"]: row for row in csv.DictReader(stream, delimiter="\t")}
        self.assertEqual(rows["foo.ko"]["status"], "built-and-packaged")
        self.assertEqual(rows["foo.ko"]["config_value"], "m")
        self.assertEqual(rows["builtin.ko"]["status"], "built-in")
        self.assertEqual(rows["missing.ko"]["status"], "missing")
        self.assertTrue((out / "observed-module-audit.md").is_file())

    def test_observed_priority_distinguishes_packaging_and_kunit(self):
        profiles = {"first-stage": {"early", "missing"}, "system-dlkm": {"system"},
                    "vendor-dlkm": {"vendor"}, "recovery": set(), "kunit": {"test"}}

        def first(name):
            return ("built-not-packaged", "drivers/early.ko") if name == "early" else ("missing", "")

        def later(name):
            return ("built", "drivers/system.ko") if name == "system" else ("missing", "")

        self.dist.mkdir(exist_ok=True)
        coverage.priority_report(self.dist, ["early.ko", "missing.ko", "system.ko",
                                 "vendor.ko", "test.ko"], profiles, first, later)
        with (self.dist / "observed-port-priority.tsv").open() as stream:
            rows = list(csv.DictReader(stream, delimiter="\t"))
        self.assertEqual([row["observed_module"] for row in rows],
                         ["early.ko", "missing.ko", "vendor.ko", "system.ko", "test.ko"])
        self.assertEqual(rows[-1]["next_action"], "test-only-reference")
        self.assertEqual(rows[0]["status"], "built-not-packaged")

    def test_all_modules_and_partition_dependencies(self):
        self.collect()
        self.pack()
        manifest = (self.dist / "aosp-all-modules.tsv").read_text()
        self.assertIn("kernel/drivers/late.ko", manifest)
        refs = self.root / "refs"
        refs.mkdir()
        profiles = {"first-stage": "root.ko\nbuiltin.ko\nlate.ko\n",
                    "system-dlkm": "dependency.ko\n",
                    "vendor-dlkm": "root.ko\nmissing.ko\n",
                    "recovery": "root.ko\n"}
        for name, contents in profiles.items():
            (refs / f"lineage-{name}.list").write_text(contents)
        partition.prepare(self.dist, self.out, refs)
        report = json.loads((self.dist / "boot-partition-plan.json").read_text())
        self.assertFalse(report["flash_ready"])
        self.assertEqual(report["installed_modules"], 3)
        self.assertEqual(report["candidate_coverage"]["first-stage"],
                         {"candidate": 1, "built-in": 1, "not-in-first-stage": 1})
        self.assertEqual(report["candidate_coverage"]["vendor-dlkm"],
                         {"candidate-cross-partition-deps": 1, "missing-exact-name": 1})
        self.assertIn("dependency=first-stage,system-dlkm",
                      (self.dist / "boot-partition-plan.tsv").read_text())

    def test_reject_extra_installed_module(self):
        self.collect()
        (self.stage / "kernel/drivers/extra.ko").write_bytes(b"stale")
        with self.assertRaisesRegex(SystemExit, "differs from Kbuild"):
            self.pack()

    def test_reject_non_first_stage_wrong_release(self):
        self.collect()
        original = self.modinfo

        def late_modinfo(args, **kwargs):
            if args[2] == "vermagic" and Path(args[-1]).stem == "late":
                return "6.6.0 SMP"
            return original(args, **kwargs)

        self.modinfo = late_modinfo
        with self.assertRaisesRegex(SystemExit, "Wrong module release"):
            self.pack()

    def test_effective_merged_binding_status(self):
        def padded(data):
            return data + b"\0" * (-len(data) % 4)

        def token(value):
            return struct.pack(">I", value)

        def node(name):
            return token(1) + padded(name + b"\0")

        def prop(name, value):
            idx = {b"compatible": 0, b"status": 11}[name]
            return token(3) + struct.pack(">II", len(value), idx) + padded(value)

        strings = b"compatible\0status\0"
        block = (node(b"") + node(b"disabled-parent")
                 + prop(b"status", b"disabled\0")
                 + node(b"cc") + prop(b"compatible", b"qcom,c1dcvs-v2\0")
                 + token(2) + token(2)
                 + node(b"router") + prop(b"compatible", b"qcom,qrtr-gunyah\0")
                 + token(2) + token(2) + token(9))
        offset = 56  # Header and empty reservation block.
        string_offset = offset + len(block)
        header = struct.pack(">10I", 0xd00dfeed, string_offset + len(strings),
                             offset, string_offset, 40, 17, 16, 0,
                             len(strings), len(block))
        tree = self.root / "merged.dtb"
        tree.write_bytes(header + bytes(16) + block + strings)
        rows = port_inputs.bindings(tree, "test")
        self.assertIn(("test", "c1dcvs", "qcom,c1dcvs-v2", 0, 1), rows)
        self.assertIn(("test", "qrtr-gunyah", "qcom,qrtr-gunyah", 1, 0), rows)
        self.assertIn(("test", "display-gpu", "(not present)", 0, 0), rows)
        tree.write_bytes(tree.read_bytes()[:-1])
        with self.assertRaisesRegex(ValueError, "Invalid FDT bounds"):
            list(port_inputs.fdt_nodes(tree))

    def test_proxy_consumer_packaging_contract(self):
        config = (HERE / "dodge.config").read_text()
        objects = (HERE / "objects.list").read_text().splitlines()
        stage = (HERE / "stage.sh").read_text()
        self.assertIn("CONFIG_REGULATOR_PROXY_CONSUMER=m", config.splitlines())
        self.assertIn("REGULATOR_PROXY_CONSUMER drivers/regulator/proxy-consumer.o", objects)
        self.assertIn("proxy-consumer", collector.FIRST_STAGE_ROOTS)
        self.assertIn('cp "$lineage/$reg/proxy-consumer.c" "$tmp/$reg/proxy-consumer.c"', stage)
        self.assertIn('cp "$lineage/include/linux/regulator/proxy-consumer.h" "$tmp/include/linux/regulator/proxy-consumer.h"', stage)
        self.assertIn("obj-$(CONFIG_REGULATOR_PROXY_CONSUMER) += proxy-consumer.o", stage)
        self.assertIn("config REGULATOR_PROXY_CONSUMER", stage)

    def test_rpmh_legacy_driver_contract(self):
        source = (HERE / "qcom-rpmh-regulator-legacy.c").read_text()
        self.assertIn("#include <linux/of_platform.h>", source)
        for text in ("qcom,rpmh-vrm-regulator", "qcom,rpmh-arc-regulator",
                     "qcom,rpmh-xob-regulator", "qcom,rpmh-pbs-regulator",
                     "rpmh_regulator_probe", "aggregate_requests",
                     "handle_arc_enable", "reorder_cmds",
                     "send_aggregate_requests", "RPMH_SLEEP_STATE",
                     "RPMH_WAKE_ONLY_STATE", "devm_regulator_proxy_consumer_register",
                     "regulator_proxy_consumer_sync_state", ".sync_state",
                     "cmd_db_read_addr", "cmd_db_read_aux_data", "cmd_db_read_slave_id"):
            self.assertIn(text, source)
        self.assertNotIn("devm_regulator_debug_register", source)
        self.assertNotIn("ipc_log", source)
        stage = (HERE / "stage.sh").read_text()
        self.assertIn('cp "$here/qcom-rpmh-regulator-legacy.c" "$tmp/$reg/qcom-rpmh-regulator-legacy.c"', stage)
        self.assertIn('cp "$lineage/include/dt-bindings/regulator/qcom,rpmh-regulator-levels.h" "$tmp/include/dt-bindings/regulator/qcom,rpmh-regulator-levels.h"', stage)
        self.assertIn("obj-$(CONFIG_REGULATOR_QCOM_RPMH) += qcom-rpmh-regulator-legacy.o", stage)
        objects = (HERE / "objects.list").read_text().splitlines()
        self.assertIn("REGULATOR_QCOM_RPMH drivers/regulator/qcom-rpmh-regulator-legacy.o", objects)
        self.assertIn("qcom-rpmh-regulator-legacy", collector.FIRST_STAGE_ROOTS)

    def test_legacy_power_labels(self):
        power = (HERE / "dodge-power.dtsi").read_text()
        usb = (HERE / "dodge-usb.dtsi").read_text()
        patch = (HERE / "sun-mtp.patch").read_text()
        check = (HERE / "check-dt.py").read_text()
        for text in (power, usb, check):
            for stale in ("dodge_l", "dodge_s", "dodge_bob", "dodge_vph"):
                self.assertNotIn(stale, text)
        self.assertNotIn("regulators-b", power)
        self.assertNotIn("qcom,pm8550", power)
        self.assertIn("vdd-supply = <&L4B>;", patch)
        self.assertIn("vccq-supply = <&pm_v8d_l1>;", patch)
        self.assertIn("vdd-supply = <&pm_v8d_l2>;", usb)
        self.assertIn("vdd18-supply = <&pm_humu_l15>;", patch)

    def test_rpmh_regulators_are_direct_rsc_children(self):
        stage = (HERE / "stage.sh").read_text()
        self.assertIn('python3 "$here/rpmh-dt.py" "$tmp/$dt"', stage)
        check = (HERE / "check-dt.py").read_text()
        self.assertIn('rsc + "/drv@2"', check)
        self.assertIn('direct apps_rsc RPMh regulator child', check)
        self.assertIn('strings("apps_rsc", "compatible", ["qcom,rpmh-rsc"])', check)
        self.assertIn('disabled apps_rsc', check)
        root = self.root / "dt"
        files = {
            "qcom/sun-regulators.dtsi": "&apps_rsc_drv2 {\n\trpmh-regulator-test {\n\t\tcompatible = \"qcom,rpmh-vrm-regulator\";\n\t};\n};\n",
            "oplus/sensor/dodge-sensor-23821.dtsi": "&apps_rsc_drv2 {\n\trpmh-regulator-ldob9 {\n\t\tcompatible = \"qcom,rpmh-vrm-regulator\";\n\t};\n};\n",
            "oplus/sensor/dodge-sensor-23821-T0.dtsi": "&apps_rsc_drv2 {\n\trpmh-regulator-ldob9 {\n\t\tcompatible = \"qcom,rpmh-vrm-regulator\";\n\t};\n};\n",
        }
        (root / "qcom/sun.dtsi").parent.mkdir(parents=True, exist_ok=True)
        (root / "qcom/sun.dtsi").write_text(
            "apps_rsc: rsc@16500000 {\n};\n")
        for rel, text in files.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        subprocess.run([sys.executable, "-B", str(HERE / "rpmh-dt.py"),
                        str(root)], check=True, capture_output=True, text=True)
        for rel in files:
            text = (root / rel).read_text()
            self.assertIn("&apps_rsc {", text)
            self.assertNotIn("&apps_rsc_drv2", text)
        bad = self.root / "bad-dt"
        (bad / "qcom").mkdir(parents=True)
        (bad / "qcom/sun.dtsi").write_text(
            "apps_rsc: rsc@16500000 {\n};\n")
        (bad / "qcom/sun-regulators.dtsi").write_text(
            "&apps_rsc {\n\trpmh-regulator-test {\n\t};\n};\n")
        result = subprocess.run(
            [sys.executable, "-B", str(HERE / "rpmh-dt.py"), str(bad)],
            capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Expected one &apps_rsc_drv2 block", result.stderr)

    def test_ufs_resource_and_leaf_must_both_be_available(self):
        tree = self.root / "test.dtb"
        bank = "/soc/rsc@16500000/rpmh-regulator-ldob17"
        leaf = bank + "/regulator-pm-humu-l17"
        nodes = {
            bank: {"compatible": "qcom,rpmh-vrm-regulator", "qcom,resource-name": "ldob17"},
            leaf: {"regulator-name": "pm_humu_l17"},
        }

        def read(node, key):
            return nodes[node][key]

        def verify():
            active = {bank} if dt.available(bank, nodes[bank], read) else set()
            dt.check_ufs_supplier(tree, leaf, active, nodes.__getitem__, read)

        verify()  # Both status properties omitted.
        for node in (bank, leaf):
            for status in ("ok", "okay"):
                with patch.dict(nodes[node], status=status):
                    verify()
            for status in ("disabled", "reserved", "fail"):
                with self.subTest(node=node, status=status), patch.dict(nodes[node], status=status):
                    with self.assertRaisesRegex(SystemExit, "UFS"):
                        verify()
        with patch.dict(nodes[leaf], compatible="other-driver"):
            with self.assertRaisesRegex(SystemExit, "invalid UFS regulator"):
                verify()
        with patch.dict(nodes[bank], {"qcom,resource-name": "ldob9"}):
            with self.assertRaisesRegex(SystemExit, "unexpected UFS RPMh resource"):
                verify()

    def test_dodge_boot_diagnostics(self):
        config = (HERE / "dodge.config").read_text().splitlines()
        for option in ("PANIC_TIMEOUT=10", "PSTORE_DEFAULT_KMSG_BYTES=131072",
                       "PSTORE=y", "PSTORE_RAM=y", "PSTORE_CONSOLE=y", "PSTORE_PMSG=y"):
            self.assertIn("CONFIG_" + option, config)
        objects = (HERE / "objects.list").read_text().splitlines()
        for obj in ("PSTORE_RAM fs/pstore/ram.o", "PSTORE_RAM fs/pstore/ram_core.o",
                    "ARM_PSCI_FW drivers/firmware/psci/psci.o"):
            self.assertIn(obj, objects)
        for name in ("dodge-soc.dtsi", "dodge-progress.patch"):
            self.assertIn("oneplus,dmesg-last", (HERE / name).read_text())
            self.assertIn("oneplus,ramoops-warm-reset", (HERE / name).read_text())

    def test_ramoops_sample(self):
        header = (HERE / "dodge-progress.h").read_text()
        sample = ramoops.SAMPLE
        self.assertIn(sample.rstrip().decode(), header.replace('" \\\n\t"', ''))
        self.assertEqual(ramoops.measure(sample * 2, sample), (2, 0, 0))
        damaged = bytearray(sample)
        damaged[0] ^= 0x05  # D (0x44) loses bit 2 and gains bit 0.
        rotated = damaged[13:] + damaged[:13]
        self.assertEqual(ramoops.measure(rotated, sample), (1, 1, 1))
        for data in (b"", b"\0" * 1024, b"\xff" * 1024, b"Android init " * 100):
            self.assertEqual(ramoops.measure(data, sample), (0, 0, 0))

    def test_ramoops_snapshot(self):
        dest = self.root / "capture"

        def pull(argv, check):
            self.assertEqual(argv, ["adb", "pull", "/sys/fs/pstore", str(dest)])
            (dest / "pstore").mkdir()
            (dest / "pstore/pmsg-ramoops-0").write_bytes(b"\0\r\n\xff")

        with patch.object(sys, "argv", ["ramoops.py", "--pull", str(dest)]), \
                patch.object(subprocess, "run", side_effect=pull), \
                patch.object(ramoops, "report") as report:
            ramoops.main()
            report.assert_called_once_with(dest / "pstore/pmsg-ramoops-0")
            with self.assertRaises(FileExistsError):
                ramoops.main()
        self.assertEqual((dest / "pstore/pmsg-ramoops-0").read_bytes(), b"\0\r\n\xff")

    def test_native_source_report_ignores_uncommitted_ports(self):
        repo = self.root / "ack"
        repo.mkdir()
        subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
        real = repo / "net/qrtr/mhi.c"
        real.parent.mkdir(parents=True)
        real.write_text("/* native */\n")
        subprocess.run(["git", "-C", str(repo), "add", "net"], check=True)
        subprocess.run(["git", "-C", str(repo), "-c", "user.name=Test",
                        "-c", "user.email=test@example.invalid", "commit", "-qm",
                        "test"], check=True)
        (real.parent / "gunyah.c").write_text("/* staged port input */\n")
        self.dist.mkdir(exist_ok=True)
        port_inputs.audit_sources(repo, self.dist)
        report = (self.dist / "boot-port-native-sources.tsv").read_text()
        self.assertIn("qrtr-gunyah\tnet/qrtr/mhi.c\tpresent", report)
        self.assertIn("qrtr-gunyah\tnet/qrtr/gunyah.c\tnot-present", report)

    def test_observed_profile_only_public_reference_names(self):
        def names(path):
            return {coverage.key(line.split("#", 1)[0].strip())
                    for line in path.read_text().splitlines()
                    if line.split("#", 1)[0].strip()}
        public = set()
        for profile in ("first-stage", "recovery", "system-dlkm", "vendor-dlkm", "kunit"):
            public |= names(HERE / f"lineage-{profile}.list")
        observed = names(HERE / "lineage-dodge-observed.list")
        self.assertEqual(len(observed), 572)
        self.assertTrue(observed <= public)
        self.assertEqual(len(observed & names(HERE / "lineage-first-stage.list")), 123)

    def test_active_rom_capture(self):
        self.collect()
        self.pack()
        active = self.root / "loaded.txt"
        active.write_text("root 4096 0 - Live 0x0\nmissing_driver 8192 0 - Live 0x0\n")
        with patch.object(sys, "argv", ["coverage", str(self.out), str(self.dist),
                                       "--active-modules", str(active)]):
            coverage.main()
        report = json.loads((self.dist / "rom-boot-readiness.json").read_text())
        self.assertEqual(report["coverage"]["active-rom-modules"], {"built": 1, "missing": 1})
        self.assertFalse(report["actual_boot_verified"])
        self.assertFalse(report["rom_binary_verified"])
        self.assertEqual(report["reference_running_kernel"], "6.6.164-4k-g2d6daf0b0524")
        self.assertEqual(report["observed_profile_module_count"], 572)

    def test_reject_invalid_active_capture(self):
        active = self.root / "loaded.txt"
        active.write_text("cat: Permission denied\n")
        with self.assertRaisesRegex(SystemExit, "Invalid /proc/modules"):
            coverage.proc_modules(active)

    def test_reject_wrong_release(self):
        self.collect()
        self.bad_release = True
        with self.assertRaisesRegex(SystemExit, "Wrong module release"):
            self.pack()

    def test_reject_missing_required_signer(self):
        self.collect()
        self.bad_signer = True
        with self.assertRaisesRegex(SystemExit, "signature missing"):
            self.pack()

    def test_reject_module_mismatch(self):
        self.collect()
        (self.pkg / "drivers/root.ko").write_bytes(b"not-same-build")
        with self.assertRaisesRegex(SystemExit, "differs from modules_install"):
            self.pack()

    def test_reject_missing_supplier(self):
        (self.stage / "kernel/drivers/dependency.ko").unlink()
        with self.assertRaisesRegex(SystemExit, "Missing boot provider"):
            self.collect()


if __name__ == "__main__":
    unittest.main()
