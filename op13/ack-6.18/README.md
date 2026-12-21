# OnePlus 13 (dodge) on Android 17 ACK

This is an experimental source port for AOSP. Do not flash the artifacts.
The branch keeps LineageOS 6.6 at the repository root as the driver source
and reference build. The 6.18 targets compile a separate Google ACK checkout
pinned to [android17-6.18-2026-12_r1](https://android.googlesource.com/kernel/common/+/17b650a4e41bcd55cf8ae2502bf4cb410fd0452c).
No changes to the root kernel version are needed.

## Building

Run the persistent baseline workflow on the port-6.18 ref. The port branch
defines four targets. The default branch still runs the original baseline.

* `ack-probe` checks each Kconfig selection in `objects.list`, compiles the
  listed ARM64 objects, builds eight DTBs and four DTBOs and applies all
  32 combinations. The resulting trees are checked in temporary storage.
* `ack-image` performs those checks before building Image and in-tree modules.
* `aosp-boot` also installs the same-build modules and validates the AOSP
  first-stage inputs and pinned DTBO sizes and hashes. The artifact includes
  `packaging-manifest.json` and `packaging-readiness.tsv`. These are staging
  reports. The job does not produce flashable images.
* `baseline-6.6` builds LineageOS 6.6 with the original toolchain.

For local use, put sm8750, sm8750-devicetrees and sm8750-modules side by side
at the revisions in the workflow. Run the following from sm8750 with the
host dependencies installed, including ccache, dtc, fdtget and readelf.
ACK uses a pinned Google kernel-build-tools pahole (at least v1.27)
with its own runtime, cached alongside Clang. The system pahole is left
unchanged for 6.6 builds. BTF must remain enabled.

```sh
export LLVM_DIR=/path/to/clang-r596125/bin
export DIST_DIR="$(mktemp -d)"
bash op13/ack-6.18/build.sh
```

Set BUILD_IMAGE=true to also link the experimental kernel. The scripts own
the ACK directory under `~/.cache/op13-618/sources` and regenerate selected
files from Git and the port patches. Keep edits in this repository. To use
a different cache root, set OP13_CACHE. Normal runs preserve unchanged file
timestamps and reuse the output directory. CLEAN_BUILD=true uses temporary
output and still reuses the compiler cache.

The workflow caches every pinned input after its first download: Clang,
pahole, the ACK source, hardware reference sources and the pinned device
tree (plus the external module checkout for `baseline-6.6`) live under
`~/.cache/op13-618`. Later runs verify the pinned revision and reuse the
checkout without network access. ACK targets do not fetch the external
module repository. The persistent output directory and ccache make later
builds incremental.

## Module audit and first boot chain

`observed-audit.py` writes `observed-module-audit.tsv`, `.json` and `.md` into
the aosp-boot output. Each of the 572 module names observed on the working 6.6
kernel gets a status from the same-build `kernel.config`, `modules.builtin`,
`modules.order`, `aosp-all-modules.tsv` (sha256, vermagic, signer, hard
dependencies) and the packaged directories. Renamed candidates are reported as
candidates only. Boot-essential entries are marked from the stock vendor_boot
first-stage list. `boot-chain-audit.py` checks the DTB/DTBO set, first-stage
load order and hard-dependency closure, key config options and the gaps against
`stock-vendor-boot.json`, which `vendor-boot-evidence.py` extracts from a local
stock vendor_boot and dtbo image. Committed report copies live in `reports/`.
`secure_buffer` is ported on top of the native ACK SCM memory assign call;
`mem_buf`, `mem_buf_dev` and `mem_buf_msgq` build on it and `gh_rm_drv`.
The stock first-stage Gunyah modules, `secure_buffer` and the mem_buf modules
are included in the flat first-stage bundle. None of these reports prove
probe or device boot.

## Scope

The physical Sun TLMM binding uses a different register base than the
upstream SM8750 DT. Keep the vendor pin groups, PDC map, UFS reset offsets
and reserved GPIOs. The Sun TCSR provider has no clock input phandles.
The RPMh provider uses the vendor XO pad and CXO divisors and extra clock
slots. The DT wrappers adapt .dts overlays to ACK .dtso rules without
changing the LineageOS checkout. check-bindings.py checks the source tables
before compilation. The 25 RPMh slots include the two display-conditional
slots in the downstream source. Availability of optional clocks depends on
the command database.

## Hardware reference sources and AOSP bring-up

The target remains LineageOS/AOSP on the existing pinned ACK and LineageOS
device trees. The stock-ROM port at
[palazik/op13_kernel_6.18, test-95](https://github.com/palazik/op13_kernel_6.18/tree/ddd6fdf70554be3c9fc86321293232638ddba22b)
is a hardware reference. Its README reports booting ColorOS; that does not
establish that its binaries or init scripts work on AOSP. The Qualcomm
SM8850 Sun sources referenced by that project and the original OnePlus
SM8750 and SM8850 vendor module trees are now pinned in
`reference-sources.json`. The SM8850 revisions follow the provenance files
in [JiaqiLi404's port](https://github.com/JiaqiLi404/android_kernel_618_for_sm8550);
the SM8750 revision is independently pinned to the OnePlus 13 source release.
The sources retain their own licenses and are used as references only.

The workflow's `reference_sources` input (enabled by default) caches
these hardware trees in the dedicated persistent
`$OP13_CACHE/reference-sources` directory. Git sparse checkouts avoid
unrelated trees. The first use downloads them, subsequent builds verify
and reuse their exact commit IDs without a network update.
No script from these repositories is run. The existing
`driver-sources.tsv` also gains columns for literal-compatible matches
in all three source trees; the index is cached by immutable source revision.
A literal match is only a driver candidate, including matches to disabled
nodes. Existing staged ACK drivers
continue to build against our own kernel configuration. This is a source
integration step, not a wholesale import of the vendor runtime stack.
For local builds use `CACHE_REFERENCE_SOURCES=true`.

### Early boot records

The staged DT retains the recovery-observed no-map region of 0x240000 bytes
at 0x880000000. The legacy Qualcomm ramoops node stays disabled. Upstream
ramoops normally allocates crash records first. The dodge patch honors
`oneplus,dmesg-last` to keep the recovery console at the original offset.
Trees without the property retain the upstream allocation order.

| Offset | Size | Use on 6.18 |
|---|---|---|
| 0x000000 | 0x040000 | Console with printk and `DODGE-STAGE` checkpoints |
| 0x040000 | 0x100000 | Android pmsg |
| 0x140000 | 0x100000 | Four 0x40000-byte oops/panic slots |

Use the kernel and DTs from the same build. The 6.6 recovery can read
the console at the original offset. It still treats the last 2 MiB as
pmsg and can overwrite the new crash area. Reading `dmesg-ramoops-*`
requires a reader with the new layout. Capture pstore on the first
available recovery boot, before starting Android again. A 10-second
panic timeout is the kernel default. Boot arguments, userspace and
watchdog resets can override it. The pstore kmsg budget is 128 KiB.
The build checks both settings after olddefconfig, compiles the patched
ramoops and PSCI objects and checks the reservation and reset policy in
every merged tree.

#### Checking retention across a restart

Only the active Dodge DT owns the reservation when it advertises
`oneplus,dmesg-last`. The driver ignores disabled candidates and legacy
command-line devices in this case. After copying out any previous console
it writes a known sample through the normal console ring and reads it back
before registering pstore. Look for `DODGE-RAMCHECK live readback OK` in
the running 6.18 kernel's dmesg. This only checks the initial sample.

The Dodge PSCI node opts in with `oneplus,ramoops-warm-reset`. On a default
Linux restart with no target, an empty target or `recovery`, the driver
requests SYSTEM_RESET2 warm reset if advertised. Explicit reboot policy
and other named targets keep their usual behavior. If the new request
returns, the driver falls back to SYSTEM_RESET. The `DODGE-RESET` message
records intent before calling firmware. The message contains another
sample in case the initial one has scrolled out. A barrier orders writes
before the reset call. Firmware, watchdog resets and forced power cycles
can still clear or damage DRAM. A stock DT lacks this opt-in.

With Python 3.10+ and adb on PATH, run from this directory. Each capture
requires a new destination. Neither command reboots the phone.

```sh
# Optional, while testing 6.18 with an authorized adb and dmesg access
python ramoops.py --live live-618.txt
# In the first available recovery, before another restart
python ramoops.py --pull recovery-01
# Offline analysis of existing raw files
python ramoops.py console-ramoops-0 pmsg-ramoops-0
```

Keep the original binary files. The checker estimates directional bit
changes only in likely matches for the known sample or repeated message
prefixes. A missing match is inconclusive. A readable console can still
wrap and lose older lines. Compare live output with the recovery copy
from the same test. A healthy live sample followed by damaged retained
bytes narrows the problem to the interval after the readback, including
firmware reset and the recovery reader.

The base DT trims the merged AOP/TME/UEFI dump region to end at 0x81ce4000 so
it does not overlap the OPLUS `botloader_mem` UEFI log region. The overlap
warning reported by `of_reserved_mem` is only a diagnostic and does not
cancel the ramoops reservation; the source of the bit errors seen in the
persistent console log is still unverified.
The address was observed on one device; validate memory on other boards.
This requires the adapted DT to be used at boot. A working recovery with
the same address does not prove that the failed kernel reached ramoops
or that the firmware retained its log.

A full image build now emits the exact kernel release, System.map,
built-in module lists, and a `first-stage-coverage.tsv` report against the
[pinned LineageOS vendor ramdisk list](https://github.com/LineageOS/android_device_oneplus_sm8750-common/blob/847d661973456e7d592959bbc0fc81397c57fe6c/modules.list.msm.sun).
The report distinguishes linked, packaged, built-in and missing modules
from renamed driver candidates needing binding/probe validation. The
reference list includes several SoCs, so a missing filename is not by
itself a missing dodge driver. `storage-modules/modules.load.candidate`
is a diagnostic hard-dependency ordering, not a vendor ramdisk load list.
Full module/DT compatibility, vendor_boot and DLKM integration, and AOSP
userspace and on-device tests remain required. No stock-ROM-specific root,
performance policy, or security changes are imported.

## Storage and USB

The port uses SM8750 GCC and the AP interconnect providers from ACK.
`map-dt.py` translates shared symbolic IDs for both base and overlay sources.
The staged Sun files use two-cell AP interconnects with one AP BCM voter.
The UFS DDR path keeps the always tag and CPU configuration uses active-only.
Separate camera, display and PCIe offload votes remain unported.

The AP RSC hosts RPMh clocks, the BCM voter, RPMh power domains and regulator
banks. The overlay report separates enabled banks from all 78 direct
children. The UFS checks follow nine supply properties to eight distinct
phandles and verify both the bank and the leaf against the legacy driver.
GCC uses CX and MX as parents based on the Sun GCC voltage votes.
The UFS OPPs cover 100 and 403 MHz with the vendor nine-clock layout, including
the host's ICE clock. SCM has a crypto to DDR path. The OnePlus QMP variant
adds QREF and REFGEN to the PHY bulk sequence. The host holds the shared reset
reference rail while bound. Parent supplies for the eleven LDOs follow the
SM8750 MTP reference topology and the voltage limits in sun-regulators.dtsi.
Verify these assumptions, rail sequencing, gear transitions and suspend on
both OnePlus board revisions before considering any deployment.

An ack-image build collects the linked storage and ported clock modules and
their modinfo dependencies in storage-modules/ alongside dependencies.tsv. It needs kmod
(modinfo). The set includes DT providers explicitly and the SMEM, SPMI, LLCC, IPCC,
SMP2P and hwspinlock modules that the SM8750 vendor ramdisk loads in the
first stage, but it is not a complete vendor ramdisk or a modules.load file.
A successful build does not establish that any driver can probe on the phone.

The PMIH010x repeater
uses the existing no-trim configuration as an experimental assumption.
The USB wrapper uses the two-node binding. USB role switching, DP alternate
mode, storage power transitions and inline encryption need device testing.

`overlay-tests.txt` records each merged tree test. `driver-sources.tsv` lists
literal C compatible matches for all base and overlay files, including
disabled nodes. A source match does not prove Kconfig selection, successful
probe or runtime support. Macro-generated matches can be missed.
Run the inventory independently with
`python3 op13/ack-6.18/inventory.py /path/to/ack /path/to/dist`.

## GPU clocks

ACK 6.18 has no SM8750 GPU clock controller. The port stages the downstream
Sun `gpucc-sun` driver with its original register, clock, reset and GDSC
tables. The stage removes the downstream VDD voting fields that the ACK
clock framework no longer provides, deletes the vendor VDD supply
phandles from the GPU clock nodes, and registers the GPU_CC controller
and the GX_CLKCTL power domain provider. GX_CLKCTL uses `.use_rpm` and
the GX_CLKCTL supply is removed so ACK attaches its parent GPU_CC GDSC.
The two RCGs use ACK shared ops with hardware clock control, and the PLL
setup uses the ACK configuration path without the vendor calibration
field. Clock rates, GDSC power-on and power collapse still need device
testing before a GPU driver is enabled.

## Display clocks

ACK 6.18 has no SM8750 display clock controller. The port stages the
downstream Sun `dispcc-sun` driver with its original clock, reset and GDSC
tables and the vendor display clock binding. The stage removes downstream
VDD voting, the display CRM performance control and the `DISABLE_TO_OFF`
PLL flag. The DTS removes the vendor VDD supplies, attaches the MMCX
RPMh power domain and runs the staged driver with `.use_rpm`; PLL and
always-on register setup runs from the ACK driver data callback after
the domain is powered on. Hardware-clocked RCGs use shared ops.
`dispcc_mx` is populated as a child device while the parent runtime PM
reference is held. DSI and DP PHY parent clocks, GDSC power transitions
and clock rates need device testing with the display stack before
enabling a panel.

## Display and DRM status

ACK 6.18 contains upstream `qcom,sm8750-mdss`, `qcom,sm8750-dpu` and
`qcom,sm8750-dsi-phy-3nm` driver support and an upstream SM8750 `dispcc`
driver, but this port does not stage the upstream SM8750 MDSS/DPU/DSI
and panel device tree nodes or a OnePlus dodge panel driver. The boot
config keeps `CONFIG_DRM_MSM` disabled, and the vendor 6.6 `msm_drm.ko`
cannot load on 6.18. The clock, RSC and power-domain changes in this
patch are intended to let the display clock controllers register and keep
their hardware powered, but they do not by themselves bring up the panel;
clock probe, register access and display output still need a kernel build
and device test. A working display still needs the MDSS/DPU/DSI/panel DT, a
compatible panel driver and the vendor display techpack ported to 6.18.

## Camera clocks

The port stages the downstream `camcc-sun` and `cambistmclkcc-sun` drivers
with their original clock and reset tables and vendor bindings. The stage
removes VDD voting and CRM performance hooks, attaches the MMCX/MXC RPMh
power domains to CAMCC, attaches MX to CAMBISTMCLKCC to match its
`vdd_mx-supply`, removes the vendor VDD supplies and uses shared RCG ops
with hardware clock control. Both drivers use `.use_rpm` and the ACK driver
data callback so PLL and always-on setup runs after the power domain is
enabled; whether this avoids unpowered register access and the shared RCG
parking warnings in probe still needs device testing. CAMCC PLLs use the
ACK Taycan ELU path. The camera BIST MCLK PLL uses true RIVIAN ELU
support added to the staged ACK `clk-alpha-pll` files: the extra
CONFIG_CTL_U2 register at 0x28 and TEST_CTL/TEST_CTL_U at 0x2c/0x30 match
the vendor register map and configure sequence. Camera parent clocks, MCLK
output and resets need testing with the camera drivers before enabling
image sensors.

## Video and EVA clocks

The port stages the downstream `videocc-sun` and `evacc-sun` drivers with
their original clock, reset and GDSC tables and vendor bindings. The stage
removes VDD voting, attaches the MMCX/MXC RPMh power domains, removes the
vendor VDD supplies and uses shared RCG ops with hardware clock control.
Both drivers use `.use_rpm` and the ACK driver data callback, which runs
the PLL, the sunv1 video divider fixup, the v2 register updates and the
always-on writes after the power domain is enabled. Video GDSCs need
device testing.

## Debug clocks

The port adds a minimal ACK-compatible `clk-debug` framework and stages the
downstream Sun `debugcc-sun` driver for `qcom,sun-debugcc`. It registers the
measurement-only dummy clocks and the per-controller debug muxes, maps their
regmaps from the DT phandles, and exposes the `clk_measure` debugfs file.
The adaptation drops downstream VDD, CRM, trace, GDSC dump and runtime PM
clock-regmap hooks, and keeps a minimal `clk_dummy` implementation. Clock
measurement and debugfs access need device testing; the debugfs path uses
direct regmap access while the controller runtime PM state is unchanged.

## GENI buses and thermal monitoring

The private copy of sun-qupv3.dtsi uses three-cell GPI requests for the
two AP DMA controllers. SPI, I2C, UART and the I2C master hub use ACK
clock names and bindings. I3C and Q2SPI protocols require additional
drivers. The downstream ring-size and flag cells have no ACK equivalents.
Check real transfers and suspend/resume before using these paths.

The merged trees must keep the active Synaptics HBP device on SE4,
the SN-NCI device on SE0 and the NU1669 on hub I2C3. The check verifies
all four TSENS sensor counts. No charging policy or thermal trip changes
are included. Endpoint drivers and working thermal throttling still need
independent validation.

This development build disables Rust. It lacks the vendor QUP I3C mode API,
extra wake register programming, VM TLMM, external module builds, DLKM
partitions and boot packaging. Display, GPU, audio, modem, wireless, camera,
touch and charging still require integration and testing. Do not flash.

## Runner parallelism

The port workflow accepts a build_jobs choice. The default is 6. Local
builds use BUILD_JOBS and also default to 6 when it is unset. Auto schedules
one extra make job per three visible CPUs, so six vCPUs normally run
make -j8. This does not change the VM's CPU allocation.
The job count is capped at twice nproc and one job per 2 GiB of available
memory, with a minimum of one. Overlay checks run with at most six workers.

Compare wall time on equivalent builds with the same cache state. The
Actions summary reports process CPU seconds divided by wall seconds for
each measured phase. It excludes other VM processes and host activity.
Use build_jobs 8 for comparison, or lower the setting under memory pressure.


## AOSP boot inputs

The Sun CPUCP v2 AP mailbox implementation is derived from the pinned
SM8850 hardware reference, with the standard ACK mailbox and SCMI core.
The eight AP mailbox channels, IRQ and register windows are checked against
the Lineage device tree. The SCMI SRAM now uses the actual 1/1 address and
size cells of the SoC bus. CPU clock domains use the common SCMI protocol.
The Qualcomm SCMI vendor protocol 0x80 (`qcom_scmi_vendor`), its device
lookup client (`qcom_scmi_client`) and the downstream vendor operations are
ported with the firmware vendor id `Qualcomm` and supported version 1.0.
The companion DCVS clients still need their own ports, and the shared PDP
mailbox hardware is not ported. The PMIC SDAM, thermal alarm, PON, power-key
and RTC drivers use the native ACK implementations; storage, encryption,
device mapper and Binder options are explicitly requested.

The `qcom,ice-use-hwkm` UFS property now enables the ACK ICE HWKM path so
userdata can use hardware-wrapped keys instead of raw keys. The downstream
`qcom-reboot-reason` driver writes the OnePlus restart reasons to the PMIC
SDAM `restart_reason` nvmem cell, and `pmic-pon-log` decodes the SDAM PON
log without the downstream ipc logging framework. These modules build and
are included in the AOSP first-stage input set, but none has been tested on
the phone yet.

The Qualcomm DMA-BUF heap driver is ported to the ACK 6.18 dma-buf ops,
standard dma_map_sgtable paths and the new shrinker API. It registers the
qcom,system heap and the verified non-secure display CMA pool from
`qcom,dma-heaps` only. All other vendor/secure/carveout/TVM heaps are
logged and skipped before reserved-memory attachment. The shared
`mem_buf`, `mem_buf_dev` and `mem_buf_msgq` drivers are ported separately on
ACK 6.18 dma-buf, ZONE_DEVICE memremap_pages and Gunyah RM APIs; the TVM heap
caller is not ported and runtime VM permission flows are unverified.
Allocation, DMA mapping and page-pool failure paths are explicitly handled. The `qti-iommu` logger
(`QTI_IOMMU_SUPPORT`) is also ported as `iommu-logger.ko` for downstream
IOMMU debug consumers; the ACK arm-smmu driver does not call it yet.

Use the `aosp-boot` workflow target or set both BUILD_IMAGE=true and
BUILD_AOSP_BOOT=true for a local build. The output includes:

* Image, all eight DTBs, four DTBOs and the effective kernel configuration.
* `aosp-kernel/lib/modules/<kernel-release>/` — all Kbuild-installed in-tree
  modules, including dependency metadata. Kbuild controls stripping and
  signing according to its existing configuration.
* `aosp-first-stage/lib/modules/` — the audited boot-provider module subset
  with a dependency-first modules.load and relocated depmod metadata.
* `aosp-first-stage-modules.tsv` — release, SHA256 and signer metadata;
  `aosp-*-depmod.log` — dependency checks.
* `aosp-all-modules.tsv` — checks the entire installed module set against
  modules.order, installed hard dependencies, metadata and SHA256.
* `boot-partition-plan.tsv/json` — exact-name placement candidates and
  cross-partition hard dependencies. Not a partition image or load list.
* First-stage, system_dlkm and vendor_dlkm reference coverage tables.
  These compare names to the pinned Lineage lists, not ABI compatibility.
* `vendor-modules/` — the compiled OnePlus service modules and display helper.
  `service-modules.py` checks their ELF headers, `.modinfo` names, full
  vermagic against in-tree modules, `__versions` CRCs against the same-build
  `Module.symvers` plus `op13-vendor.symvers`, in-tree prerequisites and the
  dependency-first load order. It writes `modules.tsv`, `load-order.txt`,
  `in-tree-prerequisites.tsv`, `device-manifest.tsv`, `service-modules.json`
  and `device-module-check.sh` into `vendor-modules/`. The build never loads
  a module on a device.

For a safe device preflight, copy only the module set and run the default
read-only check:

```sh
adb shell mkdir -p /data/local/tmp/op13-module-test
adb push "$DIST_DIR/vendor-modules" /data/local/tmp/op13-module-test/
adb push "$DIST_DIR/msm_drm.ko" /data/local/tmp/op13-module-test/
adb shell sh /data/local/tmp/op13-module-test/vendor-modules/device-module-check.sh
```

The check compares `uname -r`, SHA256, vermagic, in-tree first-stage
prerequisites and already-loaded target modules. It prints the planned
`insmod` order and loads nothing. `--load` is an explicit root-only opt-in
that runs `insmod` in dependency order, stops on the first failure and
prints a manual reverse `rmmod` list; it never unloads modules automatically.
If `CONFIG_MODULE_SIG_FORCE` is off, unsigned external modules can load but
taint the kernel, so review the warning in `service-modules.json` first.
Do not mix 6.6 modules with this 6.18 kernel.

This is an input to a matching AOSP device build, not an AK3 installer or
a replacement vendor_boot/DTBO/DLKM image. The ROM must be rebuilt with
the matching kernel, applicable DTs, first-stage ramdisk module list and
the correct 6.18 system/vendor DLKM modules. Device-specific external
modules, including display, GPU, touch, modem, audio and power/charging,
require their own ports and runtime verification. Do not combine 6.6
modules with these outputs. The reference stock ROM's init scripts and
security changes are not part of this port.

## LineageOS 24.0 dodge / 2026-12-15 target

The selected reference ROM is
`lineage-24.0-20261215-nightly-dodge-signed.zip`.
`lineage-24-dodge.json` records the public LineageOS source revisions
and BoardConfig-derived image format/partition settings. These are source
references, not verified metadata extracted from the signed ZIP. The exact
build manifest and packaged modules must be confirmed with the ROM itself.

The common device BoardConfig uses `modules.list.msm.sun` **plus**
`qrtr-gunyah.ko` for the normal vendor ramdisk, and a separate
`modules.load.recovery` for recovery. The coverage reports now include
both lists. The upstream SoC identity driver and QRTR core are requested
and included among the boot-provider roots; the downstream Gunyah QRTR
transport and other missing device drivers still require ports.

Normal builds now also emit `rom-boot-readiness.json`. Its coverage
counts are not a boot verdict. To prioritize modules actually used by
the running reference ROM, save its read-only `/proc/modules` output
to a local file, then set `LINEAGE_ACTIVE_MODULES=/path/to/capture.txt`
when building. This generates `active-rom-modules-coverage.tsv` in
addition to all source-list reports. A module loaded on the old kernel
is evidence of use, not proof that its 6.18 equivalent is compatible.

### Observed running-kernel baseline

The device owner confirmed `6.6.164-4k-g2d6daf0b0524`, matching the
pinned LineageOS kernel revision. Its /proc/modules capture contains
572 distinct names, including all 123 first-stage reference names and
18 KUnit test modules. All 572 names appear in the public pinned module
lists (including modules.kunit). Only those public names are retained
in `lineage-dodge-observed.list`; the original device capture, address
values, use counts and other device data are not stored in the repo.

Every Image build now produces `observed-rom-modules-coverage.tsv` and
an observed-profile section in `rom-boot-readiness.json`. A loaded
module need not be bound to dodge hardware, so another SoC's loaded
clock or pin driver is not automatically a requirement.

Added the standard system DMA-BUF heap and SCSI generic interface, plus
native remoteproc, Qualcomm GLINK/SMEM, SMD, QRTR SMD, QMI, sysmon and
MDT loader build dependencies. The existing PAS authentication path is
unchanged. No Sun PAS device-tree compatible strings are replaced:
the downstream and upstream remoteproc register windows, memory
regions and power-domain layouts differ. The Qualcomm secure/DMA heap
ABI, Gunyah transports, the IOMMU vendor helpers and the actual Sun
remoteproc attachments still need hardware-specific integration before
full AOSP boot can be claimed.

`boot-port-blockers.tsv` tracks selected Gunyah, mem_buf, QRTR, IOMMU,
DCVS and display/GPU modules against the pinned reference sources.
A built module does not establish ABI or hardware compatibility. The DT
validation requires the original UFS HWKM property and the explicitly
non-secure display CMA binding; it does not test runtime encryption.

### QRTR transport bring-up

The standard ACK MHI bus, QRTR MHI and QRTR TUN transports are requested
and included among the late build inputs. They are also listed in the
observed 6.6 LineageOS module set. These are native drivers, not aliases
for QRTR-Gunyah; there is no new device-tree binding, access-policy
change or claim of device connectivity. A partial `qrtr-gunyah.ko` is
now built from the pinned downstream source on the ACK
`qrtr_endpoint_register(ep, QRTR_EP_NID_AUTO)` API with a local packet
size helper. Its master path registers a VM power notifier that needs
the unported gunyah_loader VM lifecycle events, so device connectivity
is not claimed.

### C1DCVS SCMI client

The initial C1DCVS v2 port exposes only scalar firmware-reported settings
on the original `qcom,c1dcvs-v2` binding. Queries serialize with provider
removal and require an exact-size reply. It creates no new DT node, does
not write firmware defaults, and does not expose downstream tuning,
threshold controls or the kernel enable/disable API. The existing tested
DT combinations do not establish that this client binds on dodge. The
remaining DCVS framework, fast-path votes and firmware statistics
interfaces are not implemented by this status client.

### Port input evidence

Each overlay validation now writes `boot-port-dt-bindings.tsv` with the
number of enabled and disabled nodes for selected driver families on
each fully merged dodge variant. Parent status is included; absent
bindings are explicit. A separate `boot-port-native-sources.tsv` records
candidate source paths in the exact pristine ACK revision (not staged
vendor patches). Neither a present DT node nor a present source path
proves a matching ABI, successful probe or device support. These reports
do not expose physical addresses, edit device trees or change policy.

On the 32 currently validated merged combinations, both QRTR-Gunyah
nodes, the mem-buf and mem-buf-msgq nodes, and the DCVS/fast-path nodes
are enabled. The C1DCVS v2 binding does not occur in those combinations;
the new status client is a compiled candidate, not a confirmed device
attachment. This reinforces the priority of the real Gunyah and DCVS
provider ports over adding synthetic consumer nodes.

### Observed Lineage modules: first-stage closure and native provider work

The source-normalized observed list matches all 572 unique module names
in the owner's running LineageOS capture. In successful CI run
50455818252, six already-built exact Sun clock modules were not included
in the first-stage bundle. Their native dependency closure is now
requested with the first-stage roots, matching the reference list:
GPUCC, DISPCC, CAMCC, CAMBISTMCLKCC, VIDEOCC and EVACC.

The native ACK SDHCI MSM and CQHCI modules are also requested among the
reference first-stage inputs. This does not enable the disabled SD slot
or alter the UFS/ICE path. Qualcomm RNG and the cfg80211/mac80211 wireless
stack are requested as late modules with their existing native behavior
and regulatory policy. These are supplier/build candidates, not claims
that the external vendor WLAN module or other hardware is functional.

Every Image build now generates `observed-port-priority.tsv` for the
entire 572-name observed baseline. It separates built-but-unbundled
first-stage providers, missing exact names, candidate aliases, later
DLKM references and test-only references. The reference profiles cover
multiple SoCs; ranking is a porting queue, not a guarantee that a loaded
module is required or bound. First-stage packaging now refers only to
an actual separately generated AOSP bundle, never to the collector's
combined early/late inputs.

### Audio and PMIC supplier expansion

The previous successful CI driver's source inventory records exact
native ACK matches for the original `qcom,bam-v1.7.0`,
`qcom,slim-ngd-v1.5.0`, `qcom,pm8350c-pwm` and `qcom,pmk8550-pwm`
bindings. The native BAM DMA, SLIMbus NGD controller, PDR helper and LPG
LED/PWM modules are now selected as late device-module inputs. The
native BAM driver keeps its normal remotely-controlled handling; no
ownership or DMA mapping overrides are introduced. The original
SLIMbus status is preserved. External audio codecs, firmware and
device-specific charging/thermal drivers still require their own ports.

All 32 merged combinations were rechecked locally: SDHCI and SLIMbus
NGD remain disabled, whereas TRNG, the remotely controlled BAM supplier,
and both referenced PMIC PWM nodes are enabled. These counts are DT
evidence only. Actual probe, DMA ownership and peripheral operation
remain untested.

### Firmware boot statistics

Ported the observed Lineage `boot_stats.ko` as a read-only diagnostic.
It checks the original boot-statistics and MPM counter DT resources,
their minimum sizes, and the nonzero DT counter frequency before
reading. It maps only the defined diagnostic fields, releases mappings
and DT references on every path, and logs elapsed firmware counters
without physical addresses or writes. No early boot dependency is
added: this is a late candidate matching the reference vendor list.

### CPUSS and RPMh v4 diagnostic counters

The pinned SM8750 source defines three CPUSS count and three residency
registers on `qcom,cpuss-sleep-stats-v4`. The adapted
`qcom_cpuss_sleep_stats_v4.ko` preserves the original six root-only
debugfs files, validates the DT MMIO window, uses per-device state,
retries a changing high word of a split residency counter, and removes
debugfs entries before devres releases the mapping.

The native 6.18 qcom_stats driver does not match the original
`qcom,rpmh-stats-v4` binding. A distinct `qcom_rpmh_stats_v4.ko` exposes
the three verified SoC sleep records (raw firmware counter ticks) at
`/sys/kernel/debug/qcom_rpmh_stats_v4/soc_sleep_stats`. The port checks
the mapped resource size and retries changing snapshots. It does not
send QMP commands or modify firmware state. This is deliberately a
partial candidate for qcom_stats, not a drop-in replacement for its
downstream ioctl, DDR votes, frequency synchronization, SMEM subsystem
or island-statistics ABI. Both drivers are late modules, and their
runtime bindings still need device confirmation.

All 32 local merged DT combinations contain exactly one enabled node
for each v4 binding. The local packaging suite checks that the new
modules remain late inputs and that the RPMh port is reported as a
candidate instead of an exact qcom_stats module. Full ACK compilation
and device probe remain outstanding.

### RPMh v4 vendor userspace and DDR query ABI

Expanded the v4 candidate with the original `/dev/stats` read-only
ioctl command family (0..13), including pointer-sized 32-bit/64-bit
command encodings and fixed-size 32-byte output records. The device
uses a restrictive default mode and the existing Android device
permission policy. SMEM requests use the explicit original subsystem
IDs and the DT `ss-name` allowlist; unavailable items are errors.
The three SoC sleep records and DDR table are validated before copyout.

The driver now implements the DDR frequency synchronization and
residency queries, subsystem AB/IB vote reads, CX level queries, DDR
change-history query and LLC active-SCID statistics reads, using the
original fixed QMP statistics requests and sized memory records.
No arbitrary QMP, DDR frequency setting or vote setting is exposed.
The CX API writes 28 entries for a 28-entry request (legacy code wrote
29); a caller requesting 29 explicitly receives the final level as
well. Old debugfs names for supported stats are restored, and the
previous v4 diagnostic file is retained.

This is still a distinct module/ABI candidate: the downstream
suspend-before/after sleep-debug API and island debugfs presentation,
actual HAL access under the ROM's ueventd/SELinux rules, firmware reply
semantics and runtime probe have not been validated. No copied 6.6
binary modules are used. The host test exercises the exact ioctl
encoding and DDR record/payload bounds used by the kernel driver.

### SMP2P sleep-state client

The observed `smp2p_sleepstate.ko` is adapted from the pinned Sun
LineageOS source. It uses the native ACK SMEM state API, preserving
the original phandle argument 0, protocol AP-awake bit 12, suspend and
resume notification, both-edge wake IRQ and 200 ms wakeup event.
The adaptation checks the original binding, propagates provider probe
errors, and uses per-instance state and ordered devres cleanup for
PM notifier, IRQ, wakeup source and state reference. No new DT
nodes or ownership changes are introduced. The module is a late
vendor/recovery input; real suspend/resume remains untested.

### IOMMU utility: checked ranges and reserved-region queries

The observed first-stage `qcom_iommu_util.ko` now has a bounded
range/reservation subset adapted from the pinned Lineage source. It
balances DT references, rejects invalid explicit group phandles,
malformed tuples, zero-length/overflowing/overlapping ranges, and
rolls back temporary lists on error. It delegates native reservation
queries to ACK's exported IOMMU API. The geometry helper reads the
explicit DT aperture without expanding it or changing a live domain.

The complement-of-pool helper has a checked return value and is not
wired to the native SMMU reservation callback yet. The original void
callback cannot propagate malformed data or allocation errors. The port
now also provides the group phandle helper, the void reserved-region
callback (backed by the checked path), and the below-4G fastmap IOVA
range query using the original DMA pool, geometry and memory-region
properties. A host test covers the kernel helper's arithmetic and cell
validation. The exact observed module name is used for build/package
accounting; `boot-port-blockers.tsv` records that it is a partial
implementation. No fastmap implementation, page-table changes, SID
switching, secure VMID changes, translation bypass or vendor domain
operations are implemented.

### Native Gunyah identity and provider evidence

The previous successful ACK build already contains built-in Gunyah
hypercall, core, resource manager, vCPU, platform hooks, trusted VM,
IRQFD and IOEVENTFD components. These are not interchangeable with
the legacy downstream GH message queue and resource-manager modules.
Every Image build now emits `gunyah-native-provider.tsv` from its
actual config and Kbuild catalogs. The pristine source inventory also
includes the architecture hypercall implementation and native header.

The observed late `gh_ctrl.ko` has a read-only identity subset using
the native Gunyah guest-detection and identify interface, rather than
the downstream vendor SMC and raw hypercall wrappers. It checks the
original hypervisor binding and a real supported API reply before
registering the original type/version sysfs files. It leaves existing
sysfs owners untouched and unwinds partial registration. Vendor trace
control, UART control and resource management are not implemented by
`gh_ctrl`. Exact ACK compilation and device guest detection remain
unverified.

### Downstream Gunyah RM, doorbell, message queue and QRTR transport

The pinned `gh_dbl.ko`, `gh_msgq.ko`, `gh_rm_drv.ko` and `qrtr-gunyah.ko`
are now built as modules against the native ACK Gunyah provider, without
replacing `gunyah_rsc_mgr` or weakening any security control. The
`gh_rm_drv` composite uses the ACK auxiliary device and gets the RM
pointer from `platform_data`. Its probe reads RM properties from
`/hypervisor`, falls back to the GICv3 node, and assumes VIRQ base 32
when `qcom,free-irq-start` is absent. A primary VM identity node with
VMID 3 was added under `&hypervisor` so the downstream RM client can
mark itself initialised. `dodge-gunyah.patch` adds only the missing
Gunyah bell receive/reset hypercalls with the matching export.

This remains a partial port: the RM RPC exchange, capability delivery
from firmware, doorbell/message queue binding and the master QRTR VM
power-event path depend on the unported gunyah_loader VM lifecycle and
must be verified on hardware. No runtime result is claimed.
