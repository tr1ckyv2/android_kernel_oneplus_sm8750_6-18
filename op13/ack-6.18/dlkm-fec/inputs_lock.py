#!/usr/bin/env python3
"""Pin and cache dlkm-fec inputs from inputs.lock.json with SHA256 checks."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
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
    for key in ("run_id", "artifact_name", "artifact_id", "artifact_zip_size",
                "artifact_zip_sha256", "tree_sha256", "files"):
        if key not in boot:
            fail(f"aosp_boot field missing: {key}")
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
    if not cache_dir.is_dir():
        return "cache directory missing"
    try:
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


def fetch_artifact_zip(lock, repo, token, dest):
    boot = lock["aosp_boot"]
    if not token:
        fail("persistent cache is missing and GITHUB_TOKEN is not set")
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
    matches = [a for a in data.get("artifacts", [])
               if a.get("name") == boot["artifact_name"]]
    live = [a for a in matches if not a.get("expired", False)]
    if len(live) != 1:
        expired = [a.get("expired") for a in matches]
        fail(f"pinned aosp-boot artifact {boot['artifact_name']} from run "
             f"{boot['run_id']} is unavailable (expired={expired}) and the "
             f"persistent cache is missing or invalid; cannot rebuild")
    artifact_id = live[0]["id"]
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
        fetch_ota(lock, temp)
        marker = {"schema": SCHEMA, "lock_sha256": lock_sha,
                  "key": lock_sha[:16]}
        (temp / CACHE_MARKER).write_text(json.dumps(marker) + "\n",
                                         encoding="utf-8")
        if cache_dir.exists():
            shutil.rmtree(cache_dir)
        os.replace(str(temp), str(cache_dir))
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
        populate_cache(lock, lock_sha, cache_dir, args.repo,
                       os.environ.get("GITHUB_TOKEN", ""))
        print(f"inputs cache populated: {cache_dir}")
    else:
        print(f"inputs cache hit: {cache_dir}")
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


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    prep = sub.add_parser("prepare")
    prep.add_argument("--lock", required=True)
    prep.add_argument("--cache-root", required=True)
    prep.add_argument("--work-dir", required=True)
    prep.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    prep.set_defaults(func=cmd_prepare)
    ver = sub.add_parser("verify")
    ver.add_argument("--lock", required=True)
    ver.add_argument("--artifact-dir", required=True)
    ver.add_argument("--ota-dir", required=True)
    ver.add_argument("--manifest-file", required=True)
    ver.set_defaults(func=cmd_verify)
    args = parser.parse_args()
    try:
        args.func(args)
    except LockError as exc:
        raise SystemExit("INPUTS LOCK FAIL: " + str(exc))


if __name__ == "__main__":
    main()
