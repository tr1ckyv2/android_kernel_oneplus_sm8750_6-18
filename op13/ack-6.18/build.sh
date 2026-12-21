#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Run from a trusted checkout. Nothing here installs or flashes a boot image.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
src="$(cd "$here/../.." && pwd)"
vendor="$(realpath -e "$src/arch/arm64/boot/dts/vendor")"
cache="${OP13_CACHE:-$HOME/.cache/op13-618}"
: "${LLVM_DIR:?Set LLVM_DIR to the Android Clang bin directory}"
: "${DIST_DIR:?Set DIST_DIR to an empty output directory}"
export PATH="$LLVM_DIR:$PATH"
export CCACHE_DIR="${CCACHE_DIR:-$cache/ccache}" CCACHE_COMPILERCHECK=content
export KBUILD_BUILD_USER=op13-ci KBUILD_BUILD_HOST=actions-618
export KBUILD_BUILD_TIMESTAMP="$(git -C "$src" show -s --format=%cD HEAD)"
tag=android17-6.18-2026-12_r1
pin=17b650a4e41bcd55cf8ae2502bf4cb410fd0452c
ack="$cache/sources/$pin"
mkdir -p "$cache"/{sources,out,ccache} "$DIST_DIR"
exec 9>"$cache/ack-6.18.lock"
flock -n 9 || { echo "ACK build already using $cache" >&2; exit 1; }
if [[ ! -d "$ack/.git" ]]; then
    temp="$(mktemp -d "$cache/sources/.download.XXXXXXXX")"
    trap 'rm -rf -- "$temp"' EXIT
    git -C "$temp" init -q
    git -C "$temp" remote add origin https://android.googlesource.com/kernel/common
    git -C "$temp" -c http.version=HTTP/1.1 fetch --depth=1 --no-tags origin "refs/tags/$tag"
    test "$(git -C "$temp" rev-parse 'FETCH_HEAD^{commit}')" = "$pin"
    git -C "$temp" checkout -q --detach "$pin"
    mv -T "$temp" "$ack"
    trap - EXIT
else
    echo "Reusing $tag"
fi
test "$(git -C "$ack" rev-parse HEAD)" = "$pin"
# Optional persistent, pinned OnePlus hardware references. No external
# scripts are executed and the ACK builds below remain fully independent.
cp "$here/reference-sources.json" "$here/lineage-24-dodge.json" "$DIST_DIR/"
if [[ "${CACHE_REFERENCE_SOURCES:-false}" == true ]]; then
    python3 "$here/reference-sources.py" "$cache/reference-sources" "$DIST_DIR/reference-sources.tsv"
fi
grep -qx 'CLANG_VERSION="r596125"' "$ack/bazel/constants.scl"
"$LLVM_DIR/clang" --version
# ACK 6.18 needs a newer BTF encoder than the runner's distro pahole.
# Keep Google's host tool and its runtime separate from the system packages.
pahole_pin=105feceb38e156f3b529322d85217b65437aa480
pahole_root="$cache/toolchains/pahole-$pahole_pin"
mkdir -p "$cache/toolchains"
if [[ ! -d "$pahole_root/.git" ]]; then
    temp="$(mktemp -d "$cache/toolchains/.pahole.XXXXXXXX")"
    trap 'rm -rf -- "$temp"' EXIT
    git -C "$temp" init -q
    git -C "$temp" remote add origin https://android.googlesource.com/kernel/prebuilts/build-tools
    git -C "$temp" config remote.origin.promisor true
    git -C "$temp" config remote.origin.partialclonefilter blob:none
    git -C "$temp" sparse-checkout init --cone
    git -C "$temp" sparse-checkout set linux_musl-x86/bin linux_musl-x86/lib64 sysroots/x86_64-unknown-linux-musl/lib
    git -C "$temp" -c http.version=HTTP/1.1 fetch --depth=1 --filter=blob:none origin "$pahole_pin"
    git -C "$temp" -c http.version=HTTP/1.1 checkout -q --detach FETCH_HEAD
    test "$(git -C "$temp" rev-parse HEAD)" = "$pahole_pin"
    test -x "$temp/linux_musl-x86/bin/pahole"
    mv -T "$temp" "$pahole_root"
    trap - EXIT
else
    echo "Reusing cached Android pahole"
fi
test "$(git -C "$pahole_root" rev-parse HEAD)" = "$pahole_pin"
# Scope the supplied musl loader and libraries to pahole only.
pahole="$pahole_root/pahole-wrapper"
cat > "$pahole.tmp" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
root="$(dirname "$(realpath "$0")")"
bin="$root/linux_musl-x86/bin/pahole"
if [[ -n "$(readelf -l "$bin" | grep 'Requesting program interpreter' || true)" ]]; then
    exec "$root/sysroots/x86_64-unknown-linux-musl/lib/libc_musl.so" \
        --library-path "$root/linux_musl-x86/lib64:$root/sysroots/x86_64-unknown-linux-musl/lib" "$bin" "$@"
fi
exec "$bin" "$@"
EOF
chmod 755 "$pahole.tmp"
if cmp -s "$pahole.tmp" "$pahole"; then rm "$pahole.tmp"; else mv -f "$pahole.tmp" "$pahole"; fi
pahole_version="$("$pahole" --version)"
echo "Android pahole: $pahole_version (host: $(pahole --version 2>/dev/null || echo unavailable))"
[[ "$pahole_version" =~ ^v?([0-9]+)\.([0-9]+) ]] || { echo "Unrecognized pahole version" >&2; exit 1; }
(( BASH_REMATCH[1] > 1 || (BASH_REMATCH[1] == 1 && BASH_REMATCH[2] >= 27) )) || {
    echo "pahole >= 1.27 required for ACK BTF generation" >&2; exit 1;
}
export OP13_CACHE="$cache"
bash "$here/stage.sh" "$ack"
python3 "$here/check-bindings.py" "$ack"
out="$cache/out/ack-$pin-r596125-dodge"
if [[ "${CLEAN_BUILD:-false}" == true ]]; then
    out="$(mktemp -d "$cache/out/ack-clean.XXXXXXXX")"
    trap 'rm -rf -- "$out"' EXIT
fi
mkdir -p "$out"
jobs="$(python3 "$here/parallel.py")"
args=(-C "$ack" "O=$out" ARCH=arm64 LLVM=1 "CC=ccache clang" "PAHOLE=$pahole"
      KCFLAGS=-D__ANDROID_COMMON_KERNEL__ LOCALVERSION=-dodge-dev)
echo "Compiling $tag for dodge with $jobs jobs"
make "${args[@]}" gki_defconfig
(cd "$out" && bash "$ack/scripts/kconfig/merge_config.sh" -m .config "$here/dodge.config")
make "${args[@]}" olddefconfig
grep -qx CONFIG_DEBUG_INFO_BTF=y "$out/.config" || { echo "BTF unexpectedly disabled" >&2; exit 1; }
for setting in PANIC_TIMEOUT=10 PSTORE_DEFAULT_KMSG_BYTES=131072; do
    grep -qx "CONFIG_$setting" "$out/.config" || { echo "Missing CONFIG_$setting" >&2; exit 1; }
done
for key in PSTORE PSTORE_RAM PSTORE_CONSOLE PSTORE_PMSG \
    BLK_DEV_DM DM_VERITY DM_CRYPT DM_DEFAULT_KEY EXT4_FS F2FS_FS EROFS_FS \
    FS_ENCRYPTION FS_ENCRYPTION_INLINE_CRYPT ANDROID_BINDER_IPC ANDROID_BINDERFS; do
    grep -qx "CONFIG_$key=y" "$out/.config" || { echo "Missing built-in CONFIG_$key" >&2; exit 1; }
done
cp "$out/.config" "$DIST_DIR/kernel.config"
printf 'ack %s\nlineage %s\ndevice-tree %s\n' "$pin" "$(git -C "$src" rev-parse HEAD)" \
    "$(git -C "$vendor" rev-parse HEAD)" > "$DIST_DIR/revisions.txt"
for key in ARCH_QCOM PINCTRL_MSM PINCTRL_SUN COMMON_CLK_QCOM SM_TCSRCC_SUN SM_GPUCC_SUN SM_DISPCC_SUN SM_CAMCC_SUN SM_CAMBISTMCLKCC_SUN SM_VIDEOCC_SUN SM_EVACC_SUN QCOM_CLK_DEBUG SM_DEBUGCC_SUN QCOM_CLK_RPMH; do
    grep -Eq "^CONFIG_$key=(y|m)$" "$out/.config" || { echo "Missing CONFIG_$key" >&2; exit 1; }
done
echo "Requested vendor options missing or changed after olddefconfig:"
grep '^CONFIG_' "$here/dodge.config" | grep -Fxv -f "$out/.config" || true
# Validate the actual ported objects before doing a long kernel link.
objects=()
while read -r key obj; do
    grep -Eq "^CONFIG_$key=(y|m)$" "$out/.config" || { echo "Missing CONFIG_$key for $obj" >&2; exit 1; }
    objects+=("$obj")
done < "$here/objects.list"
python3 "$here/parallel.py" Drivers make "${args[@]}" -j"$jobs" "${objects[@]}"
for obj in "${objects[@]}"; do
    test -s "$out/$obj"
    llvm-readelf -h "$out/$obj" | grep 'Machine:.*AArch64'
done
if [[ -n "${GITHUB_STEP_SUMMARY:-}" ]]; then
    echo "Verified ${#objects[@]} AArch64 objects on $tag" >> "$GITHUB_STEP_SUMMARY"
fi
dt=arch/arm64/boot/dts/dodge
# Keep downstream binding IDs confined to the device trees.
python3 "$here/parallel.py" DTBs make "${args[@]}" -j"$jobs" dtbs "dtstree=$dt" DTC_FLAGS=-@ \
    "DTC_INCLUDE=$src/scripts/dtc/include-prefixes"
for file in {sun,sun-v2,sun-tp,sun-tp-v2,sunp,sunp-v2,sunp-tp,sunp-tp-v2}.dtb dodge-{23821,23893}-sun-overlay{,-T0}.dtbo; do
    test -s "$out/$dt/$file"
    cp "$out/$dt/$file" "$DIST_DIR/"
done
python3 "$here/parallel.py" Overlays python3 "$here/check-dt.py" "$DIST_DIR" --jobs "$jobs" --overlay-tool "$out/scripts/dtc/fdtoverlay" | tee "$DIST_DIR/overlay-tests.txt"
cp "$here/objects.list" "$DIST_DIR/"
inventory_args=("$ack" "$DIST_DIR")
if [[ "${CACHE_REFERENCE_SOURCES:-false}" == true ]]; then
    inventory_args+=(--reference-cache "$cache/reference-sources")
fi
python3 "$here/inventory.py" "${inventory_args[@]}" > "$DIST_DIR/driver-sources.tsv"
python3 "$here/port_inputs.py" "$ack" "$DIST_DIR"
for base in "$DIST_DIR"/*.dtb; do
    rpmh="$(fdtget "$base" /__symbols__ rpmhcc)"
    fdtget "$base" "$rpmh" compatible | grep -wF "qcom,sun-rpmh-clk"
    for pair in tlmm:qcom,sun-tlmm tcsrcc:qcom,sun-tcsrcc gpucc:qcom,sun-gpucc \
                gxclkctl:qcom,sun-gx_clkctl dispcc:qcom,sun-dispcc \
                dispcc_mx:qcom,sun-dispcc_mx camcc:qcom,sun-camcc \
                cambistmclkcc:qcom,sun-cambistmclkcc videocc:qcom,sun-videocc \
                evacc:qcom,sun-evacc debugcc:qcom,sun-debugcc; do
        node="${pair%%:*}"
        path="$(fdtget "$base" /__symbols__ "$node")"
        fdtget "$base" "$path" compatible | grep -wF "${pair#*:}"
    done
done
echo "Verified ${#objects[@]} ARM64 objects and all 32 dodge combinations"
if [[ "${BUILD_IMAGE:-false}" == true ]]; then
    if [[ -n "${GITHUB_STEP_SUMMARY:-}" ]]; then
        echo "All 32 DT combinations passed. Building Image and modules." >> "$GITHUB_STEP_SUMMARY"
    fi
    python3 "$here/parallel.py" Kernel make "${args[@]}" -j"$jobs" Image modules
    display_args=()
    for arg in "${args[@]}"; do
        if [[ "$arg" == KCFLAGS=* ]]; then
            display_args+=("KCFLAGS=-Wno-error -D__ANDROID_COMMON_KERNEL__")
        else
            display_args+=("$arg")
        fi
    done

    modules="$ack/vendor/oplus/op13-modules"
    symvers="$modules/op13-vendor.symvers"
    if [[ -d "$modules" ]]; then
        mkdir -p "$DIST_DIR/vendor-modules"
        : > "$symvers"
        modules_verified=()
        for entry in buildvariant:buildvariant cdt_integrity:cdt_integrity \
                     oplusboot:oplusboot oplus_charger_present:oplus_charger_present \
                     oplus_ftm_mode:oplus_ftm_mode boot_mode:boot_mode \
                     projectinfo:oplus_bsp_boot_projectinfo \
                     trackpoint:oplus_trackpoint_report \
                     tp_notify:oplus_bsp_tp_notify \
                     fpga_notify:oplus_bsp_fpga_notify \
                     fpga_monitor:oplus_bsp_fpga_monitor; do
            dir="${entry%%:*}"
            module="${entry#*:}"
            extra=()
            [[ -s "$symvers" ]] && extra=(KBUILD_EXTRA_SYMBOLS="$symvers")
            echo "Building OnePlus service module $module.ko"
            python3 "$here/parallel.py" "Module-$module" make "${display_args[@]}" -j"$jobs" \
                "${extra[@]}" M="$modules/$dir" modules
            ko="$modules/$dir/$module.ko"
            test -s "$ko" || { echo "Missing service module $ko" >&2; exit 1; }
            llvm-readelf -h "$ko" | grep 'Machine:.*AArch64'
            cp "$ko" "$DIST_DIR/vendor-modules/"
            if [[ -f "$modules/$dir/Module.symvers" ]]; then
                cat "$modules/$dir/Module.symvers" >> "$symvers"
            fi
            modules_verified+=("$module.ko")
        done
        echo "Verified OnePlus service modules: ${modules_verified[*]}"
        if [[ -n "${GITHUB_STEP_SUMMARY:-}" ]]; then
            echo "Verified OnePlus service modules: ${modules_verified[*]}" >> "$GITHUB_STEP_SUMMARY"
        fi
    elif [[ "${BUILD_AOSP_BOOT:-false}" == true ]]; then
        echo "OnePlus service module source was not staged; enable reference_sources" >&2
        exit 1
    fi

    display="$ack/vendor/qcom/opensource/display-drivers"
    if [[ -d "$display" ]]; then
        reference="$cache/reference-sources"
        soc_include="$reference/sm8850-soc-fc30e54174d254ff7f33622a9278e4435f6718d2/include"
        vendor_src="$reference/sm8750-vendor-d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource"
        nostdinc="-nostdinc -I$display/display-include -I$soc_include -I$soc_include/uapi"
        for inc in "$vendor_src/mm-drivers/hw_fence/include" \
                   "$vendor_src/mm-drivers/sync_fence/include" \
                   "$vendor_src/synx-kernel/include"; do
            [[ -d "$inc" ]] && nostdinc="$nostdinc -I$inc"
        done
        extra=()
        [[ -s "$symvers" ]] && extra=(KBUILD_EXTRA_SYMBOLS="$symvers")
        echo "Building OnePlus 13 display techpack msm_drm.ko"
        python3 "$here/parallel.py" Display make "${display_args[@]}" -j"$jobs" \
            "${extra[@]}" M="$display" modules KERNEL_SRC="$ack" KERNEL_ROOT="$ack" \
            CONFIG_ARCH_SUN=y DISPLAY_ROOT="$display" CONFIG_DRM_MSM=m \
            NOSTDINC_FLAGS="$nostdinc"
        ko="$display/msm/msm_drm.ko"
        test -s "$ko" || { echo "Missing display module $ko" >&2; exit 1; }
        llvm-readelf -h "$ko" | grep 'Machine:.*AArch64'
        cp "$ko" "$DIST_DIR/msm_drm.ko"
        echo "Verified external display module msm_drm.ko"
        if [[ -n "${GITHUB_STEP_SUMMARY:-}" ]]; then
            echo "Verified external display module msm_drm.ko" >> "$GITHUB_STEP_SUMMARY"
        fi
    elif [[ "${BUILD_AOSP_BOOT:-false}" == true ]]; then
        echo "Display techpack source was not staged; enable reference_sources" >&2
        exit 1
    fi
    if [[ "${BUILD_AOSP_BOOT:-false}" == true ]]; then
        install_root="$DIST_DIR/aosp-kernel"
        mkdir -p "$install_root"
        python3 "$here/parallel.py" ModulesInstall make "${args[@]}" -j"$jobs" \
            modules_install "INSTALL_MOD_PATH=$install_root" INSTALL_MOD_STRIP=1
        release="$(cat "$out/include/config/kernel.release")"
        [[ "$release" =~ ^[A-Za-z0-9._+-]+$ ]] || { echo "Invalid kernel release" >&2; exit 1; }
        python3 "$here/storage-modules.py" "$out" "$DIST_DIR/storage-modules" \
            --installed "$install_root/lib/modules/$release"
        python3 "$here/aosp-boot-bundle.py" "$out" "$DIST_DIR" "$install_root"
        python3 "$here/boot-partition-plan.py" "$out" "$DIST_DIR"
    else
        python3 "$here/storage-modules.py" "$out" "$DIST_DIR/storage-modules"
    fi
    readiness_args=("$out" "$DIST_DIR")
    if [[ -n "${LINEAGE_ACTIVE_MODULES:-}" ]]; then
        readiness_args+=(--active-modules "$LINEAGE_ACTIVE_MODULES")
    fi
    python3 "$here/boot-readiness.py" "${readiness_args[@]}"
    cp "$out/modules.builtin" "$out/modules.builtin.modinfo" "$out/System.map" "$DIST_DIR/"
    cp "$out/include/config/kernel.release" "$DIST_DIR/kernel.release"
    if [[ -n "${GITHUB_STEP_SUMMARY:-}" ]]; then
        cat "$DIST_DIR/first-stage-coverage.txt" >> "$GITHUB_STEP_SUMMARY"
    fi
    cp "$out/arch/arm64/boot/Image" "$out/Module.symvers" "$out/modules.order" "$DIST_DIR/"
    if [[ -d "$DIST_DIR/aosp-first-stage" ]]; then
        python3 "$here/observed-audit.py" "$DIST_DIR" --ack "$ack"
        python3 "$here/boot-chain-audit.py" "$DIST_DIR"
    fi
    if [[ "${BUILD_AOSP_BOOT:-false}" == true && -d "$modules" ]]; then
        test -s "$DIST_DIR/msm_drm.ko" || {
            echo "Missing msm_drm.ko for service module verification" >&2
            exit 1
        }
        cp "$symvers" "$DIST_DIR/vendor-modules/op13-vendor.symvers"
        install -m 755 "$here/device-module-check.sh" \
            "$DIST_DIR/vendor-modules/device-module-check.sh"
        python3 "$here/service-modules.py" "$DIST_DIR"
        echo "Verified OnePlus service module CRCs, vermagic and load order"
        # Run the same staging checks used before repacking. Keep the
        # reports without duplicating the module tree in the CI artifact.
        (
            staging="$(mktemp -d)"
            trap 'rm -rf -- "$staging"' EXIT
            python3 "$here/device-package.py" "$DIST_DIR" --out "$staging/inputs"
            cp "$staging/inputs/packaging-manifest.json" \
               "$staging/inputs/packaging-readiness.tsv" "$DIST_DIR/"
        )
        if [[ -n "${GITHUB_STEP_SUMMARY:-}" ]]; then
            echo "Verified OnePlus service module CRCs, vermagic and load order" \
                >> "$GITHUB_STEP_SUMMARY"
            echo "Device preflight (check only): sh /data/local/tmp/op13-module-test/vendor-modules/device-module-check.sh" \
                >> "$GITHUB_STEP_SUMMARY"
        fi
    fi
fi
ccache -s
