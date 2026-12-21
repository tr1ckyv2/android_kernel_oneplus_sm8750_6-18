#!/usr/bin/env python3
"""Independent read-only verification of the 6.18 DLKM/vbmeta package."""
from pathlib import Path
import argparse
import hashlib
import importlib.util
import json
import re
import shutil
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
AVBTOOL = ROOT / ".freebuff" / "tools" / "avbtool.py"
EROFS_LIB = ROOT / ".freebuff" / "erofs_lib.py"
STOCK_DIR = ROOT / ".freebuff" / "ota_stock"
INPUTS_LOCK_LIB = ROOT / ".freebuff" / "inputs_lock.py"
LOCK_FILE = ROOT / ".freebuff" / "dlkm-fec-inputs.lock.json"
OTA_MANIFEST = ROOT / ".freebuff" / "ota_manifest.bin"
AVB_KEY_SHA1 = "2597c218aae470a130f61162feaae70afd97f011"
STOCK_ROLLBACK = 1796083200
AVB_SALT = "a9fdf0576fafdaeff16d234e6d46fe50a6bff29d62a8229495c5f87246c3cd65"
BLOCK = 4096
SUPER_OFFSET = 1024
SHARED_OFFSET = 0x480


def check(cond, msg):
    if not cond:
        raise SystemExit("VERIFY DLKM FAIL: " + msg)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def run_avbtool(args):
    proc = subprocess.run([sys.executable, "-B", str(AVBTOOL), *args],
                          capture_output=True, text=True)
    check(proc.returncode == 0,
          f"avbtool {' '.join(args[:2])} failed: {proc.stdout}{proc.stderr}")
    return proc.stdout


def crc32c_raw(data, crc=0xFFFFFFFF):
    poly = 0x82F63B78
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ poly if crc & 1 else crc >> 1
    return crc & 0xFFFFFFFF


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def verify_rsa(mod, hdr, blob):
    _, alg = mod.lookup_algorithm_by_type(hdr.algorithm_type)
    check(alg.hash_name == "sha256" and alg.signature_num_bytes == 512,
          "vbmeta algorithm not SHA256_RSA4096")
    aux_off = 256 + hdr.authentication_data_block_size
    aux = blob[aux_off:aux_off + hdr.auxiliary_data_block_size]
    digest = hashlib.sha256(blob[:256] + aux).digest()
    check(blob[256:288] == digest, "vbmeta stored digest")
    pub = blob[aux_off + hdr.public_key_offset:
               aux_off + hdr.public_key_offset + hdr.public_key_size]
    sig = blob[256 + hdr.signature_offset:
               256 + hdr.signature_offset + hdr.signature_size]
    check(len(sig) == 512, "vbmeta signature size")
    num_bits = struct.unpack("!I", pub[:4])[0]
    check(num_bits == 4096, "vbmeta pubkey bits")
    modulus = mod.decode_long(pub[8:8 + 512])
    em = pow(mod.decode_long(sig), 65537, modulus).to_bytes(512, "big")
    check(em == alg.padding + digest, "vbmeta RSA signature invalid")
    check(hashlib.sha1(pub).hexdigest() == AVB_KEY_SHA1, "vbmeta key sha1")


def parse_vbmeta(mod, avb, path):
    ih = mod.ImageHandler(str(path), read_only=True)
    footer, hdr, descs, size = avb._parse_image(ih)
    blob_len = 256 + hdr.authentication_data_block_size + hdr.auxiliary_data_block_size
    return footer, hdr, descs, size, path.read_bytes()[:blob_len]


def parse_avb_part(mod, avb, path):
    ih = mod.ImageHandler(str(path), read_only=True)
    footer, hdr, descs, size = avb._parse_image(ih)
    return footer, hdr, descs, size


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--package")
    parser.add_argument("--require-fec-parity", action="store_true",
                        help="fail if libfec 'fec' is unavailable for byte check")
    args = parser.parse_args()
    lock_mod = load_module("inputs_lock_verify_local", INPUTS_LOCK_LIB)
    try:
        lock, lock_sha = lock_mod.load_lock_file(LOCK_FILE)
    except lock_mod.LockError as exc:
        check(False, f"inputs lock: {exc}")
    boot = lock["aosp_boot"]
    pkg = Path(args.package) if args.package else ROOT / lock_mod.package_name(lock)
    if not pkg.is_absolute():
        pkg = ROOT / pkg
    check(pkg.is_dir(), f"package directory missing: {pkg}")
    manifest = json.loads((pkg / "manifest.json").read_text())
    check(manifest["package"] == pkg.name, "package name")
    check(manifest["device_touched"] is False and
          manifest["not_tested_on_device"] is True, "device flags")
    check((pkg / "README.txt").is_file(), "README missing")
    vflags = {k: v for k, v in manifest["verification"].items()
              if k not in ("fec_generated", "fec_note")}
    check(all(v is True for v in vflags.values()), "manifest verification flags")
    check(manifest["verification"]["fec_generated"] is True, "FEC flag")
    check(manifest["verification"]["fec_parity_recomputed"] is True,
          "FEC parity recompute flag")
    check(manifest["verification"].get("inputs_locked") is True,
          "inputs lock flag")

    artifact = ROOT / manifest["source_artifact"]
    check(manifest["source_artifact"] == ".freebuff/" + lock_mod.artifact_dir_name(lock),
          "source artifact")
    check(manifest["ci_run"] == str(boot["run_id"]) and
          manifest["commit"] == boot["run_head_sha"][:9], "ci/commit")
    check(artifact.is_dir(), "artifact missing")
    release = (artifact / "kernel.release").read_text().strip()
    check(manifest["kernel_release"] == release, "kernel release")
    revisions = {}
    for line in (artifact / "revisions.txt").read_text().splitlines():
        parts = line.split()
        if len(parts) == 2:
            revisions[parts[0]] = parts[1]
    check(manifest["revisions"] == revisions and
          revisions.get("lineage") == boot["run_head_sha"], "revisions")

    try:
        lock_mod.verify_artifact_tree(lock, artifact)
        lock_mod.verify_ota_tree(lock, STOCK_DIR, OTA_MANIFEST)
    except lock_mod.LockError as exc:
        check(False, f"inputs lock: {exc}")
    lock_info = manifest.get("inputs_lock", {})
    check(lock_info.get("file") == ".freebuff/dlkm-fec-inputs.lock.json",
          "manifest inputs lock file")
    check(lock_info.get("sha256") == lock_sha, "manifest inputs lock sha")
    check(lock_info.get("aosp_boot_run_id") == lock["aosp_boot"]["run_id"],
          "manifest inputs run id")
    check(lock_info.get("aosp_boot_artifact_name") ==
          lock["aosp_boot"]["artifact_name"], "manifest inputs artifact name")
    check(lock_info.get("aosp_boot_tree_sha256") ==
          lock["aosp_boot"]["tree_sha256"], "manifest inputs tree sha")
    check(lock_info.get("ota_url") == lock["ota"]["url"],
          "manifest inputs OTA url")
    check(lock_info.get("ota_manifest_size") == lock["ota"]["manifest_size"] and
          lock_info.get("ota_manifest_sha256") ==
          lock["ota"]["manifest_sha256"], "manifest inputs OTA manifest")

    images = manifest["images"]
    check(set(images) == {"system_dlkm.img", "vendor_dlkm.img",
                          "vbmeta_system.img", "vbmeta_vendor.img"},
          "image set")
    for name in ("system_dlkm.img", "vendor_dlkm.img",
                 "vbmeta_system.img", "vbmeta_vendor.img"):
        info = images[name]
        data = (pkg / name).read_bytes()
        check(len(data) == info["size"] and sha(data) == info["sha256"],
              f"{name} size/sha")

    for name, info in manifest["stock_reference"]["images"].items():
        data = (STOCK_DIR / name).read_bytes()
        check(len(data) == info["size"] and sha(data) == info["sha256"],
              f"stock reference {name}")

    erofs = load_module("erofs_verify_local", EROFS_LIB)
    avbmod = load_module("avbtool_verify_local", AVBTOOL)
    avb = avbmod.Avb()

    # ---- system_dlkm ----
    sys_info = images["system_dlkm.img"]
    sys_signed = (pkg / "system_dlkm.img").read_bytes()
    check(len(sys_signed) == 16777216, "system_dlkm partition size")
    sys_orig = sys_signed[:sys_info["erofs"]["original_image_size"]]
    check(sha(sys_orig) == sys_info["erofs"]["original_image_sha256"],
          "system_dlkm EROFS sha")
    verify_erofs(erofs, sys_orig, sys_info, "system_dlkm")
    verify_hashtree_avb(avbmod, avb, pkg / "system_dlkm.img", "system_dlkm",
                        sys_info, sys_orig)
    verify_fec_bytes(pkg / "system_dlkm.img", "system_dlkm", sys_info,
                     args.require_fec_parity)

    # ---- vendor_dlkm ----
    ven_info = images["vendor_dlkm.img"]
    ven_signed = (pkg / "vendor_dlkm.img").read_bytes()
    check(len(ven_signed) == 60719104, "vendor_dlkm partition size")
    ven_orig = ven_signed[:ven_info["erofs"]["original_image_size"]]
    check(sha(ven_orig) == ven_info["erofs"]["original_image_sha256"],
          "vendor_dlkm EROFS sha")
    verify_erofs(erofs, ven_orig, ven_info, "vendor_dlkm")
    verify_hashtree_avb(avbmod, avb, pkg / "vendor_dlkm.img", "vendor_dlkm",
                        ven_info, ven_orig)
    verify_fec_bytes(pkg / "vendor_dlkm.img", "vendor_dlkm", ven_info,
                     args.require_fec_parity)

    # ---- module sources and metadata ----
    moddir = artifact / "aosp-kernel" / "lib" / "modules" / release
    required = {
        "system_dlkm": {"6lowpan.ko"},
        "vendor_dlkm": {"msm_sysstats.ko", "qseecom_proxy.ko", "si_core_module.ko",
                        "mem_object.ko", "smcinvoke_dlkm.ko"},
    }
    sizes = set()
    for partition, info in (("system_dlkm", sys_info), ("vendor_dlkm", ven_info)):
        names = {rec["name"] for rec in info["modules"]}
        check(required[partition] <= names, f"{partition}: missing required modules")
        for rec in info["modules"]:
            sizes.add(rec["this_module_size"])
            src = ROOT / rec["source"]
            check(src.resolve().is_relative_to(artifact.resolve()) and
                  src.name == rec["name"], f"{partition}: unexpected module source {src}")
            check(src.is_file(), f"{partition}: source missing {rec['source']}")
            data = src.read_bytes()
            check(len(data) == rec["size"] and sha(data) == rec["sha256"],
                  f"{partition}: module source hash {rec['name']}")
            check(rec["vermagic"].startswith(release + " "),
                  f"{partition}: module vermagic {rec['name']}")
        # Image file bytes match source/module manifest.
        files = erofs_files(erofs, sys_orig if partition == "system_dlkm" else ven_orig)
        expected = {f"lib/modules/{rec['name']}": rec["sha256"] for rec in info["modules"]}
        for name, digest in expected.items():
            check(name in files and sha(files[name]) == digest,
                  f"{partition}: image module mismatch {name}")
        check(sorted(n for n in files if n.startswith("lib/modules/") and
                     n.endswith(".ko")) == sorted(expected),
              f"{partition}: image module set")
        if partition == "system_dlkm":
            check("lib/modules/modules.load" in files and
                  "lib/modules/modules.dep" in files and
                  "lib/modules/modules.alias" in files and
                  "lib/modules/modules.softdep" in files,
                  "system_dlkm metadata files")
        else:
            for meta in ("modules.load", "modules.dep", "modules.alias",
                         "modules.softdep"):
                check(f"lib/modules/{meta}" not in files,
                      f"vendor_dlkm has unexpected {meta}")
        check("etc/build.prop" in files and "etc/fs_config_dirs" in files and
              "etc/fs_config_files" in files, f"{partition}: etc files")

    check(len(sizes) == 1 and min(sizes) > 0, "inconsistent this_module sizes")
    # system_dlkm load order and dependency-safe ordering.
    sys_files = erofs_files(erofs, sys_orig)
    load_names = sys_files["lib/modules/modules.load"].decode().splitlines()
    check(load_names == sys_info["load_order"], "system_dlkm modules.load order")
    check(len(load_names) == sys_info["load_count"] == 79,
          "system_dlkm modules.load count")
    check(all(not n.endswith(".ko") for n in load_names) and
          len(set(load_names)) == len(load_names), "modules.load format")
    ko_names = {n[len("lib/modules/"):-3] for n in sys_files
                if n.startswith("lib/modules/") and n.endswith(".ko")}
    check(set(load_names) <= ko_names, "modules.load name not in image")
    kunit = set(n[:-3] for n in sys_info["kunit_built"])
    check(not (set(load_names) & kunit), "KUnit module in modules.load")
    dep_prefix = "/system_dlkm/lib/modules/"
    deps = {}
    for line in sys_files["lib/modules/modules.dep"].decode().splitlines():
        left, right = line.split(":", 1)
        check(left.startswith(dep_prefix) and left.endswith(".ko") and
              "/" not in left[len(dep_prefix):],
              f"system_dlkm modules.dep left path: {left}")
        left_name = left[len(dep_prefix):]
        check(left_name not in deps, f"duplicate modules.dep entry {left_name}")
        items = []
        for item in right.split():
            check(item.startswith(dep_prefix) and item.endswith(".ko") and
                  "/" not in item[len(dep_prefix):],
                  f"system_dlkm modules.dep dep path: {item}")
            items.append(item[len(dep_prefix):])
        deps[left_name] = items
    check(set(deps) == {n + ".ko" for n in ko_names},
          "system_dlkm modules.dep module coverage")
    loaded = set()
    for name in load_names:
        modname = name + ".ko"
        check(all(d in loaded or d not in set(ko_names) for d in deps.get(modname, [])),
              f"system_dlkm load order dependency {name}")
        loaded.add(modname)
    # Cross-partition vendor dependencies against system image.
    vendeps = images["vendor_dlkm.img"]["cross_partition_system_deps"]
    sys_all = set(ko_names)
    for mod, deps_list in vendeps.items():
        for dep in deps_list:
            check(dep[:-3] in sys_all, f"system_dlkm missing vendor dep {dep}")

    # ---- vbmeta_system / vbmeta_vendor ----
    sys_vb = build_check_vbmeta(avbmod, avb, pkg / "vbmeta_system.img",
                                STOCK_DIR / "vbmeta_system.img",
                                "system_dlkm", images["vbmeta_system.img"],
                                pkg / "system_dlkm.img", 8192)
    ven_vb = build_check_vbmeta(avbmod, avb, pkg / "vbmeta_vendor.img",
                                STOCK_DIR / "vbmeta_vendor.img",
                                "vendor_dlkm", images["vbmeta_vendor.img"],
                                pkg / "vendor_dlkm.img", 4096)
    check(sys_vb["size"] == images["vbmeta_system.img"]["size"] and
          sys_vb["sha256"] == images["vbmeta_system.img"]["sha256"],
          "vbmeta_system manifest")
    check(ven_vb["size"] == images["vbmeta_vendor.img"]["size"] and
          ven_vb["sha256"] == images["vbmeta_vendor.img"]["sha256"],
          "vbmeta_vendor manifest")

    # ---- fastbootd resize requirement ----
    check(sys_info["needs_logical_partition_resize"] is True and
          sys_info["stock_partition_size"] == 7561216 and
          sys_info["partition_size"] == 16777216, "system_dlkm resize metadata")
    check(ven_info["needs_logical_partition_resize"] is False and
          ven_info["partition_size"] == 60719104, "vendor_dlkm size metadata")

    print("VERIFY DLKM OK")
    print("package:", pkg.name)
    for name in ("system_dlkm.img", "vendor_dlkm.img",
                 "vbmeta_system.img", "vbmeta_vendor.img"):
        print(f"{name}: {images[name]['size']} sha256={images[name]['sha256']}")
    print("system_dlkm modules:", len(sys_info["modules"]),
          "load:", len(load_names), "erofs:", len(sys_orig))
    print("vendor_dlkm modules:", len(ven_info["modules"]),
          "erofs:", len(ven_orig))
    print("vbmeta signatures: valid SHA256_RSA4096, key sha1", AVB_KEY_SHA1)
    if shutil.which("fec"):
        print("FEC: present (roots 2); parity bytes verified with", shutil.which("fec"))
    else:
        print("FEC: present (roots 2); descriptor/manifest verified, "
              "parity byte check skipped (no local fec tool)")


def erofs_files(mod, image_bytes):
    img = mod.ErofsImage(image_bytes)
    out = {}

    def walk(nid, path):
        ino = img.inode(nid)
        if ino["mode"] & 0o170000 == 0o040000:
            for name, child, _ in img.readdir(nid):
                if name in (".", ".."):
                    continue
                child_path = path + "/" + name if path else name
                walk(child, child_path)
        else:
            out[path] = img.read_data(nid)

    walk(img.root_nid, "")
    return out


def verify_erofs(mod, image_bytes, info, partition):
    img = mod.ErofsImage(image_bytes)
    meta = info["erofs"]
    check(img.magic == 0xE0F5E1E2, f"{partition}: magic")
    check(img.blkszbits == 12 and img.feature_compat == 7 and
          img.feature_incompat == 1, f"{partition}: superblock features")
    check(img.meta_blkaddr == 0 and img.xattr_blkaddr == 0, f"{partition}: blkaddr")
    check(img.root_nid == meta["root_nid"] and img.inos == meta["inodes"] and
          img.blocks == meta["blocks"], f"{partition}: superblock counts")
    check(img.u1 == 0xFFFF and img.xattr_filter_reserved == 0,
          f"{partition}: superblock compatibility fields")
    check(len(image_bytes) == meta["original_image_size"] ==
          img.blocks * BLOCK, f"{partition}: EROFS size")
    zeroed = bytearray(image_bytes[SUPER_OFFSET:BLOCK])
    zeroed[4:8] = b"\x00" * 4
    stored = struct.unpack_from("<I", image_bytes, SUPER_OFFSET + 4)[0]
    check(crc32c_raw(bytes(zeroed)) == stored, f"{partition}: checksum")
    check(f"{stored:08x}" == meta["superblock_checksum"],
          f"{partition}: checksum manifest")
    check(img.uuid.hex() == meta["uuid"], f"{partition}: uuid")

    if partition == "system_dlkm":
        shared = [b"u:object_r:system_dlkm_file:s0"]
        expected_ids = {"": 288}
    else:
        shared = [b"u:object_r:vendor_configs_file:s0",
                  b"u:object_r:vendor_file:s0"]
        expected_ids = {}
    blob = bytearray()
    for value in shared:
        blob += struct.pack("<BBH", 7, 6, len(value)) + b"selinux" + value
    check(image_bytes[SHARED_OFFSET:SHARED_OFFSET + len(blob)] == bytes(blob),
          f"{partition}: shared xattr blob")
    first_id = SHARED_OFFSET // 4
    third_id = (SHARED_OFFSET + 44) // 4

    def check_inode(nid, path):
        ino = img.inode(nid)
        check(ino["version"] == 0 and ino["xic"] == 2, f"{partition}: inode format {path}")
        off = nid * 32
        xh = image_bytes[off + 32:off + 48]
        check(xh[:4] == struct.pack("<I", 0xFFFFF7FF) and
              xh[4] == 1 and xh[5:12] == b"\x00" * 7,
              f"{partition}: inline xattr header {path}")
        if partition == "system_dlkm":
            expected_id = first_id
        else:
            expected_id = first_id if (path == "etc" or path.startswith("etc/")) else third_id
        check(struct.unpack_from("<I", xh, 12)[0] == expected_id,
              f"{partition}: xattr id {path}")

    def walk(nid, path):
        check_inode(nid, path)
        ino = img.inode(nid)
        if ino["mode"] & 0o170000 == 0o040000:
            entries = img.readdir(nid)
            names = [e[0] for e in entries]
            check(names[:2] == [".", ".."], f"{partition}: dot entries {path}")
            check(names[2:] == sorted(names[2:], key=lambda n: n.encode()),
                  f"{partition}: dir sort {path}")
            for name, child, ftype in entries[2:]:
                walk(child, path + "/" + name if path else name)
        else:
            check(ino["mode"] == 0o100644, f"{partition}: mode {path}")
            if ino["size"]:
                check(ino["layout"] == 0, f"{partition}: layout {path}")
            else:
                check(ino["layout"] == 0 and ino["raw"] == 0,
                      f"{partition}: empty file layout {path}")

    walk(img.root_nid, "")


def verify_hashtree_avb(mod, avb, image_path, partition, info, orig):
    out = run_avbtool(["verify_image", "--image", str(image_path)])
    check("Successfully verified footer and NONE vbmeta struct" in out,
          f"{partition}: footer/vbmeta verify")
    check(f"{partition}: Successfully verified sha256 hashtree" in out,
          f"{partition}: hashtree verify")
    avbinfo = run_avbtool(["info_image", "--image", str(image_path)])
    meta = info["avb"]
    patterns = [
        rf"Partition Name:\s+{partition}\b",
        r"Hash Algorithm:\s+sha256\b",
        rf"Salt:\s+{AVB_SALT}\b",
        rf"Root Digest:\s+{meta['root_digest']}\b",
        rf"Tree Offset:\s+{meta['tree_offset']}\b",
        rf"Tree Size:\s+{meta['tree_size']}\b",
        rf"FEC num roots:\s+{meta['fec_num_roots']}\b",
        rf"FEC offset:\s+{meta['fec_offset']}\b",
        rf"FEC size:\s+{meta['fec_size']} bytes",
        r"Flags:\s+0\b",
        r"Algorithm:\s+NONE\b",
        rf"Original image size:\s+{len(orig)} bytes",
        rf"Image size:\s+{info['partition_size']} bytes",
    ]
    for pattern in patterns:
        check(re.search(pattern, avbinfo), f"{partition}: info missing {pattern}")
    check(meta["tree_offset"] == len(orig), f"{partition}: tree offset")
    footer, hdr, descs, size = parse_avb_part(mod, avb, image_path)
    check(footer is not None and size == info["partition_size"],
          f"{partition}: AVB footer/size")
    check(hdr.algorithm_type == 0 and hdr.flags == 0 and hdr.rollback_index == 0 and
          hdr.rollback_index_location == 0, f"{partition}: AVB header fields")
    ht = [d for d in descs if isinstance(d, mod.AvbHashtreeDescriptor)]
    check(len(ht) == 1 and ht[0].partition_name == partition,
          f"{partition}: hashtree descriptor")
    ht = ht[0]
    check(ht.root_digest.hex() == meta["root_digest"], f"{partition}: root digest")
    check(ht.image_size == len(orig) and ht.salt.hex() == AVB_SALT,
          f"{partition}: descriptor size/salt")
    check(meta["fec_num_roots"] == 2 and meta["fec_offset"] > 0 and
          meta["fec_size"] > 0, f"{partition}: manifest FEC metadata")
    check(meta["fec_offset"] == meta["tree_offset"] + meta["tree_size"],
          f"{partition}: FEC offset not adjacent to hashtree")
    check(ht.fec_num_roots == meta["fec_num_roots"] and
          ht.fec_offset == meta["fec_offset"] and
          ht.fec_size == meta["fec_size"],
          f"{partition}: descriptor FEC")
    check(meta["fec_generated"] is True and meta["fec_parity_recomputed"] is True,
          f"{partition}: FEC flags")
    props = {d.key: d.value for d in descs if isinstance(d, mod.AvbPropertyDescriptor)}
    check(props.get(f"com.android.build.{partition}.os_version") == b"17",
          f"{partition}: os_version prop")
    check(props.get(f"com.android.build.{partition}.fingerprint", b"").decode() ==
          "OnePlus/lineage_dodge/dodge:17/CP2A.260605.016/d9ec6b742c:userdebug/release-keys",
          f"{partition}: fingerprint prop")
    return ht


def verify_fec_bytes(image_path, partition, info, require_parity=False):
    """Recompute FEC parities with libfec fec and compare image bytes."""
    meta = info["avb"]
    signed = image_path.read_bytes()
    fec_offset = meta["fec_offset"]
    fec_size = meta["fec_size"]
    check(fec_offset > 0 and fec_size > 0 and
          fec_offset + fec_size <= len(signed), f"{partition}: FEC bounds")
    fec_tool = shutil.which("fec")
    if not fec_tool:
        check(not require_parity,
              f"{partition}: --require-fec-parity set but fec tool not found")
        print(f"{partition}: FEC parity byte check skipped (fec tool absent)")
        return False
    with tempfile.TemporaryDirectory(prefix="verify-fec-") as td:
        td = Path(td)
        fec_in = td / "in.bin"
        fec_out = td / "out.bin"
        fec_in.write_bytes(signed[:fec_offset])
        proc = subprocess.run(
            [fec_tool, "--encode", "--roots", str(meta["fec_num_roots"]),
             str(fec_in), str(fec_out)], capture_output=True, text=True)
        check(proc.returncode == 0,
              f"{partition}: fec encode failed: {proc.stdout}{proc.stderr}")
        blob = fec_out.read_bytes()
        check(len(blob) >= 60, f"{partition}: fec output too small")
        magic, _, _, roots, out_size, _, _ = struct.unpack(
            "<LLLLLQ32s", blob[-60:])
        check(magic == 0xFECFECFE and roots == meta["fec_num_roots"] and
              out_size == fec_size, f"{partition}: fec footer mismatch")
        check(blob[:fec_size] == signed[fec_offset:fec_offset + fec_size],
              f"{partition}: FEC parity bytes differ from fec output")
    print(f"{partition}: FEC parity bytes verified with {fec_tool}")
    return True


def build_check_vbmeta(mod, avb, path, stock_path, partition, manifest_meta,
                       dlkm_path, expected_size):
    data = path.read_bytes()
    check(len(data) == expected_size, f"{path.name}: size")
    footer, hdr, descs, size, blob = parse_vbmeta(mod, avb, path)
    check(footer is None and size == expected_size, f"{path.name}: raw vbmeta")
    check(hdr.algorithm_type == mod.ALGORITHMS["SHA256_RSA4096"].algorithm_type,
          f"{path.name}: algorithm")
    check(hdr.rollback_index == STOCK_ROLLBACK and
          hdr.rollback_index_location == 0 and hdr.flags == 0,
          f"{path.name}: rollback/location/flags")
    verify_rsa(mod, hdr, blob)
    blob_len = len(blob)
    check(not any(data[blob_len:]), f"{path.name}: non-zero padding")
    check(blob_len <= expected_size, f"{path.name}: blob overflow")

    # New hashtree descriptor must equal the DLKM image footer descriptor.
    _, _, dlkm_descs, _ = parse_avb_part(mod, avb, dlkm_path)
    new_ht = [d for d in dlkm_descs
              if isinstance(d, mod.AvbHashtreeDescriptor) and
              d.partition_name == partition]
    check(len(new_ht) == 1, f"{partition}: dlkm descriptor count")
    new_ht = new_ht[0]

    _, _, stock_descs, _, stock_blob = parse_vbmeta(mod, avb, stock_path)
    # Stock vbmeta_system/vbmeta_vendor signature must also be valid.
    stock_hdr = mod.AvbVBMetaHeader(stock_blob[:256])
    verify_rsa(mod, stock_hdr, stock_blob)

    check(len(descs) == len(stock_descs), f"{path.name}: descriptor count")
    replaced = 0
    for old, new in zip(stock_descs, descs):
        is_target = (isinstance(old, mod.AvbHashtreeDescriptor) and
                     old.partition_name == partition)
        if is_target:
            replaced += 1
            check(isinstance(new, mod.AvbHashtreeDescriptor) and
                  new.partition_name == partition, f"{path.name}: replacement type")
            check(new.encode() == new_ht.encode(),
                  f"{path.name}: descriptor differs from DLKM footer")
        else:
            check(old.encode() == new.encode(),
                  f"{path.name}: non-target descriptor changed")
    check(replaced == 1, f"{path.name}: replaced descriptor count")
    check(manifest_meta["replaced_hashtree_descriptor"] == partition and
          manifest_meta["stock_descriptors_preserved_byte_identical"] is True and
          manifest_meta["signature_verified_with_testkey"] is True and
          manifest_meta["public_key_sha1"] == AVB_KEY_SHA1 and
          manifest_meta["rollback_index"] == STOCK_ROLLBACK and
          manifest_meta["flags"] == 0, f"{path.name}: manifest fields")
    return {"size": len(data), "sha256": sha(data)}


if __name__ == "__main__":
    main()
