#!/usr/bin/env python3
"""Pin and cache dlkm-fec inputs from inputs.lock.json with SHA256 checks."""
import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

SCHEMA = 1
CACHE_MARKER = ".complete.json"


class LockError(Exception):
    pass


def fail(message):
    raise LockError(message)


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def tree_sha256(files):
    digest = hashlib.sha256()
    for name in sorted(files):
        info = files[name]
        digest.update(f"{name}\0{info['size']}\0{info['sha256']}\n".encode())
    return digest.hexdigest()


def artifact_dir_name(lock):
    return f"aosp-boot-{lock['aosp_boot']['run_id']}"


def package_name(lock):
    commit = lock["aosp_boot"]["run_head_sha"][:9]
    return f"OnePlus13-dodge-ACK-6.18-{commit}-dlkm-package"


def load_lock_file(path):
    path = Path(path)
    if not path.is_file():
        fail(f"lock file missing: {path}")
    raw = path.read_bytes()
    try:
        lock = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        fail(f"lock file is not valid JSON: {exc}")
    if lock.get("schema") != SCHEMA:
        fail(f"unsupported lock schema: {lock.get('schema')}")
    for key in ("aosp_boot", "ota"):
        if not isinstance(lock.get(key), dict):
            fail(f"lock section missing: {key}")
    boot = lock["aosp_boot"]
    for key in ("run_id", "run_head_sha", "artifact_name", "artifact_id", "artifact_zip_size",
                "artifact_zip_sha256", "tree_sha256", "files"):
        if key not in boot:
            fail(f"aosp_boot field missing: {key}")
    if type(boot["run_id"]) is not int or boot["run_id"] <= 0:
        fail("invalid aosp_boot run id")
    if not re.fullmatch(r"[0-9a-f]{40}", str(boot["run_head_sha"])):
        fail("invalid aosp_boot run_head_sha")
    if not re.fullmatch(rf"op13-aosp-boot-{boot['run_id']}-[1-9][0-9]*",
                        str(boot["artifact_name"])):
        fail("artifact name does not match aosp_boot run")
    if not isinstance(boot["files"], dict) or not boot["files"]:
        fail("aosp_boot files must be a non-empty object")
    ota = lock["ota"]
    for key in ("url", "payload_offset", "manifest_size", "manifest_sha256",
                "images"):
        if key not in ota:
            fail(f"ota field missing: {key}")
    if not isinstance(ota["images"], dict) or not ota["images"]:
        fail("ota images must be a non-empty object")
    lock_sha = sha256_bytes(raw)
    if tree_sha256(boot["files"]) != boot["tree_sha256"]:
        fail("lock aosp_boot tree_sha256 does not match file entries")
    return lock, lock_sha


def list_tree(root):
    root = Path(root)
    if not root.is_dir():
        fail(f"input directory missing: {root}")
    files = {}
    for path in root.rglob("*"):
        if path.is_symlink():
            fail(f"symlink not allowed in pinned inputs: {path}")
        if path.is_file():
            rel = path.relative_to(root).as_posix()
            files[rel] = {"size": path.stat().st_size,
                          "sha256": sha256_file(path)}
    return files


def verify_artifact_tree(lock, artifact_dir):
    name = artifact_dir_name(lock)
    root = Path(artifact_dir)
    if root.name != name:
        fail(f"artifact directory name {root.name} != {name}")
    expected = lock["aosp_boot"]["files"]
    actual = list_tree(root)
    if set(actual) != set(expected):
        missing = sorted(set(expected) - set(actual))[:5]
        extra = sorted(set(actual) - set(expected))[:5]
        fail(f"artifact file set mismatch: missing={missing} extra={extra}")
    for rel in sorted(expected):
        if actual[rel] != expected[rel]:
            fail(f"artifact file hash mismatch: {rel} "
                 f"size={actual[rel]['size']} sha256={actual[rel]['sha256']}")
    digest = tree_sha256(actual)
    if digest != lock["aosp_boot"]["tree_sha256"]:
        fail(f"artifact tree digest {digest} != pinned "
             f"{lock['aosp_boot']['tree_sha256']}")
    return digest


def verify_ota_tree(lock, ota_dir, manifest_file):
    expected = lock["ota"]["images"]
    actual = list_tree(ota_dir)
    if set(actual) != set(expected):
        fail(f"OTA image set mismatch: expected={sorted(expected)} "
             f"actual={sorted(actual)}")
    for name in sorted(expected):
        if actual[name] != expected[name]:
            fail(f"OTA image hash mismatch: {name} "
                 f"size={actual[name]['size']} sha256={actual[name]['sha256']}")
    manifest_file = Path(manifest_file)
    if not manifest_file.is_file():
        fail(f"OTA manifest missing: {manifest_file}")
    size = manifest_file.stat().st_size
    digest = sha256_file(manifest_file)
    if size != lock["ota"]["manifest_size"] or \
            digest != lock["ota"]["manifest_sha256"]:
        fail(f"OTA manifest mismatch: size={size} sha256={digest}")


def verify_zip(zip_path, lock):
    boot = lock["aosp_boot"]
    size = Path(zip_path).stat().st_size
    digest = sha256_file(zip_path)
    if size != boot["artifact_zip_size"] or \
            digest != boot["artifact_zip_sha256"]:
        fail(f"artifact zip mismatch: size={size} sha256={digest}")


def extract_zip(zip_path, dest):
    dest = Path(dest)
    with zipfile.ZipFile(zip_path) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            name = info.filename
            if name.startswith("/") or "\\" in name or \
                    ".." in Path(name).parts:
                fail(f"unsafe zip entry: {name}")
            out = dest / name
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(archive.read(info))


def check_cache(cache_dir, lock, lock_sha):
    cache_dir = Path(cache_dir)
    if cache_dir.is_symlink():
        return "cache directory is a symlink"
    if not cache_dir.is_dir():
        return "cache directory missing"
    try:
        for rel in (artifact_dir_name(lock), "ota_stock", "ota_manifest.bin"):
            if (cache_dir / rel).is_symlink():
                return f"cache entry is a symlink: {rel}"
        marker_path = cache_dir / CACHE_MARKER
        if not marker_path.is_file():
            return "cache marker missing"
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
        if marker.get("schema") != SCHEMA or \
                marker.get("lock_sha256") != lock_sha:
            return "cache marker does not match lock"
        verify_artifact_tree(lock, cache_dir / artifact_dir_name(lock))
        verify_ota_tree(lock, cache_dir / "ota_stock",
                        cache_dir / "ota_manifest.bin")
    except (LockError, OSError, ValueError) as exc:
        return str(exc)
    return None


def curl_download(url, dest, token):
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["curl", "-fsSL",
           "-H", f"Authorization: Bearer {token}",
           "-H", "Accept: application/vnd.github+json",
           url, "-o", str(dest)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        fail(f"download failed ({url}): {proc.stderr.strip()}")


def select_artifact_id(data, artifact_name, run_id):
    matches = [a for a in data.get("artifacts", [])
               if a.get("name") == artifact_name]
    live = [a for a in matches if not a.get("expired", False)]
    if len(live) != 1:
        expired = [a.get("expired") for a in matches]
        fail(f"pinned aosp-boot artifact {artifact_name} from run "
             f"{run_id} is unavailable (expired={expired}) and the "
             f"persistent cache and backup are missing or invalid; "
             f"cannot rebuild")
    return live[0]["id"]


def fetch_artifact_zip(lock, repo, token, dest):
    boot = lock["aosp_boot"]
    if not token:
        fail("persistent cache and backup are missing and GITHUB_TOKEN is not set")
    if not repo:
        fail("GITHUB_REPOSITORY is not set")
    api = (f"https://api.github.com/repos/{repo}/actions/runs/"
           f"{boot['run_id']}/artifacts?per_page=100")
    meta_path = Path(dest).parent / "artifacts.json"
    curl_download(api, meta_path, token)
    try:
        data = json.loads(meta_path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        fail(f"bad artifact API response: {exc}")
    artifact_id = select_artifact_id(data, boot["artifact_name"],
                                     boot["run_id"])
    if artifact_id != boot["artifact_id"]:
        fail("artifact id does not match lock")
    print(f"fetching pinned aosp-boot artifact {boot['artifact_name']} "
          f"(id={artifact_id}, run={boot['run_id']})")
    curl_download(f"https://api.github.com/repos/{repo}/actions/artifacts/"
                  f"{artifact_id}/zip", dest, token)
    verify_zip(dest, lock)


def fetch_ota(lock, temp):
    import ota_fetch
    ota = lock["ota"]
    wanted = [name[:-4] if name.endswith(".img") else name
              for name in ota["images"].keys()]
    ota_fetch.fetch_images(
        wanted,
        url=ota["url"],
        payload_offset=ota["payload_offset"],
        manifest_file=Path(temp) / "ota_manifest.bin",
        out_dir=Path(temp) / "ota_stock",
        manifest_size_expected=ota["manifest_size"],
        manifest_sha256=ota["manifest_sha256"],
    )
    verify_ota_tree(lock, Path(temp) / "ota_stock",
                    Path(temp) / "ota_manifest.bin")


def install_cache(temp, cache_dir, lock_sha):
    cache_dir = Path(cache_dir)
    marker = {"schema": SCHEMA, "lock_sha256": lock_sha,
              "key": lock_sha[:16]}
    (Path(temp) / CACHE_MARKER).write_text(json.dumps(marker) + "\n",
                                           encoding="utf-8", newline="\n")
    if cache_dir.exists() or cache_dir.is_symlink():
        if cache_dir.is_dir() and not cache_dir.is_symlink():
            shutil.rmtree(cache_dir)
        else:
            cache_dir.unlink()
    os.replace(str(temp), str(cache_dir))


def reuse_ota(lock, temp):
    """A new kernel pin need not download an unchanged LineageOS OTA again."""
    for entry in sorted(temp.parent.iterdir()):
        if not re.fullmatch("[0-9a-f]{16}", entry.name):
            continue
        images, manifest = entry / "ota_stock", entry / "ota_manifest.bin"
        marker = entry / CACHE_MARKER
        if any(p.is_symlink() for p in (entry, images, manifest, marker)):
            continue
        if not marker.is_file():
            continue
        try:
            verify_ota_tree(lock, images, manifest)
        except (LockError, OSError):
            continue
        dest = temp / "ota_stock"
        dest.mkdir()
        for name in lock["ota"]["images"]:
            shutil.copyfile(images / name, dest / name)
        shutil.copyfile(manifest, temp / "ota_manifest.bin")
        print(f"reused verified OTA from {entry.name}")
        return True
    return False


def populate_cache(lock, lock_sha, cache_dir, repo, token):
    cache_dir = Path(cache_dir)
    cache_base = cache_dir.parent
    temp = Path(tempfile.mkdtemp(prefix=".staging-", dir=str(cache_base)))
    try:
        artifact_dir = temp / artifact_dir_name(lock)
        artifact_dir.mkdir(parents=True)
        zip_path = temp / "aosp-boot-artifact.zip"
        fetch_artifact_zip(lock, repo, token, zip_path)
        extract_zip(zip_path, artifact_dir)
        zip_path.unlink()
        verify_artifact_tree(lock, artifact_dir)
        if not reuse_ota(lock, temp):
            fetch_ota(lock, temp)
        verify_ota_tree(lock, temp / "ota_stock", temp / "ota_manifest.bin")
        install_cache(temp, cache_dir, lock_sha)
        temp = None
    finally:
        if temp is not None and temp.exists():
            shutil.rmtree(temp, ignore_errors=True)


def backup_archive_path(backup_dir, lock_sha):
    return Path(backup_dir) / f"dlkm-fec-inputs-{lock_sha[:16]}.tar.gz"


def backup_members(lock, cache_dir):
    cache_dir = Path(cache_dir)
    name = artifact_dir_name(lock)
    members = [(f"{name}/{rel}", cache_dir / name / rel)
               for rel in sorted(lock["aosp_boot"]["files"])]
    members += [(f"ota_stock/{rel}", cache_dir / "ota_stock" / rel)
                for rel in sorted(lock["ota"]["images"])]
    members.append(("ota_manifest.bin", cache_dir / "ota_manifest.bin"))
    return members


def write_backup_archive(lock, cache_dir, archive_path):
    archive_path = Path(archive_path)
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    temp = archive_path.with_name(archive_path.name + ".tmp")
    try:
        with open(temp, "wb") as raw:
            with gzip.GzipFile(filename="", mode="wb", fileobj=raw,
                               mtime=0, compresslevel=6) as gz:
                with tarfile.open(fileobj=gz, mode="w",
                                  format=tarfile.PAX_FORMAT) as tar:
                    for arcname, path in backup_members(lock, cache_dir):
                        info = tar.gettarinfo(str(path), arcname=arcname)
                        info.uid = info.gid = 0
                        info.uname = info.gname = ""
                        info.mtime = 0
                        info.mode = 0o644
                        with open(path, "rb") as handle:
                            tar.addfile(info, handle)
        os.replace(str(temp), str(archive_path))
    finally:
        if temp.exists():
            temp.unlink()
    digest = sha256_file(archive_path)
    sidecar = archive_path.with_name(archive_path.name + ".sha256")
    sidecar.write_text(f"{digest}  {archive_path.name}\n", encoding="utf-8",
                       newline="\n")
    return digest


def ensure_backup_archive(lock, cache_dir, backup_dir, lock_sha):
    path = backup_archive_path(backup_dir, lock_sha)
    sidecar = path.with_name(path.name + ".sha256")
    if path.is_file() and sidecar.is_file():
        parts = sidecar.read_text(encoding="utf-8").strip().split()
        if parts and parts[0] == sha256_file(path):
            return path, parts[0]
    digest = write_backup_archive(lock, cache_dir, path)
    return path, digest


def seed_cache_from_archive(lock, lock_sha, archive_path, cache_dir):
    archive_path = Path(archive_path)
    if not archive_path.is_file():
        fail(f"backup archive missing: {archive_path}")
    cache_dir = Path(cache_dir)
    cache_dir.parent.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix=".seed-",
                                 dir=str(cache_dir.parent)))
    try:
        names = set()
        with tarfile.open(str(archive_path), mode="r:gz") as tar:
            for member in tar.getmembers():
                name = member.name
                if not member.isfile():
                    fail(f"unsupported backup archive entry: {name}")
                if name.startswith("/") or "\\" in name or \
                        ".." in Path(name).parts:
                    fail(f"unsafe backup archive entry: {name}")
                if name in names:
                    fail(f"duplicate backup archive entry: {name}")
                names.add(name)
                out = temp / name
                out.parent.mkdir(parents=True, exist_ok=True)
                source = tar.extractfile(member)
                if source is None:
                    fail(f"cannot read backup archive entry: {name}")
                with open(out, "wb") as handle:
                    shutil.copyfileobj(source, handle)
        expected_top = {artifact_dir_name(lock), "ota_stock",
                        "ota_manifest.bin"}
        top = {path.name for path in temp.iterdir()}
        if top != expected_top:
            fail(f"backup archive layout mismatch: {sorted(top)}")
        verify_artifact_tree(lock, temp / artifact_dir_name(lock))
        verify_ota_tree(lock, temp / "ota_stock",
                        temp / "ota_manifest.bin")
        install_cache(temp, cache_dir, lock_sha)
        temp = None
    finally:
        if temp is not None and temp.exists():
            shutil.rmtree(temp, ignore_errors=True)


def stage_inputs(lock, cache_dir, work_dir):
    cache_dir = Path(cache_dir)
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    name = artifact_dir_name(lock)
    dest_art = work_dir / name
    if dest_art.exists() or dest_art.is_symlink():
        if dest_art.is_dir() and not dest_art.is_symlink():
            shutil.rmtree(dest_art)
        else:
            dest_art.unlink()
    shutil.copytree(cache_dir / name, dest_art)
    dest_ota = work_dir / "ota_stock"
    if dest_ota.exists() or dest_ota.is_symlink():
        if dest_ota.is_dir() and not dest_ota.is_symlink():
            shutil.rmtree(dest_ota)
        else:
            dest_ota.unlink()
    shutil.copytree(cache_dir / "ota_stock", dest_ota)
    shutil.copy2(cache_dir / "ota_manifest.bin", work_dir / "ota_manifest.bin")


def cmd_prepare(args):
    lock, lock_sha = load_lock_file(args.lock)
    key = lock_sha[:16]
    cache_base = Path(args.cache_root)
    cache_base.mkdir(parents=True, exist_ok=True)
    cache_dir = cache_base / key
    reason = check_cache(cache_dir, lock, lock_sha)
    if reason is not None:
        print(f"inputs cache miss: {cache_dir} ({reason})")
        seeded = False
        if args.backup_dir:
            archive = backup_archive_path(args.backup_dir, lock_sha)
            if archive.is_file():
                try:
                    seed_cache_from_archive(lock, lock_sha, archive, cache_dir)
                    print(f"inputs cache seeded from backup archive: {archive} "
                          f"sha256={sha256_file(archive)}")
                    seeded = True
                except LockError as exc:
                    print(f"backup archive unusable ({archive}): {exc}")
        if not seeded:
            populate_cache(lock, lock_sha, cache_dir, args.repo,
                           os.environ.get("GITHUB_TOKEN", ""))
            print(f"inputs cache populated: {cache_dir}")
    else:
        print(f"inputs cache hit: {cache_dir}")
    if args.backup_dir:
        path, digest = ensure_backup_archive(lock, cache_dir,
                                             args.backup_dir, lock_sha)
        print(f"inputs backup archive ready: {path} sha256={digest}")
    stage_inputs(lock, cache_dir, args.work_dir)
    work = Path(args.work_dir)
    tree = verify_artifact_tree(lock, work / artifact_dir_name(lock))
    verify_ota_tree(lock, work / "ota_stock", work / "ota_manifest.bin")
    print(f"inputs verified: lock_sha256={lock_sha} key={key} "
          f"artifact_tree={tree} ota_manifest={lock['ota']['manifest_sha256']} "
          f"plus {len(lock['ota']['images'])} stock images")


def cmd_verify(args):
    lock, lock_sha = load_lock_file(args.lock)
    tree = verify_artifact_tree(lock, args.artifact_dir)
    verify_ota_tree(lock, args.ota_dir, args.manifest_file)
    print(f"INPUTS VERIFY OK: lock_sha256={lock_sha} artifact_tree={tree} "
          f"ota_manifest={lock['ota']['manifest_sha256']}")


def cmd_export(args):
    lock, lock_sha = load_lock_file(args.lock)
    cache_dir = Path(args.cache_root) / lock_sha[:16]
    reason = check_cache(cache_dir, lock, lock_sha)
    if reason is not None:
        fail(f"cannot export invalid cache {cache_dir}: {reason}")
    digest = write_backup_archive(lock, cache_dir, args.out)
    print(f"INPUTS BACKUP OK: archive={args.out} sha256={digest} "
          f"size={Path(args.out).stat().st_size}")


def cmd_seed(args):
    lock, lock_sha = load_lock_file(args.lock)
    cache_dir = Path(args.cache_root) / lock_sha[:16]
    seed_cache_from_archive(lock, lock_sha, args.archive, cache_dir)
    verify_artifact_tree(lock, cache_dir / artifact_dir_name(lock))
    verify_ota_tree(lock, cache_dir / "ota_stock",
                    cache_dir / "ota_manifest.bin")
    print(f"INPUTS SEED OK: cache={cache_dir} lock_sha256={lock_sha} "
          f"archive_sha256={sha256_file(args.archive)}")


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    prep = sub.add_parser("prepare")
    prep.add_argument("--lock", required=True)
    prep.add_argument("--cache-root", required=True)
    prep.add_argument("--work-dir", required=True)
    prep.add_argument("--backup-dir", default=None)
    prep.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    prep.set_defaults(func=cmd_prepare)
    ver = sub.add_parser("verify")
    ver.add_argument("--lock", required=True)
    ver.add_argument("--artifact-dir", required=True)
    ver.add_argument("--ota-dir", required=True)
    ver.add_argument("--manifest-file", required=True)
    ver.set_defaults(func=cmd_verify)
    exp = sub.add_parser("export")
    exp.add_argument("--lock", required=True)
    exp.add_argument("--cache-root", required=True)
    exp.add_argument("--out", required=True)
    exp.set_defaults(func=cmd_export)
    seed = sub.add_parser("seed")
    seed.add_argument("--lock", required=True)
    seed.add_argument("--archive", required=True)
    seed.add_argument("--cache-root", required=True)
    seed.set_defaults(func=cmd_seed)
    args = parser.parse_args()
    try:
        args.func(args)
    except LockError as exc:
        raise SystemExit("INPUTS LOCK FAIL: " + str(exc))


if __name__ == "__main__":
    main()
