#!/system/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Safe preflight for the compiled OnePlus service modules and msm_drm.ko.
#
# Default mode is read-only: it verifies the device release, file SHA256,
# module vermagic, in-tree prerequisites and planned load order. It does NOT
# load any module. --load is an explicit opt-in that runs insmod in dependency
# order and stops on the first failure.
set -eu

PROC_MODULES=${PROC_MODULES:-/proc/modules}
SYS_MODULE_ROOT=${SYS_MODULE_ROOT:-/sys/module}
TAB=$(printf '\t')

usage() {
    echo "Usage: sh device-module-check.sh [--load] [DIST_ROOT]" >&2
    echo "  Default: check only; nothing is loaded." >&2
    echo "  --load:  load modules in dependency order (requires root)." >&2
    exit 1
}

fail() {
    echo "ERROR: $*" >&2
    exit 1
}

is_loaded() {
    want=$1
    if [ -e "$SYS_MODULE_ROOT/$want" ]; then
        return 0
    fi
    if [ -r "$PROC_MODULES" ]; then
        while read -r name extra; do
            [ -n "$name" ] || continue
            if [ "$name" = "$want" ]; then
                return 0
            fi
        done < "$PROC_MODULES"
    fi
    return 1
}

extract_vermagic() {
    ko=$1
    if command -v modinfo >/dev/null 2>&1; then
        value=$(modinfo -F vermagic "$ko" 2>/dev/null || true)
        if [ -n "$value" ]; then
            printf '%s\n' "$value"
            return 0
        fi
    fi
    if command -v strings >/dev/null 2>&1; then
        value=$(strings "$ko" 2>/dev/null | grep '^vermagic=' | head -n 1 || true)
        if [ -n "$value" ]; then
            printf '%s\n' "${value#vermagic=}"
            return 0
        fi
    fi
    return 1
}

LOAD=0
ROOT=""
for arg in "$@"; do
    case "$arg" in
        --load) LOAD=1 ;;
        -h|--help) usage ;;
        --*) echo "ERROR: unknown option: $arg" >&2; usage ;;
        *)
            [ -z "$ROOT" ] || usage
            ROOT=$arg
            ;;
    esac
done
if [ -z "$ROOT" ]; then
    script_dir=$(cd "$(dirname "$0")" && pwd)
    ROOT=$(dirname "$script_dir")
fi
MANIFEST="$ROOT/vendor-modules/device-manifest.tsv"
[ -f "$MANIFEST" ] || fail "missing manifest: $MANIFEST"
[ -r "$MANIFEST" ] || fail "cannot read manifest: $MANIFEST"

release=""
expected_vermagic=""
module_count=""
prereqs=""
sig_force="0"
unsigned=""
while IFS= read -r line; do
    case "$line" in
        '# release='*) release=${line#"# release="} ;;
        '# vermagic='*) expected_vermagic=${line#"# vermagic="} ;;
        '# module_count='*) module_count=${line#"# module_count="} ;;
        '# prerequisites='*) prereqs=${line#"# prerequisites="} ;;
        '# sig_force='*) sig_force=${line#"# sig_force="} ;;
        '# unsigned='*) unsigned=${line#"# unsigned="} ;;
    esac
done < "$MANIFEST"
[ -n "$release" ] || fail "manifest has no release"
[ -n "$expected_vermagic" ] || fail "manifest has no vermagic"
case "$module_count" in
    ''|*[!0-9]*) fail "manifest has invalid module_count" ;;
esac

device_release=$(uname -r)
if [ "$device_release" != "$release" ]; then
    fail "device release $device_release does not match module release $release"
fi
echo "Device release matches: $device_release"

command -v sha256sum >/dev/null 2>&1 || fail "sha256sum is required for safe verification"
if ! command -v modinfo >/dev/null 2>&1 && ! command -v strings >/dev/null 2>&1; then
    fail "modinfo or strings is required to verify module vermagic"
fi

case "$sig_force" in
    1|Y|y)
        [ -z "$unsigned" ] || fail "CONFIG_MODULE_SIG_FORCE metadata is set but modules are unsigned: $unsigned"
        ;;
esac
if [ -n "$unsigned" ]; then
    echo "Note: manifest lists unsigned modules: $unsigned"
    if [ -r "$SYS_MODULE_ROOT/module/parameters/sig_enforce" ]; then
        sig_enforce=$(cat "$SYS_MODULE_ROOT/module/parameters/sig_enforce" 2>/dev/null || true)
        case "$sig_enforce" in
            1|Y|y) fail "kernel enforces module signatures; unsigned modules cannot be loaded" ;;
        esac
    fi
fi

# Check that the matching first-stage in-tree modules are already loaded or built in.
if [ -n "$prereqs" ]; then
    old_ifs=$IFS
    IFS=','
    for dep in $prereqs; do
        IFS=$old_ifs
        [ -n "$dep" ] || continue
        if ! is_loaded "$dep"; then
            fail "in-tree prerequisite is not loaded: $dep (boot the matching first-stage modules first; do not mix 6.6 modules)"
        fi
        IFS=','
    done
    IFS=$old_ifs
    echo "In-tree prerequisites are loaded: $prereqs"
fi

# Verify every module before loading anything.
checked=0
while IFS="$TAB" read -r order relpath modname sha vermagic signer size; do
    case "$order" in
        ''|'#'*|order) continue ;;
    esac
    case "$relpath" in
        /*|*..*) fail "unsafe module path in manifest: $relpath" ;;
    esac
    file="$ROOT/$relpath"
    [ -f "$file" ] || fail "missing module file: $relpath"
    hash_line=$(sha256sum "$file") || fail "sha256sum failed for $relpath"
    hash=${hash_line%% *}
    if [ "$hash" != "$sha" ]; then
        fail "SHA256 mismatch for $relpath (got $hash, expected $sha)"
    fi
    got=$(extract_vermagic "$file" || true)
    [ -n "$got" ] || fail "cannot read vermagic from $relpath"
    if [ "$got" != "$vermagic" ]; then
        fail "vermagic mismatch for $relpath (got '$got', expected '$vermagic')"
    fi
    if is_loaded "$modname"; then
        fail "module is already loaded: $modname (remove it or reboot before testing)"
    fi
    checked=$((checked + 1))
done < "$MANIFEST"
[ "$checked" -eq "$module_count" ] || fail "manifest module count mismatch: verified $checked, expected $module_count"
[ "$checked" -gt 0 ] || fail "manifest contains no modules"
echo "Verified $checked module files: SHA256, vermagic, and not already loaded"

if [ "$LOAD" -eq 0 ]; then
    echo "All checks passed. No module was loaded."
    echo "Planned load commands (dependency order):"
    while IFS="$TAB" read -r order relpath modname sha vermagic signer size; do
        case "$order" in
            ''|'#'*|order) continue ;;
        esac
        echo "  insmod $ROOT/$relpath"
    done < "$MANIFEST"
    echo "Run as root with --load only after reviewing these checks and dmesg."
    exit 0
fi

[ "$(id -u)" = "0" ] || fail "--load requires root"
command -v insmod >/dev/null 2>&1 || fail "insmod command is missing"
rollback=""
while IFS="$TAB" read -r order relpath modname sha vermagic signer size; do
    case "$order" in
        ''|'#'*|order) continue ;;
    esac
    file="$ROOT/$relpath"
    echo "Loading $relpath"
    if ! insmod "$file"; then
        echo "ERROR: insmod failed for $relpath" >&2
        [ -z "$rollback" ] || echo "Loaded modules can be removed with: $rollback" >&2
        exit 1
    fi
    if ! is_loaded "$modname"; then
        echo "ERROR: module $modname is not visible after insmod" >&2
        [ -z "$rollback" ] || echo "Loaded modules can be removed with: $rollback" >&2
        exit 1
    fi
    rollback="rmmod $modname${rollback:+; $rollback}"
done < "$MANIFEST"
echo "All modules loaded in dependency order."
echo "Inspect dmesg for probe errors. This script does not unload modules."
if [ -n "$rollback" ]; then
    echo "Manual rollback in reverse order (not executed): $rollback"
fi
