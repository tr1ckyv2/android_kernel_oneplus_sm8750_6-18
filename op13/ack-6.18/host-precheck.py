#!/usr/bin/env python3
"""Read-only host precheck before the OnePlus 13 (dodge) 6.18 device test.

Verifies packages, the local 6.6 ROM ZIP and SHA256 values, at least 16 GiB
of free space for the measured super.img backup (15,354,134,528 bytes), and
adb/fastboot availability. Writes
a complete evidence file. Does not run adb devices or fastboot devices and
never connects to a device.
"""
import argparse
import datetime
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]

ROM_NAME = "lineage-24.0-20261215-nightly-dodge-signed.zip"
ROM_SIZE = 3191272844
ROM_SHA256 = "8125d5094d7ac3aff34b01ac3872660d6031239b9f21ee82d322a19a46e037ad"
SUPER_SIZE = 15354134528  # Stage A measured physical super (0x3932D8000)
MIN_FREE_BYTES = 16 * 1024 * 1024 * 1024  # 16 GiB minimum for super.img backup

TEST_PKG = "OnePlus13-dodge-ACK-6.18-a8624a1e5-test-package"
TEST_IMAGES = {
    "boot.img": (100663296,
                 "7113ac6a3ac18832fa5091a5c5096707fc7287521be62731e982fdef4fd35e26"),
    "vendor_boot.img": (100663296,
                        "bc172716baebc9febc349c263d4c548e8704ab52ef9663e70b5dc2b9e07ee12b"),
    "dtbo.img": (25165824,
                 "cb31b50eb0f1a654f9d131cb70c1f37ff760551e6c95811fedb4b9410935ad00"),
}

DLKM_PKG = "OnePlus13-dodge-ACK-6.18-a8624a1e5-dlkm-package"
DLKM_IMAGES = {
    "system_dlkm.img": (16777216,
                        "6fa456930d67481d7bb12c63105e910aabaecae8b05832d316137ebf1fd2f482"),
    "vendor_dlkm.img": (60719104,
                        "d193754d24a942b5f2efb8a64109448b6ab94fcf833bae5596880dbbc924332c"),
    "vbmeta_system.img": (8192,
                          "a6389169f18f3106c0c9119ead00291c45ed5096d6a3ea81921aac43ef23f0c3"),
    "vbmeta_vendor.img": (4096,
                          "f64bfd13403de60b242b19dcb16d16d06f1b1720641379c83b8888271e0f3c98"),
}

ROLLBACK_PKG = "OnePlus13-dodge-ACK-6.18-a8624a1e5-rollback-package"
ROLLBACK_MANIFEST_SHA256 = (
    "65afeef583c63278db67e8f4ceae8568532a95c8d160473f4d96eb8735a942c4")
ROLLBACK_IMAGES = (
    "boot.img", "vendor_boot.img", "dtbo.img", "recovery.img", "init_boot.img",
    "vbmeta.img", "vbmeta_system.img", "vbmeta_vendor.img", "system_dlkm.img",
    "vendor_dlkm.img",
)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def run_cmd(cmd, timeout=900, cwd=None):
    proc = subprocess.run(
        cmd, cwd=str(cwd or ROOT), capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=timeout)
    return proc.returncode, proc.stdout, proc.stderr


def verify_image_set(pkg_name, images):
    pkg = ROOT / pkg_name
    problems = []
    detail_lines = []
    if not pkg.is_dir():
        return "FAIL", f"paket klasörü yok: {pkg}", ""
    for name in ("manifest.json", "README.txt"):
        if not (pkg / name).is_file():
            problems.append(f"eksik dosya: {name}")
    for filename, (expected_size, expected_sha) in images.items():
        path = pkg / filename
        if not path.is_file():
            problems.append(f"{filename}: dosya yok")
            continue
        actual_size = path.stat().st_size
        print(f"  hash {pkg_name}/{filename} ...", flush=True)
        actual_sha = sha256_file(path)
        if actual_size != expected_size:
            problems.append(
                f"{filename}: boyut {actual_size} != beklenen {expected_size}")
        if actual_sha != expected_sha:
            problems.append(
                f"{filename}: sha256 {actual_sha} != beklenen {expected_sha}")
        detail_lines.append(
            f"{filename}: size={actual_size} sha256={actual_sha} "
            f"expected_size={expected_size} expected_sha256={expected_sha}")
    manifest = pkg / "manifest.json"
    if manifest.is_file():
        detail_lines.append(
            f"manifest.json sha256={sha256_file(manifest)}")
    if problems:
        return "FAIL", "; ".join(problems), "\n".join(detail_lines)
    return "PASS", f"{len(images)} imaj + manifest/README doğrulandı", "\n".join(detail_lines)


def find_tool(name, override=None):
    exe_names = [name, name + ".exe"] if os.name == "nt" else [name]
    which = shutil.which(name) or (os.name == "nt" and shutil.which(name + ".exe"))
    if override:
        path = Path(override).expanduser()
        if not path.is_absolute():
            path = Path.cwd() / path
        return (path, bool(which)) if path.is_file() else (None, False)
    if which:
        return Path(which), True
    candidates = []
    for env_name in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        value = os.environ.get(env_name)
        if value:
            candidates.append(Path(value) / "platform-tools")
    if os.name == "nt":
        local = os.environ.get("LOCALAPPDATA")
        profile = os.environ.get("USERPROFILE")
        drive = os.environ.get("SystemDrive", "C:")
        if local:
            candidates.append(Path(local) / "Android" / "Sdk" / "platform-tools")
        if profile:
            candidates.append(Path(profile) / "adb-fastboot")
            candidates.append(Path(profile) / "platform-tools")
            candidates.append(Path(profile) / "Android" / "Sdk" / "platform-tools")
        candidates.append(Path(drive + "/platform-tools"))
        candidates.append(Path("C:/platform-tools"))
    else:
        candidates.append(Path.home() / "Android" / "Sdk" / "platform-tools")
        candidates.append(Path("/platform-tools"))
    seen = set()
    for directory in candidates:
        key = str(directory).lower()
        if key in seen:
            continue
        seen.add(key)
        for exe in exe_names:
            path = directory / exe
            if path.is_file():
                return path, False
    return None, False


def check_tool(name, override=None):
    path, in_path = find_tool(name, override)
    if path is None:
        return ("FAIL",
                f"{name} bulunamadı; PATH'e veya ortak platform-tools klasörüne ekle",
                "")
    try:
        rc, out, err = run_cmd([str(path), "--version"], timeout=30)
    except Exception as exc:
        return "FAIL", f"{path} çalıştırılamadı: {exc}", ""
    output = f"path={path}\nin_path={in_path}\nrc={rc}\n{out}{err}"
    if rc != 0:
        return "FAIL", f"{path} --version çıkış kodu {rc}", output
    version = (out.strip().splitlines() or ["?"])[:2]
    summary = f"{path} | {' / '.join(version)}"
    if not in_path:
        summary += (" | FAIL: PATH dışında; oturumda dizini PATH'e ekle: "
                    f"{path.parent}")
        return "FAIL", summary, output
    return "PASS", summary, output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence",
                        help="kanıt dosyası yolu (varsayılan: host-precheck-evidence/host-precheck-<UTC>.txt)")
    parser.add_argument("--backup-dir", default=str(ROOT),
                        help="super.img yedeği için boş alan kontrol edilecek klasör/diskin yolu")
    parser.add_argument("--adb", help="adb yolu (PATH dışında ise)")
    parser.add_argument("--fastboot", help="fastboot yolu (PATH dışında ise)")
    args = parser.parse_args()

    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    now = datetime.datetime.now(datetime.timezone.utc)
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    if args.evidence:
        evidence_path = Path(args.evidence).expanduser()
        if not evidence_path.is_absolute():
            evidence_path = Path.cwd() / evidence_path
    else:
        evidence_path = ROOT / "host-precheck-evidence" / f"host-precheck-{stamp}.txt"

    backup_dir = Path(args.backup_dir).expanduser()
    if not backup_dir.is_absolute():
        backup_dir = (Path.cwd() / backup_dir).resolve()
    results = []
    logs = []
    warnings = []

    def add(name, status, detail, output=""):
        results.append((name, status, detail))
        print(f"[{status}] {name}: {detail}", flush=True)
        block = f"[{status}] {name}: {detail}\n"
        if output:
            block += output.rstrip() + "\n"
        logs.append(block)

    def run_verifier(name, script_path, extra_args=()):
        script = Path(script_path)
        if not script.is_absolute():
            script = ROOT / script
        if not script.is_file():
            add(name, "FAIL", f"doğrulayıcı bulunamadı: {script}", "")
            return
        cmd = [sys.executable, "-B", str(script), *extra_args]
        print(f"  çalışıyor: {script.name}", flush=True)
        try:
            rc, out, err = run_cmd(cmd, timeout=900)
        except Exception as exc:
            add(name, "FAIL", f"doğrulayıcı hata verdi: {exc}", "")
            return
        output = f"cmd: {' '.join(cmd)}\nrc={rc}\n--- stdout ---\n{out}--- stderr ---\n{err}"
        if rc != 0:
            add(name, "FAIL", f"{script.name} çıkış kodu {rc}", output)
        else:
            last = [line for line in out.splitlines() if line.strip()]
            summary = last[-1] if last else f"{script.name} rc=0"
            add(name, "PASS", summary, output)

    try:
        # Git provenance (information only; not a gate).
        git_info = ""
        git_dirty = "bilinmiyor"
        try:
            rc, out, err = run_cmd(
                ["git", "-C", str(ROOT / "kernel"), "rev-parse", "--short", "HEAD"],
                timeout=20)
            if rc == 0:
                git_info = out.strip()
            rc, out, err = run_cmd(
                ["git", "-C", str(ROOT / "kernel"), "status", "--porcelain"],
                timeout=20)
            if rc == 0:
                changed = [line for line in out.splitlines() if line.strip()]
                git_dirty = f"evet ({len(changed)} dosya)" if changed else "hayır"
            elif rc != 0:
                git_dirty = f"okunamadı (rc={rc})"
        except Exception:
            pass

        # 1. Test package direct image hashes + external verifier.
        status, detail, output = verify_image_set(TEST_PKG, TEST_IMAGES)
        add("test paketi hash", status, detail, output)
        run_verifier("test paketi doğrulayıcı",
                     ROOT / ".freebuff" / "verify_test_package.py")

        # 2. DLKM package direct image hashes + external verifier.
        status, detail, output = verify_image_set(DLKM_PKG, DLKM_IMAGES)
        add("DLKM paketi hash", status, detail, output)
        run_verifier("DLKM paketi doğrulayıcı",
                     ROOT / ".freebuff" / "verify_dlkm_package.py")

        # 3. Rollback package manifest hash/file set + full verifier with ROM.
        rollback_dir = ROOT / ROLLBACK_PKG
        if not rollback_dir.is_dir():
            add("rollback paketi", "FAIL", f"klasör yok: {rollback_dir}", "")
        else:
            problems = []
            for filename in ("manifest.json", "README.txt", *ROLLBACK_IMAGES):
                if not (rollback_dir / filename).is_file():
                    problems.append(f"eksik: {filename}")
            manifest = rollback_dir / "manifest.json"
            manifest_sha = sha256_file(manifest) if manifest.is_file() else ""
            if manifest_sha != ROLLBACK_MANIFEST_SHA256:
                problems.append(
                    f"manifest.json sha256 {manifest_sha} != beklenen {ROLLBACK_MANIFEST_SHA256}")
            detail = (
                f"manifest.json sha256={manifest_sha}; 10 imaj/README kontrol edildi"
                if not problems else "; ".join(problems))
            add("rollback paketi dosya seti", "FAIL" if problems else "PASS", detail, "")
        run_verifier("rollback paketi + ROM doğrulayıcı",
                     ROOT / "kernel" / "op13" / "ack-6.18" / "verify-rollback-set.py",
                     ["--rom-zip", str(ROOT / ROM_NAME)])

        # 4. Local 6.6 ROM ZIP direct size/SHA256 check.
        rom_path = ROOT / ROM_NAME
        if not rom_path.is_file():
            add("6.6 ROM ZIP", "FAIL", f"dosya yok: {rom_path}", "")
        else:
            rom_size = rom_path.stat().st_size
            print(f"  hash {ROM_NAME} ...", flush=True)
            rom_sha = sha256_file(rom_path)
            problems = []
            if rom_size != ROM_SIZE:
                problems.append(f"boyut {rom_size} != beklenen {ROM_SIZE}")
            if rom_sha != ROM_SHA256:
                problems.append(f"sha256 {rom_sha} != beklenen {ROM_SHA256}")
            output = (f"path={rom_path}\nsize={rom_size} expected_size={ROM_SIZE}\n"
                      f"sha256={rom_sha}\nexpected_sha256={ROM_SHA256}")
            add("6.6 ROM ZIP", "FAIL" if problems else "PASS",
                "; ".join(problems) if problems else
                f"boyut + sha256 doğrulandı ({rom_size} bayt)", output)

        # 5. Free space for super.img backup.
        probe = backup_dir
        while not probe.exists() and probe.parent != probe:
            probe = probe.parent
        if not probe.exists():
            add("boş alan", "FAIL",
                f"yedek yolu/diski bulunamadı: {backup_dir}", "")
        else:
            try:
                usage = shutil.disk_usage(str(probe))
                free = usage.free
                ok = free >= MIN_FREE_BYTES
                detail = (
                    f"yol={backup_dir} (kontrol edilen={probe}); "
                    f"boş={free} bayt ({free / 1024**3:.2f} GiB); "
                    f"gereken={MIN_FREE_BYTES} bayt ({MIN_FREE_BYTES // 1024**3} GiB); "
                    f"super.img={SUPER_SIZE} bayt (Stage A olcumu); "
                    f"kalan~{free - SUPER_SIZE} bayt")
                if backup_dir != probe:
                    detail += "; UYARI: hedef klasör henüz yok, üst dizin kontrol edildi"
                    warnings.append("yedek hedef klasörü henüz oluşturulmamış")
                add("boş alan", "PASS" if ok else "FAIL", detail)
            except Exception as exc:
                add("boş alan", "FAIL", f"disk kullanımı okunamadı: {exc}", "")

        # 6. adb / fastboot tools (version only; no device access).
        for tool_name, override in (("adb", args.adb), ("fastboot", args.fastboot)):
            status, detail, output = check_tool(tool_name, override)
            add(f"{tool_name} aracı", status, detail, output)
            print(f"  {output.splitlines()[0] if output else ''}", flush=True)

    except Exception as exc:
        add("host ön kontrol hatası", "FAIL", f"{type(exc).__name__}: {exc}",
            traceback.format_exc())

    failed = [r for r in results if r[1] == "FAIL"]
    overall = "FAIL" if failed else ("PASS (uyarılı)" if warnings else "PASS")
    exit_code = 1 if failed else 0

    evidence = []
    evidence.append("OnePlus 13 (dodge) 6.18 host ön kontrol kanıtı")
    evidence.append("=" * 52)
    evidence.append(f"UTC: {now.strftime('%Y-%m-%dT%H:%M:%SZ')}")
    evidence.append(f"Yerel saat: {datetime.datetime.now().astimezone().isoformat(timespec='seconds')}")
    evidence.append(f"Platform: {platform.platform()}")
    evidence.append(f"Python: {sys.version.splitlines()[0]}")
    evidence.append(f"Çalışma kökü: {ROOT}")
    evidence.append(f"Komut: {' '.join(sys.argv)}")
    try:
        script_sha = sha256_file(Path(__file__).resolve())
    except Exception:
        script_sha = "hesaplanamadı"
    evidence.append(f"Betik: {Path(__file__).resolve()}")
    evidence.append(f"Betik SHA256: {script_sha}")
    evidence.append(
        f"Yorumlayıcı komutu: {sys.executable} {' '.join([str(Path(__file__).resolve()), *sys.argv[1:]])}")
    evidence.append(f"Çalışma dizini: {Path.cwd()}")
    evidence.append(f"Git HEAD (kernel): {git_info or 'bilinmiyor'}")
    evidence.append(f"Git worktree kirli mi: {git_dirty}")
    evidence.append(f"Yedek alanı hedefi: {backup_dir}")
    evidence.append(f"adet: {len(results)} kontrol; FAIL={len(failed)}; WARN={len(warnings)}")
    evidence.append(f"SONUÇ: {overall}")
    evidence.append("Cihaz erişimi: YOK (adb devices / fastboot devices çalıştırılmadı)")
    if warnings:
        evidence.append("")
        evidence.append("UYARILAR:")
        for warning in warnings:
            evidence.append(f"- {warning}")
    evidence.append("")
    evidence.append("ÖZET:")
    for name, status, detail in results:
        evidence.append(f"[{status}] {name}: {detail}")
    evidence.append("")
    evidence.append("AYRINTILI KANIT:")
    evidence.append("")
    evidence.extend(logs)
    evidence.append("")
    evidence.append("Bu dosya cihaz bağlanmadan üretildi. Cihaz testi ayrı açık onay ister.")

    try:
        evidence_path.parent.mkdir(parents=True, exist_ok=True)
        evidence_path.write_text("\n".join(evidence) + "\n", encoding="utf-8", newline="\n")
    except Exception as exc:
        print(f"KANIT YAZILAMADI: {exc}", file=sys.stderr)
        return 2

    print("")
    print(f"SONUÇ: {overall}")
    for warning in warnings:
        print(f"UYARI: {warning}")
    print(f"Kanıt dosyası: {evidence_path}")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
