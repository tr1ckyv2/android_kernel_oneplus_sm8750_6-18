#!/usr/bin/env python3
"""Build 6.18 dodge test DLKM images (system_dlkm, vendor_dlkm) and vbmeta chain.

Host-only tool. It never talks to a device. Inputs (pinned and SHA256-verified via .freebuff/dlkm-fec-inputs.lock.json):
  * pinned aosp-boot artifact (default from inputs lock)
  * pinned stock OTA reference images in .freebuff/ota_stock/ and
    .freebuff/ota_manifest.bin
  * avbtool + testkey in .freebuff/tools/

Output is a package directory at the workspace root with:
  system_dlkm.img, vendor_dlkm.img, vbmeta_system.img, vbmeta_vendor.img,
  manifest.json and README.txt.

Notes:
  * EROFS images are uncompressed (flat plain inodes) with stock-compatible
    metadata, SELinux shared xattrs and superblock CRC32C.
  * system_dlkm is larger than the stock logical partition, so the future
    device step must resize it with fastbootd (16 MiB). vendor_dlkm fits in
    the stock 60,719,104 byte partition.
  * Hashtree footers include FEC (2 roots) using the libfec 'fec' tool,
    which is required. AVB/dm-verity hashtree verification is fully enabled.
  * vbmeta_system/vbmeta_vendor are rebuilt from the stock signed images:
    every descriptor except system_dlkm/vendor_dlkm hashtree stays
    byte-identical; only that hashtree descriptor is replaced. They are
    signed with the stock-compatible AOSP testkey and keep the stock
    rollback index/location/flags.
"""
from pathlib import Path
from collections import OrderedDict
import argparse
import hashlib
import heapq
import importlib.util
import inputs_lock
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
STOCK_DIR = ROOT / ".freebuff" / "ota_stock"
AVBTOOL = ROOT / ".freebuff" / "tools" / "avbtool.py"
AVB_KEY = ROOT / ".freebuff" / "tools" / "testkey_rsa4096.pem"
EROFS_LIB = ROOT / ".freebuff" / "erofs_lib.py"
INPUTS_LOCK = ROOT / ".freebuff" / "dlkm-fec-inputs.lock.json"
OTA_MANIFEST = ROOT / ".freebuff" / "ota_manifest.bin"
RELEASE_FILE = "kernel.release"

AVB_FINGERPRINT = "OnePlus/lineage_dodge/dodge:17/CP2A.260605.016/d9ec6b742c:userdebug/release-keys"
AVB_KEY_SHA1 = "2597c218aae470a130f61162feaae70afd97f011"
STOCK_ROLLBACK_INDEX = 1796083200
AVB_SALT = "a9fdf0576fafdaeff16d234e6d46fe50a6bff29d62a8229495c5f87246c3cd65"
FEC_ROOTS = 2

SYSTEM_PARTITION_SIZE = 16 * 1024 * 1024
VENDOR_PARTITION_SIZE = 60719104
SYSTEM_STOCK_PARTITION_SIZE = 7561216
BLOCK_SIZE = 4096
EROFS_MAGIC = 0xE0F5E1E2
EROFS_SUPER_OFFSET = 1024
SHARED_XATTR_OFFSET = 0x480
STATIC_BUILD_TIME = 1796083200

# Planned vendor external modules from the reference list. Their runtime
# dependencies are resolved from the artifact/service payload below.
VENDOR_REF_EXTERNAL = [
    "msm_drm.ko",
    "oplus_trackpoint_report.ko",
    "oplus_bsp_tp_notify.ko",
    "oplus_bsp_fpga_notify.ko",
]


def check(cond, msg):
    if not cond:
        raise SystemExit(f"error: {msg}")


def align(v, a):
    return (v + a - 1) // a * a


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def rel(path):
    try:
        return str(path.relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        return str(path).replace("\\", "/")


def write_atomic(path, data):
    fd, tmp = tempfile.mkstemp(prefix=".dlkm-pkg-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise


# ---------------------------------------------------------------------------
# ELF / module metadata
# ---------------------------------------------------------------------------

def parse_elf_modinfo(path):
    blob = path.read_bytes()
    check(blob[:4] == b"\x7fELF" and blob[4] == 2 and blob[5] == 1,
          f"{path.name}: not ELF64 little endian")
    e_type, e_machine = struct.unpack_from("<HH", blob, 16)
    check(e_type == 1 and e_machine == 183,
          f"{path.name}: not AArch64 relocatable ELF")
    e_shoff = struct.unpack_from("<Q", blob, 40)[0]
    e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHH", blob, 58)
    check(e_shentsize == 64 and e_shnum > 0 and e_shstrndx < e_shnum,
          f"{path.name}: bad section table")
    shstr = struct.unpack_from("<IIQQQQIIQQ", blob, e_shoff + e_shstrndx * e_shentsize)
    strtab = blob[shstr[4]:shstr[4] + shstr[5]]
    modinfo = None
    module_size = None
    for index in range(e_shnum):
        header = struct.unpack_from("<IIQQQQIIQQ", blob, e_shoff + index * e_shentsize)
        name = strtab[header[0]:strtab.find(b"\x00", header[0])].decode("latin1")
        if name == ".gnu.linkonce.this_module":
            check(module_size is None, f"{path.name}: duplicate this_module")
            module_size = header[5]
        if name == ".modinfo":
            modinfo = blob[header[4]:header[4] + header[5]]
    check(module_size, f"{path.name}: missing or empty this_module")
    check(modinfo is not None, f"{path.name}: .modinfo absent")
    parts = {}
    for item in modinfo.split(b"\x00"):
        if b"=" in item:
            key, value = item.split(b"=", 1)
            parts[key.decode("latin1")] = value.decode("latin1")
    check("vermagic" in parts and "name" in parts,
          f"{path.name}: vermagic/name absent")
    depends = []
    for dep in parts.get("depends", "").split(","):
        dep = dep.strip()
        if dep:
            depends.append(dep if dep.endswith(".ko") else dep + ".ko")
    return {
        "path": path,
        "size": len(blob),
        "sha256": sha256(blob),
        "this_module_size": module_size,
        "vermagic": parts["vermagic"],
        "module_name": parts["name"],
        "depends": depends,
    }


def validate_ko(info, release, module_size):
    check(info["this_module_size"] == module_size,
          f"{info['path'].name}: this_module size differs from first-stage reference")
    check(info["vermagic"].startswith(release + " "),
          f"{info['path'].name}: vermagic mismatch: {info['vermagic']}")
    expected_name = info["path"].stem.replace("-", "_")
    check(info["module_name"] == expected_name,
          f"{info['path'].name}: module name {info['module_name']} mismatch")


def modinfo_record(info, kind, source, extra=None):
    record = {
        "name": info["path"].name,
        "kind": kind,
        "source": source,
        "size": info["size"],
        "sha256": info["sha256"],
        "vermagic": info["vermagic"],
        "this_module_size": info["this_module_size"],
    }
    if extra:
        record.update(extra)
    return record


# ---------------------------------------------------------------------------
# EROFS writer (uncompressed, flat plain layout, stock-compatible metadata)
# ---------------------------------------------------------------------------

def crc32c_raw(data, crc=0xFFFFFFFF):
    poly = 0x82F63B78
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ poly if crc & 1 else crc >> 1
    return crc & 0xFFFFFFFF


def build_erofs_image(files, xattr_for_path, shared_values, build_time):
    """Build an uncompressed EROFS image.

    files: OrderedDict path (no leading slash) -> bytes
    xattr_for_path: path string ('' for root, 'etc', 'lib/modules/x.ko') -> shared value bytes
    shared_values: list of shared xattr values (bytes)
    """
    # Shared xattr area layout.
    shared_blob = bytearray()
    shared_ids = {}
    for value in shared_values:
        entry = struct.pack("<BBH", 7, 6, len(value)) + b"selinux" + value
        entry_off = SHARED_XATTR_OFFSET + len(shared_blob)
        check(entry_off % 4 == 0, "shared xattr entry not 4-byte aligned")
        shared_ids[value] = entry_off // 4
        shared_blob += entry
    root_off = align(SHARED_XATTR_OFFSET + len(shared_blob), 32)
    root_nid = root_off // 32
    check(root_nid <= 0xFFFF, "root nid overflow")

    # Build tree.
    root = {"type": "dir", "name": "", "path": "", "children": OrderedDict()}
    for path in sorted(files):
        parts = path.split("/")
        check(all(parts) and "." not in parts and ".." not in parts, f"bad path {path}")
        node = root
        cur = []
        for part in parts[:-1]:
            cur.append(part)
            child = node["children"].get(part)
            if child is None:
                child = {"type": "dir", "name": part, "path": "/".join(cur),
                         "children": OrderedDict()}
                node["children"][part] = child
            check(child["type"] == "dir", f"path conflict at {path}")
            node = child
        check(parts[-1] not in node["children"], f"duplicate path {path}")
        node["children"][parts[-1]] = {"type": "file", "name": parts[-1],
                                       "path": path, "data": files[path]}

    nodes = []

    def assign(node, parent):
        node["index"] = len(nodes)
        nodes.append(node)
        node["parent"] = parent
        node["nid"] = root_nid + 2 * node["index"]
        if node["type"] == "dir":
            for name in sorted(node["children"], key=lambda n: n.encode("utf-8")):
                assign(node["children"][name], node)

    assign(root, root)
    inode_count = len(nodes)

    # Inode slots are 64 bytes: 32-byte compact inode + 16-byte xattr header + 16 pad.
    metadata_end = root_off + 64 * inode_count
    next_block = (metadata_end + BLOCK_SIZE - 1) // BLOCK_SIZE

    # Build directory data.
    for node in nodes:
        if node["type"] != "dir":
            continue
        entries = [(".", node["nid"], 2), ("..", node["parent"]["nid"], 2)]
        for name in sorted(node["children"], key=lambda n: n.encode("utf-8")):
            child = node["children"][name]
            entries.append((name, child["nid"], 2 if child["type"] == "dir" else 1))
        if node["path"] == "":
            entries = [(".", node["nid"], 2), ("..", node["nid"], 2)] + entries[2:]
        nentries = len(entries)
        nameoff = 12 * nentries
        dirents = bytearray()
        names = bytearray()
        for name, nid, ftype in entries:
            check(nameoff < BLOCK_SIZE, f"{node['path']}: directory nameoff overflow")
            dirents += struct.pack("<QHBB", nid, nameoff, ftype, 0)
            raw_name = name.encode("utf-8")
            names += raw_name
            nameoff += len(raw_name)
        data = bytes(dirents + names)
        check(len(data) <= BLOCK_SIZE,
              f"{node['path']}: directory needs multiple blocks ({len(data)} bytes)")
        node["layout"] = 0
        node["size"] = len(data)
        node["raw"] = next_block
        node["payload"] = data
        next_block += 1

    # Build file data.
    for node in nodes:
        if node["type"] != "file":
            continue
        data = node["data"]
        node["size"] = len(data)
        if not data:
            # Stock uses flat plain layout 0 with raw_blkaddr 0 for empty files.
            node["layout"] = 0
            node["raw"] = 0
            node["payload"] = b""
        else:
            node["layout"] = 0
            node["raw"] = next_block
            node["payload"] = data
            next_block += (len(data) + BLOCK_SIZE - 1) // BLOCK_SIZE

    image = bytearray(next_block * BLOCK_SIZE)
    # Shared xattr entries.
    image[SHARED_XATTR_OFFSET:SHARED_XATTR_OFFSET + len(shared_blob)] = shared_blob

    # Directory nlink counts.
    for node in nodes:
        if node["type"] == "dir":
            node["nlink"] = 2 + sum(1 for child in node["children"].values()
                                    if child["type"] == "dir")
        else:
            node["nlink"] = 1

    for node in nodes:
        off = root_off + 64 * node["index"]
        xattr_value = xattr_for_path(node["path"])
        check(xattr_value in shared_ids,
              f"missing shared xattr for {node['path'] or '/'}")
        mode = 0o040755 if node["type"] == "dir" else 0o100644
        fmt = (node["layout"] << 1) | 0  # compact inode, version 0
        inode = struct.pack(
            "<HHHHIIIIHHI", fmt, 2, mode, node["nlink"], node["size"], 0,
            node["raw"], node["index"] + 1, 0, 0, 0)
        check(len(inode) == 32, "inode size")
        image[off:off + 32] = inode
        xattr_header = struct.pack("<IB7xI", 0xFFFFF7FF, 1, shared_ids[xattr_value])
        check(len(xattr_header) == 16, "xattr header size")
        image[off + 32:off + 48] = xattr_header
        if node["payload"]:
            start = node["raw"] * BLOCK_SIZE
            image[start:start + len(node["payload"])] = node["payload"]

    uuid = bytearray(hashlib.sha256(
        b"dodge-6.18-" + shared_values[0] + struct.pack("<Q", build_time)).digest()[:16])
    uuid[6] = (uuid[6] & 0x0F) | 0x40
    uuid[8] = (uuid[8] & 0x3F) | 0x80

    # Superblock (128 bytes at offset 1024).
    sb_fmt = "<3I2BHQQIIII16s16sIHHHBBIQB23x"
    sb = struct.pack(
        sb_fmt, EROFS_MAGIC, 0, 0x7, 12, 0, root_nid, inode_count,
        build_time, 0, next_block, 0, 0, bytes(uuid), b"\x00" * 16,
        0x1, 0xFFFF, 0, 0, 0, 0, 0, 0, 0)
    check(len(sb) == 128, f"superblock size {len(sb)}")
    image[EROFS_SUPER_OFFSET:EROFS_SUPER_OFFSET + 128] = sb
    # CRC32C over the rest of block 0 (bytes 1024..4096) with checksum zeroed.
    image[EROFS_SUPER_OFFSET + 4:EROFS_SUPER_OFFSET + 8] = b"\x00" * 4
    crc = crc32c_raw(bytes(image[EROFS_SUPER_OFFSET:BLOCK_SIZE]))
    struct.pack_into("<I", image, EROFS_SUPER_OFFSET + 4, crc)
    return bytes(image), {
        "root_nid": root_nid, "inodes": inode_count, "blocks": next_block,
        "original_image_size": len(image), "uuid": bytes(uuid).hex(),
        "checksum": f"{crc:08x}",
        "shared_xattr_ids": {v.decode("ascii", "replace"): i for v, i in shared_ids.items()},
    }


def verify_erofs_image(mod, image_bytes, files, xattr_for_path, shared_values,
                       expected_meta, label):
    img = mod.ErofsImage(image_bytes)
    check(img.magic == EROFS_MAGIC, f"{label}: magic")
    check(img.blkszbits == 12, f"{label}: blkszbits")
    check(img.feature_compat == 0x7, f"{label}: compat")
    check(img.feature_incompat == 0x1, f"{label}: incompat")
    check(img.meta_blkaddr == 0 and img.xattr_blkaddr == 0, f"{label}: blkaddr")
    check(img.blkszbits == 12 and img.sb_extslots == 0, f"{label}: sb fields")
    check(img.root_nid == expected_meta["root_nid"], f"{label}: root_nid")
    check(img.inos == expected_meta["inodes"], f"{label}: inos")
    check(img.blocks == expected_meta["blocks"], f"{label}: blocks")
    check(img.u1 == 0xFFFF, f"{label}: lz4 max distance field")
    check(img.xattr_filter_reserved == 0, f"{label}: xattr filter reserved")
    stored_crc = struct.unpack_from("<I", image_bytes, EROFS_SUPER_OFFSET + 4)[0]
    zeroed = bytearray(image_bytes[EROFS_SUPER_OFFSET:BLOCK_SIZE])
    zeroed[4:8] = b"\x00" * 4
    check(crc32c_raw(bytes(zeroed)) == stored_crc, f"{label}: superblock crc32c")
    check(len(image_bytes) == expected_meta["blocks"] * BLOCK_SIZE, f"{label}: size")

    # Shared xattr entries exactly as expected.
    expected_shared = bytearray()
    for value in shared_values:
        expected_shared += struct.pack("<BBH", 7, 6, len(value)) + b"selinux" + value
    check(bytes(image_bytes[SHARED_XATTR_OFFSET:SHARED_XATTR_OFFSET + len(expected_shared)])
          == bytes(expected_shared), f"{label}: shared xattr blob")

    # Walk tree and compare bytes.
    seen = {}

    def walk(nid, path):
        ino = img.inode(nid)
        check(ino["version"] == 0 and ino["xic"] == 2, f"{label}: inode format {path}")
        check(ino["uid"] == 0 and ino["gid"] == 0, f"{label}: uid/gid {path}")
        off = nid * 32
        xh = image_bytes[off + 32:off + 48]
        check(xh[:4] == struct.pack("<I", 0xFFFFF7FF), f"{label}: name filter {path}")
        check(xh[4] == 1 and xh[5:12] == b"\x00" * 7, f"{label}: xattr header {path}")
        value = xattr_for_path(path)
        expected_id = (SHARED_XATTR_OFFSET + sum(
            4 + 7 + len(v) for v in shared_values[:shared_values.index(value)])) // 4
        check(struct.unpack_from("<I", xh, 12)[0] == expected_id,
              f"{label}: shared xattr id {path}")
        if ino["mode"] & 0o170000 == 0o040000:
            if path != "":
                check(ino["mode"] == 0o040755, f"{label}: dir mode {path}")
            entries = img.readdir(nid)
            names = [e[0] for e in entries]
            check(names[:2] == [".", ".."], f"{label}: dot entries {path}")
            prefix = path + "/" if path else ""
            expected_children = set()
            for file_path in files:
                if file_path.startswith(prefix):
                    expected_children.add(file_path[len(prefix):].split("/", 1)[0])
            expected = sorted(expected_children, key=lambda n: n.encode("utf-8"))
            actual = names[2:]
            check(actual == sorted(actual, key=lambda n: n.encode("utf-8")) and
                  actual == expected,
                  f"{label}: dir entries {path}: {actual} != {expected}")
            for name, child_nid, ftype in entries[2:]:
                child_path = (path + "/" if path else "") + name
                child_ino = img.inode(child_nid)
                check(ftype == (2 if child_ino["mode"] & 0o170000 == 0o040000 else 1),
                      f"{label}: ftype {child_path}")
                walk(child_nid, child_path)
        else:
            check(ino["mode"] == 0o100644, f"{label}: file mode {path}")
            if files[path]:
                check(ino["layout"] == 0, f"{label}: file layout {path}")
                check(ino["raw"] != 0xFFFFFFFF, f"{label}: file raw {path}")
            else:
                check(ino["layout"] == 0 and ino["raw"] == 0,
                      f"{label}: empty file layout {path}")
            data = img.read_data(nid)
            check(data == files[path], f"{label}: data mismatch {path}")
            seen[path] = sha256(files[path])

    walk(img.root_nid, "")
    check(set(seen) == set(files), f"{label}: file set mismatch")
    return seen


# ---------------------------------------------------------------------------
# AVB helpers
# ---------------------------------------------------------------------------

def run_avbtool(args, timeout=300):
    proc = subprocess.run([sys.executable, "-B", str(AVBTOOL), *args],
                          capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        raise SystemExit(f"error: avbtool {' '.join(args[:2])} failed:\n"
                         f"{proc.stdout}{proc.stderr}")
    return proc.stdout


def load_avbtool_module():
    spec = importlib.util.spec_from_file_location("avbtool_local", str(AVBTOOL))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_erofs_module():
    spec = importlib.util.spec_from_file_location("erofs_local", str(EROFS_LIB))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def parse_avb_image(mod, avb, path):
    ih = mod.ImageHandler(str(path), read_only=True)
    footer, hdr, descs, image_size = avb._parse_image(ih)
    blob_len = 256 + hdr.authentication_data_block_size + hdr.auxiliary_data_block_size
    blob = path.read_bytes()[:blob_len]
    return footer, hdr, descs, image_size, blob


def verify_rsa_vbmeta(mod, hdr, blob):
    _, alg = mod.lookup_algorithm_by_type(hdr.algorithm_type)
    check(alg.hash_name == "sha256" and alg.signature_num_bytes == 512,
          "unexpected vbmeta algorithm")
    aux_off = 256 + hdr.authentication_data_block_size
    aux = blob[aux_off:aux_off + hdr.auxiliary_data_block_size]
    digest = hashlib.sha256(blob[:256] + aux).digest()
    stored_digest = blob[256:256 + hdr.hash_size]
    check(stored_digest == digest, "vbmeta stored digest mismatch")
    pub = blob[aux_off + hdr.public_key_offset:
               aux_off + hdr.public_key_offset + hdr.public_key_size]
    sig = blob[256 + hdr.signature_offset:256 + hdr.signature_offset + hdr.signature_size]
    num_bits = struct.unpack("!I", pub[:4])[0]
    check(num_bits == 4096, "unexpected public key size")
    modulus = mod.decode_long(pub[8:8 + num_bits // 8])
    em = pow(mod.decode_long(sig), 65537, modulus).to_bytes(hdr.signature_size, "big")
    check(em == alg.padding + digest, "vbmeta RSA signature mismatch")
    pub_sha1 = hashlib.sha1(pub).hexdigest()
    check(pub_sha1 == AVB_KEY_SHA1, f"vbmeta key sha1 {pub_sha1} != stock testkey")
    return pub_sha1


def extract_info_field(info, pattern, label):
    match = re.search(pattern, info)
    check(match is not None, f"avbtool info missing {label}")
    return match.group(1)


# ---------------------------------------------------------------------------
# Selection and dependency closure
# ---------------------------------------------------------------------------

def topo_order(names, dep_map, priority):
    names = set(names)
    indeg = {}
    children = {n: [] for n in names}
    for n in names:
        deps = [d for d in dep_map.get(n, []) if d in names and d != n]
        indeg[n] = len(deps)
        for d in deps:
            children.setdefault(d, []).append(n)
    heap = [(priority.get(n, 10**9), n) for n in names if indeg[n] == 0]
    heapq.heapify(heap)
    out = []
    while heap:
        _, n = heapq.heappop(heap)
        out.append(n)
        for child in children.get(n, []):
            indeg[child] -= 1
            if indeg[child] == 0:
                heapq.heappush(heap, (priority.get(child, 10**9), child))
    check(len(out) == len(names), "dependency cycle in module set")
    return out


def load_coverage(path):
    rows = []
    with open(path, encoding="utf-8", newline="") as handle:
        header = handle.readline().rstrip("\n").split("\t")
        check(header == ["lineage_module", "status", "ack_path_or_candidate"],
              f"unexpected coverage header: {path}")
        for line in handle:
            line = line.rstrip("\n")
            if not line:
                continue
            parts = line.split("\t")
            while len(parts) < 3:
                parts.append("")
            rows.append({"lineage_module": parts[0], "status": parts[1],
                         "ack_path_or_candidate": parts[2]})
    return rows


def module_dep_map_from_artifact(moddir):
    deps = OrderedDict()
    order = OrderedDict()
    for line in (moddir / "modules.dep").read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        left, right = line.split(":", 1)
        name = Path(left).name
        check(name not in deps, f"duplicate modules.dep entry {name}")
        items = [Path(item).name for item in right.split()]
        deps[name] = items
        order[name] = items
    return deps, order


def build_system_selection(ctx):
    rows = load_coverage(ctx["artifact"] / "system-dlkm-coverage.tsv")
    built = [r["lineage_module"] for r in rows if r["status"] == "built"]
    missing_ref = [r["lineage_module"] for r in rows if r["status"] != "built"]
    check(missing_ref == ["diag.ko"], f"unexpected system coverage: {missing_ref}")
    kunit_ref = [line.strip() for line in
                 (ctx["repo"] / "lineage-kunit.list").read_text().splitlines()
                 if line.strip() and not line.startswith("#")]
    kunit_built = [k for k in kunit_ref if k in ctx["allko"]]
    kunit_missing = [k for k in kunit_ref if k not in ctx["allko"]]
    check(kunit_missing == ["lib_test.ko", "clk_test.ko"],
          f"unexpected missing kunit modules: {kunit_missing}")

    selected = OrderedDict()
    for name in built:
        check(name in ctx["allko"], f"system module file missing: {name}")
        selected[name] = {"kind": "system-built", "required_by": []}
    for name in kunit_built:
        check(name not in selected, f"duplicate system module {name}")
        selected[name] = {"kind": "kunit-built", "required_by": []}

    added = []
    changed = True
    while changed:
        changed = False
        for module in list(selected):
            for dep in ctx["deps"].get(module, []):
                if dep in selected:
                    continue
                if dep in ctx["builtin"] or dep in ctx["first_stage"]:
                    continue
                check(dep in ctx["allko"],
                      f"system dependency unavailable: {module} -> {dep}")
                check(dep not in kunit_ref, f"system module needs missing kunit: {dep}")
                selected[dep] = {"kind": "dependency", "required_by": [module]}
                added.append(dep)
                changed = True
    closure_added = sorted(set(added))
    check(closure_added == ["crc-ccitt.ko", "netfs.ko", "pwrseq-core.ko"],
          f"unexpected system dependency additions: {closure_added}")

    # Validate every selected module ELF/modinfo.
    infos = {}
    for name in selected:
        path = ctx["allko"][name]
        info = parse_elf_modinfo(path)
        validate_ko(info, ctx["release"], ctx["module_size"])
        infos[name] = info
        check(info["path"].name == name, f"module path mismatch {name}")

    # Load order: dependency-first, preferring reference order.
    priority = {name: idx for idx, name in enumerate(
        built + kunit_built + closure_added)}
    non_kunit = [n for n in selected if n not in kunit_ref]
    load_order = topo_order(non_kunit, ctx["deps"], priority)
    load_names = [n[:-3] for n in load_order]

    # Stock system_dlkm modules.dep uses full /system_dlkm/lib/modules paths
    # on both the module and dependency sides (libmodprobe format).
    dep_prefix = "/system_dlkm/lib/modules/"
    dep_lines = []
    for name in sorted(selected):
        deps = [d for d in ctx["deps"].get(name, []) if d in selected]
        right = " ".join(dep_prefix + d for d in deps)
        dep_lines.append(f"{dep_prefix}{name}:" + ((" " + right) if right else ""))

    alias_lines = []
    for line in ctx["alias_lines"]:
        if line.startswith("#") or not line.strip():
            alias_lines.append(line)
            continue
        tokens = line.split()
        if len(tokens) >= 3 and tokens[0] == "alias":
            target = tokens[-1]
            target_ko = target if target.endswith(".ko") else Path(target).name + ".ko"
            if target_ko in selected:
                alias_lines.append(line)
    softdep_lines = []
    softdep_kept = 0
    for line in ctx["softdep_lines"]:
        if line.startswith("#") or not line.strip():
            softdep_lines.append(line)
            continue
        tokens = line.split()
        if len(tokens) >= 4 and tokens[0] == "softdep":
            target = tokens[1]
            target_ko = target if target.endswith(".ko") else Path(target).name + ".ko"
            refs = []
            for i in range(2, len(tokens), 2):
                if i + 1 < len(tokens):
                    ref = tokens[i + 1]
                    refs.append(ref if ref.endswith(".ko") else Path(ref).name + ".ko")
            if target_ko in selected and all(r in selected for r in refs):
                softdep_lines.append(line)
                softdep_kept += 1
    if not alias_lines:
        alias_lines = ["# No aliases for selected modules."]
    if not softdep_lines:
        softdep_lines = ["# No soft dependencies for selected modules."]

    files = OrderedDict()
    for name in sorted(selected):
        files[f"lib/modules/{name}"] = ctx["allko"][name].read_bytes()
    files["lib/modules/modules.load"] = ("\n".join(load_names) + "\n").encode()
    files["lib/modules/modules.dep"] = ("\n".join(dep_lines) + "\n").encode()
    files["lib/modules/modules.alias"] = ("\n".join(alias_lines) + "\n").encode()
    files["lib/modules/modules.softdep"] = ("\n".join(softdep_lines) + "\n").encode()
    files["etc/build.prop"] = build_prop_bytes("system_dlkm")
    files["etc/fs_config_dirs"] = b""
    files["etc/fs_config_files"] = b""

    mods_meta = []
    for name in sorted(selected):
        info = infos[name]
        kind = selected[name]["kind"]
        extra = {"required_by": sorted(set(selected[name]["required_by"]))} \
            if selected[name]["required_by"] else None
        mods_meta.append(modinfo_record(info, kind, rel(ctx["allko"][name]), extra))

    return {
        "selected": selected,
        "files": files,
        "modules_meta": mods_meta,
        "load_order": load_names,
        "load_count": len(load_names),
        "kunit_built": sorted(kunit_built),
        "kunit_missing": kunit_missing,
        "missing_ref": missing_ref,
        "closure_added": closure_added,
        "meta_files": {
            "modules.load": {"size": len(files["lib/modules/modules.load"]),
                             "sha256": sha256(files["lib/modules/modules.load"])},
            "modules.dep": {"size": len(files["lib/modules/modules.dep"]),
                            "sha256": sha256(files["lib/modules/modules.dep"])},
            "modules.alias": {"size": len(files["lib/modules/modules.alias"]),
                              "sha256": sha256(files["lib/modules/modules.alias"])},
            "modules.softdep": {"size": len(files["lib/modules/modules.softdep"]),
                                "sha256": sha256(files["lib/modules/modules.softdep"])},
        },
        "softdep_count": softdep_kept,
        "alias_lines": len(alias_lines),
    }


def build_vendor_selection(ctx):
    rows = load_coverage(ctx["artifact"] / "vendor-dlkm-coverage.tsv")
    built = [r["lineage_module"] for r in rows if r["status"] == "built"]
    check(len(built) == len(set(built)) == 73,
          f"expected 73 distinct built vendor modules, got {len(built)}")
    required = {"qseecom_proxy.ko", "si_core_module.ko", "mem_object.ko",
                "smcinvoke_dlkm.ko", "msm_sysstats.ko"}
    check(required <= set(built), f"missing vendor modules: {sorted(required - set(built))}")
    cand_rows = [r for r in rows if r["status"] == "candidate-built"]
    builtin_rows = [r for r in rows if r["status"] == "built-in"]
    check({r["lineage_module"] for r in cand_rows} ==
          {"qcom_stats.ko", "rproc_qcom_common.ko"}, "unexpected candidate rows")
    check({r["lineage_module"] for r in builtin_rows} == {"hwmon.ko"},
          "unexpected built-in rows")

    selected = OrderedDict()
    for name in built:
        check(name in ctx["allko"], f"vendor module file missing: {name}")
        selected[name] = {"kind": "vendor-built", "path": ctx["allko"][name],
                          "required_by": []}
    for row in cand_rows:
        actual = Path(row["ack_path_or_candidate"]).name
        check(actual in ctx["allko"],
              f"candidate module missing: {row['lineage_module']} -> {actual}")
        check(actual not in selected, f"duplicate candidate module {actual}")
        selected[actual] = {"kind": "candidate-built",
                            "lineage_name": row["lineage_module"],
                            "path": ctx["allko"][actual], "required_by": []}
    for name in ("crm-v2.ko",):
        check(name in ctx["allko"], f"extra module missing: {name}")
        check(name not in selected, f"duplicate extra module: {name}")
        selected[name] = {"kind": "extra-not-in-reference",
                          "path": ctx["allko"][name], "required_by": []}
    for name in VENDOR_REF_EXTERNAL:
        check(name in ctx["external_info"], f"external module missing: {name}")
        check(name not in selected, f"duplicate external module {name}")
        selected[name] = {"kind": "reference-external",
                          "path": ctx["external_info"][name]["path"],
                          "required_by": []}

    # Dependency lookup: artifact depmod for in-tree modules; .modinfo for
    # external/service modules.
    external_info = ctx["external_info"]
    service_info = ctx["service_info"]

    def deps_of(name):
        if name in external_info:
            return external_info[name]["depends"]
        if name in service_info:
            return service_info[name]["depends"]
        return ctx["deps"].get(name, [])

    added_service = []
    added_built = []
    changed = True
    while changed:
        changed = False
        for module in list(selected):
            for dep in deps_of(module):
                if dep in selected:
                    continue
                if dep in ctx["builtin"] or dep in ctx["first_stage"]:
                    continue
                if dep in ctx["system_selected"]:
                    continue
                if dep in service_info:
                    selected[dep] = {
                        "kind": "service-dependency",
                        "path": service_info[dep]["path"],
                        "required_by": [module],
                    }
                    added_service.append(dep)
                    changed = True
                    continue
                if dep in ctx["allko"]:
                    selected[dep] = {
                        "kind": "dependency",
                        "path": ctx["allko"][dep],
                        "required_by": [module],
                    }
                    added_built.append(dep)
                    changed = True
                    continue
                raise SystemExit(
                    f"error: vendor dependency unavailable: {module} -> {dep}")
    check(sorted(set(added_built)) == ["clk-debug.ko"],
          f"unexpected vendor built dependency additions: {sorted(set(added_built))}")
    expected_service_closure = sorted([
        "boot_mode.ko", "buildvariant.ko", "oplusboot.ko",
        "oplus_bsp_boot_projectinfo.ko", "oplus_bsp_fpga_monitor.ko",
        "oplus_charger_present.ko", "oplus_ftm_mode.ko",
    ])
    check(sorted(set(added_service)) == expected_service_closure,
          f"unexpected vendor service closure: {sorted(set(added_service))}")

    # Validate modules, collect cross-partition and first-stage deps.
    cross_system = {}
    cross_first = {}
    cross_builtin = {}
    files = OrderedDict()
    mods_meta = []
    for name in sorted(selected):
        path = selected[name]["path"]
        if name in external_info:
            info = external_info[name]
        elif name in service_info:
            info = service_info[name]
        else:
            info = parse_elf_modinfo(path)
        validate_ko(info, ctx["release"], ctx["module_size"])
        check(info["path"].name == name, f"vendor module path mismatch {name}")
        files[f"lib/modules/{name}"] = path.read_bytes()
        deps = deps_of(name)
        sys_deps = sorted(d for d in deps if d in ctx["system_selected"])
        first_deps = sorted(d for d in deps
                            if d in ctx["first_stage"] and d not in selected)
        builtin_deps = sorted(d for d in deps if d in ctx["builtin"])
        if sys_deps:
            cross_system[name] = sys_deps
        if first_deps:
            cross_first[name] = first_deps
        if builtin_deps:
            cross_builtin[name] = builtin_deps
        extra = {"required_by": sorted(set(selected[name]["required_by"]))} \
            if selected[name]["required_by"] else None
        if selected[name].get("lineage_name"):
            extra = dict(extra or {})
            extra["lineage_name"] = selected[name]["lineage_name"]
        mods_meta.append(modinfo_record(info, selected[name]["kind"],
                                        rel(selected[name]["path"]), extra))
        check(name.endswith(".ko"), f"vendor module name {name}")

    files["etc/build.prop"] = build_prop_bytes("vendor_dlkm")
    files["etc/fs_config_dirs"] = b""
    files["etc/fs_config_files"] = b""

    return {
        "selected": selected,
        "files": files,
        "modules_meta": mods_meta,
        "cross_system": cross_system,
        "cross_first": cross_first,
        "cross_builtin": cross_builtin,
        "closure_added_built": sorted(set(added_built)),
        "closure_added_service": sorted(set(added_service)),
    }


def build_prop_bytes(partition):
    brand, product, device, release, build_id, incremental, build_type, tags = \
        "OnePlus", "lineage_dodge", "dodge", "17", "CP2A.260605.016", \
        "d9ec6b742c", "userdebug", "release-keys"
    check(AVB_FINGERPRINT ==
          f"{brand}/{product}/{device}:{release}/{build_id}/{incremental}:{build_type}/{tags}",
          "fingerprint constant mismatch")
    lines = [
        "# Generated for OnePlus 13 (dodge) ACK 6.18 host test image.",
        f"ro.product.{partition}.brand={brand}",
        f"ro.product.{partition}.device={device}",
        f"ro.product.{partition}.manufacturer=OnePlus",
        f"ro.product.{partition}.name={product}",
        f"ro.{partition}.build.fingerprint={AVB_FINGERPRINT}",
        f"ro.{partition}.build.id={build_id}",
        f"ro.{partition}.build.version.incremental={incremental}",
        f"ro.{partition}.build.version.release={release}",
        f"ro.{partition}.build.version.sdk=37",
        f"ro.{partition}.build.type={build_type}",
        f"ro.{partition}.build.tags={tags}",
    ]
    return ("\n".join(lines) + "\n").encode()


# ---------------------------------------------------------------------------
# Vbmeta rebuild
# ---------------------------------------------------------------------------

def build_vbmeta(ctx, avbmod, avb, partition, stock_vbmeta, new_dlkm_img,
                 new_dlkm_desc, out_path, expected_size, release_minor):
    footer, hdr, stock_descs, size, blob = parse_avb_image(avbmod, avb, stock_vbmeta)
    check(size == expected_size, f"{stock_vbmeta.name}: size {size} != {expected_size}")
    check(hdr.algorithm_type == avbmod.ALGORITHMS["SHA256_RSA4096"].algorithm_type,
          f"{stock_vbmeta.name}: not SHA256_RSA4096")
    check(hdr.rollback_index == STOCK_ROLLBACK_INDEX,
          f"{stock_vbmeta.name}: rollback index {hdr.rollback_index}")
    check(hdr.flags == 0 and hdr.rollback_index_location == 0,
          f"{stock_vbmeta.name}: flags/location not stock")
    check(hdr.required_libavb_version_major == 1, "libavb major")
    check(release_minor == 0, f"unexpected required libavb minor {release_minor}")

    # Confirm the stock vbmeta signature and key before modifying anything.
    verify_rsa_vbmeta(avbmod, hdr, blob)

    # New hashtree descriptor/property descriptors from the new DLKM image.
    _, new_hdr, new_descs, _, new_blob = parse_avb_image(avbmod, avb, new_dlkm_img)
    new_ht = [d for d in new_descs
              if isinstance(d, avbmod.AvbHashtreeDescriptor)
              and d.partition_name == partition]
    check(len(new_ht) == 1, f"{new_dlkm_img.name}: hashtree descriptor count")
    new_ht = new_ht[0]
    new_props = [d for d in new_descs if isinstance(d, avbmod.AvbPropertyDescriptor)]
    check(len(new_props) == 2, f"{new_dlkm_img.name}: prop count {len(new_props)}")

    # Stock property descriptors for this partition must match our new props.
    stock_props = {}
    for desc in stock_descs:
        if isinstance(desc, avbmod.AvbPropertyDescriptor):
            stock_props[desc.key] = desc
    expected_keys = [f"com.android.build.{partition}.os_version",
                     f"com.android.build.{partition}.fingerprint"]
    for prop in new_props:
        if prop.key not in expected_keys:
            raise SystemExit(f"error: unexpected new prop {prop.key}")
        check(prop.key in stock_props and
              stock_props[prop.key].value == prop.value,
              f"{partition}: prop {prop.key} differs from stock")

    # Replace only the target hashtree descriptor in place.
    replaced = 0
    out_descs = []
    replaced_index = None
    for idx, desc in enumerate(stock_descs):
        if isinstance(desc, avbmod.AvbHashtreeDescriptor) and \
                desc.partition_name == partition:
            replaced += 1
            replaced_index = idx
            out_descs.append(new_ht)
        else:
            out_descs.append(desc)
    check(replaced == 1, f"{stock_vbmeta.name}: {partition} descriptor count {replaced}")
    check(len(out_descs) == len(stock_descs), "descriptor count changed")

    blob_out = avb._generate_vbmeta_blob(
        "SHA256_RSA4096", str(AVB_KEY), None, out_descs,
        None, None, STOCK_ROLLBACK_INDEX, 0, 0,
        None, None, None, None, None, None, None, None, None, None,
        release_minor)
    check(len(blob_out) <= expected_size,
          f"{stock_vbmeta.name}: vbmeta blob {len(blob_out)} > {expected_size}")
    padded = blob_out + b"\x00" * (expected_size - len(blob_out))
    out_path.write_bytes(padded)
    check(out_path.stat().st_size == expected_size,
          f"{out_path.name}: padded size mismatch")

    # Parse back and independently verify all invariants.
    footer2, hdr2, descs2, size2, blob2 = parse_avb_image(avbmod, avb, out_path)
    check(footer2 is None and size2 == expected_size, f"{out_path.name}: not raw vbmeta")
    pub_sha1 = verify_rsa_vbmeta(avbmod, hdr2, blob2)
    check(hdr2.rollback_index == STOCK_ROLLBACK_INDEX, "new rollback index")
    check(hdr2.rollback_index_location == 0 and hdr2.flags == 0,
          "new flags/location")
    check(hdr2.algorithm_type == hdr.algorithm_type, "algorithm changed")
    check(len(descs2) == len(stock_descs), "new descriptor count mismatch")
    for idx, (old, new) in enumerate(zip(stock_descs, descs2)):
        if idx == replaced_index:
            check(isinstance(new, avbmod.AvbHashtreeDescriptor) and
                  new.partition_name == partition, "replacement not hashtree")
            check(new.encode() == new_ht.encode(),
                  f"{partition}: descriptor not equal to new image descriptor")
        else:
            check(old.encode() == new.encode(),
                  f"{out_path.name}: descriptor {idx} changed unexpectedly")
    check(blob2[:len(blob_out)] == blob_out, "written vbmeta blob mismatch")
    check(not any(padded[len(blob_out):]), "vbmeta padding non-zero")

    # Descriptor summary for manifest.
    desc_summary = []
    for desc in descs2:
        entry = {"type": type(desc).__name__}
        if hasattr(desc, "partition_name"):
            entry["partition_name"] = desc.partition_name
            if isinstance(desc, avbmod.AvbHashtreeDescriptor):
                entry.update({
                    "image_size": desc.image_size,
                    "tree_offset": desc.tree_offset,
                    "tree_size": desc.tree_size,
                    "fec_num_roots": desc.fec_num_roots,
                    "root_digest": desc.root_digest.hex(),
                    "salt": desc.salt.hex(),
                    "flags": desc.flags,
                })
            elif isinstance(desc, avbmod.AvbHashDescriptor):
                entry.update({"image_size": desc.image_size,
                              "digest": desc.digest.hex()})
        elif isinstance(desc, avbmod.AvbPropertyDescriptor):
            entry.update({"key": desc.key, "value": desc.value.decode()})
        desc_summary.append(entry)

    return {
        "file": out_path.name,
        "size": len(padded),
        "sha256": sha256(padded),
        "algorithm": "SHA256_RSA4096",
        "public_key_sha1": pub_sha1,
        "key": rel(AVB_KEY),
        "rollback_index": hdr2.rollback_index,
        "rollback_index_location": hdr2.rollback_index_location,
        "flags": hdr2.flags,
        "signature_verified_with_testkey": True,
        "replaced_hashtree_descriptor": partition,
        "stock_descriptors_preserved_byte_identical": True,
        "descriptors": desc_summary,
    }


# ---------------------------------------------------------------------------
# Main build
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact",
                        help="aosp-boot artifact directory")
    parser.add_argument("--out", default=None,
                        help="output package directory (default derived from commit)")
    parser.add_argument("--inputs-lock", default=str(INPUTS_LOCK),
                        help="pinned inputs lock JSON")
    parser.add_argument("--keep-temp", action="store_true")
    args = parser.parse_args()

    fec_tool = shutil.which("fec")
    check(fec_tool is not None,
          "libfec 'fec' tool not found in PATH; run on a runner with fec")
    probe = subprocess.run(
        [fec_tool, "--print-fec-size", str(SYSTEM_PARTITION_SIZE),
         "--roots", str(FEC_ROOTS)], capture_output=True, text=True)
    check(probe.returncode == 0 and probe.stdout.strip().isdigit(),
          f"fec --print-fec-size failed: {probe.stdout!r} {probe.stderr!r}")
    print(f"fec tool: {fec_tool} (roots={FEC_ROOTS})")

    for path in (AVBTOOL, AVB_KEY, EROFS_LIB):
        check(path.is_file(), f"missing tool: {path}")
    stock_names = ["system_dlkm.img", "vendor_dlkm.img",
                   "vbmeta_system.img", "vbmeta_vendor.img"]
    for name in stock_names:
        check((STOCK_DIR / name).is_file(), f"missing stock reference {name}")

    lock_path = Path(args.inputs_lock)
    if not lock_path.is_absolute():
        lock_path = ROOT / lock_path
    lock_path = lock_path.resolve()
    try:
        inputs_lock_data, lock_sha = inputs_lock.load_lock_file(lock_path)
        artifact = Path(args.artifact) if args.artifact else (
            ROOT / ".freebuff" / inputs_lock.artifact_dir_name(inputs_lock_data))
        artifact = (ROOT / artifact).resolve()
        inputs_lock.verify_artifact_tree(inputs_lock_data, artifact)
        inputs_lock.verify_ota_tree(inputs_lock_data, STOCK_DIR, OTA_MANIFEST)
    except inputs_lock.LockError as exc:
        raise SystemExit(f"error: inputs lock: {exc}")

    release = (artifact / RELEASE_FILE).read_text().strip()
    check(bool(release), "empty kernel.release")
    revisions = {}
    for line in (artifact / "revisions.txt").read_text().splitlines():
        parts = line.split()
        if len(parts) == 2:
            revisions[parts[0]] = parts[1]
    check(revisions.get("lineage") == inputs_lock_data["aosp_boot"]["run_head_sha"],
          "revisions.txt lineage commit differs from pinned run")
    commit = revisions["lineage"][:9]
    run_match = re.match(r"aosp-boot-(\d+)$", artifact.name)
    check(run_match is not None, f"cannot derive CI run from {artifact.name}")
    ci_run = run_match.group(1)
    check(str(inputs_lock_data["aosp_boot"]["run_id"]) == ci_run,
          f"lock run id {inputs_lock_data['aosp_boot']['run_id']} "
          f"!= artifact run {ci_run}")

    out_dir = Path(args.out) if args.out else \
        ROOT / inputs_lock.package_name(inputs_lock_data)
    if not out_dir.is_absolute():
        out_dir = ROOT / out_dir
    out_dir = out_dir.resolve()

    repo = ROOT / "kernel" / "op13" / "ack-6.18"
    check(repo.is_dir(), "repo directory missing")

    moddir = artifact / "aosp-kernel" / "lib" / "modules" / release
    check(moddir.is_dir(), f"module dir missing: {moddir}")
    allko = {}
    for ko in moddir.rglob("*.ko"):
        check(ko.name not in allko, f"duplicate module basename {ko.name}")
        allko[ko.name] = ko
    deps, dep_order = module_dep_map_from_artifact(moddir)
    builtin = {Path(line.strip()).name for line in
               (moddir / "modules.builtin").read_text().splitlines() if line.strip()}
    first_stage = {p.name for p in
                   (artifact / "aosp-first-stage" / "lib" / "modules").glob("*.ko")}
    alias_lines = (moddir / "modules.alias").read_text().splitlines()
    softdep_lines = (moddir / "modules.softdep").read_text().splitlines()

    # Match both DLKMs against an in-tree module actually shipped in vendor_boot.
    reference = artifact / "aosp-first-stage" / "lib" / "modules" / "gh_rm_drv.ko"
    module_size = parse_elf_modinfo(reference)["this_module_size"]
    print(f"first-stage this_module size: {module_size}")

    # External modules (msm_drm + service module payload).
    manifest_rows = {}
    for line in (artifact / "vendor-modules" / "device-manifest.tsv").read_text().splitlines():
        if not line.strip() or line.startswith("#") or line.startswith("order\t"):
            continue
        parts = line.split("\t")
        check(len(parts) >= 7, f"bad device-manifest row: {line}")
        manifest_rows[parts[2]] = {
            "order": int(parts[0]), "module_path": parts[1],
            "sha256": parts[3], "vermagic": parts[4],
            "signer": parts[5], "size": int(parts[6]),
        }
    external_info = {}
    service_info = {}
    for module_name, row in manifest_rows.items():
        path = artifact / row["module_path"]
        check(path.is_file(), f"external module file missing: {row['module_path']}")
        info = parse_elf_modinfo(path)
        check(info["sha256"] == row["sha256"],
              f"{path.name}: sha256 differs from device-manifest")
        check(info["size"] == row["size"],
              f"{path.name}: size differs from device-manifest")
        check(info["vermagic"] == row["vermagic"],
              f"{path.name}: vermagic differs from device-manifest")
        validate_ko(info, release, module_size)
        external_info[path.name] = info
        if row["module_path"].startswith("vendor-modules/"):
            service_info[path.name] = info
    check(len(external_info) == 12, f"expected 12 external modules, got {len(external_info)}")

    ctx = {
        "artifact": artifact, "repo": repo, "release": release,
        "module_size": module_size,
        "allko": allko, "deps": deps, "dep_order": dep_order,
        "builtin": builtin, "first_stage": first_stage,
        "alias_lines": alias_lines, "softdep_lines": softdep_lines,
        "external_info": external_info, "service_info": service_info,
    }
    system = build_system_selection(ctx)
    ctx["system_selected"] = set(system["selected"])
    vendor = build_vendor_selection(ctx)
    check(not (set(system["selected"]) & set(vendor["selected"])),
          "module present in both DLKM images")

    print(f"artifact: {rel(artifact)} ({release}, commit {commit}, CI {ci_run})")
    print(f"system_dlkm modules: {len(system['selected'])} "
          f"(load: {system['load_count']}, kunit: {len(system['kunit_built'])}, "
          f"deps added: {system['closure_added']})")
    print(f"vendor_dlkm modules: {len(vendor['selected'])} "
          f"(service deps added: {vendor['closure_added_service']})")
    print(f"cross-partition vendor deps satisfied by system_dlkm: "
          f"{sum(len(v) for v in vendor['cross_system'].values())}")

    # EROFS images.
    erofs_mod = load_erofs_module()
    avbmod = load_avbtool_module()
    avb = avbmod.Avb()
    temp_dir = Path(tempfile.mkdtemp(prefix="op13-dlkm-"))
    print(f"temp: {temp_dir}")
    try:
        system_shared = [b"u:object_r:system_dlkm_file:s0"]
        vendor_shared = [b"u:object_r:vendor_configs_file:s0",
                         b"u:object_r:vendor_file:s0"]

        def system_xattr(path):
            return system_shared[0]

        def vendor_xattr(path):
            if path == "etc" or path.startswith("etc/"):
                return vendor_shared[0]
            return vendor_shared[1]

        sys_erofs, sys_meta = build_erofs_image(
            system["files"], system_xattr, system_shared, STATIC_BUILD_TIME)
        ven_erofs, ven_meta = build_erofs_image(
            vendor["files"], vendor_xattr, vendor_shared, STATIC_BUILD_TIME)
        check(sys_meta["original_image_size"] <= SYSTEM_PARTITION_SIZE - 65536,
              "system_dlkm EROFS too large for 16 MiB partition")
        check(ven_meta["original_image_size"] <= VENDOR_PARTITION_SIZE - 65536,
              "vendor_dlkm EROFS too large for stock partition")

        verify_erofs_image(erofs_mod, sys_erofs, system["files"], system_xattr,
                           system_shared, sys_meta, "system_dlkm")
        verify_erofs_image(erofs_mod, ven_erofs, vendor["files"], vendor_xattr,
                           vendor_shared, ven_meta, "vendor_dlkm")

        # Sign both images with AVB hashtree footers (FEC with fec tool).
        dlkm_results = {}
        for name, erofs_bytes, meta, part_size, partition_name in [
                ("system_dlkm", sys_erofs, sys_meta, SYSTEM_PARTITION_SIZE, "system_dlkm"),
                ("vendor_dlkm", ven_erofs, ven_meta, VENDOR_PARTITION_SIZE, "vendor_dlkm")]:
            work = temp_dir / f"{partition_name}.img"
            work.write_bytes(erofs_bytes)
            run_avbtool([
                "add_hashtree_footer", "--image", str(work),
                "--partition_size", str(part_size),
                "--partition_name", partition_name,
                "--hash_algorithm", "sha256",
                "--salt", AVB_SALT,
                "--block_size", str(BLOCK_SIZE),
                "--fec_num_roots", str(FEC_ROOTS),
                "--algorithm", "NONE",
                "--rollback_index", "0",
                "--rollback_index_location", "0",
                "--flags", "0",
                "--prop", f"com.android.build.{partition_name}.os_version:17",
                "--prop", f"com.android.build.{partition_name}.fingerprint:{AVB_FINGERPRINT}",
            ])
            signed = work.read_bytes()
            check(len(signed) == part_size,
                  f"{partition_name}: signed size {len(signed)} != {part_size}")
            check(signed[:len(erofs_bytes)] == erofs_bytes,
                  f"{partition_name}: signed image changed EROFS bytes")
            check(signed[-64:-64 + len(avbmod.AvbFooter.MAGIC)] == avbmod.AvbFooter.MAGIC,
                  f"{partition_name}: AVB footer magic absent")
            verify_out = run_avbtool(["verify_image", "--image", str(work)])
            check("Successfully verified footer and NONE vbmeta struct" in verify_out,
                  f"{partition_name}: footer/vbmeta verify failed")
            check(f"{partition_name}: Successfully verified sha256 hashtree" in verify_out,
                  f"{partition_name}: hashtree verify failed")
            info = run_avbtool(["info_image", "--image", str(work)])
            tree_offset = int(extract_info_field(
                info, r"Tree Offset:\s+(\d+)", "tree offset"))
            tree_size = int(extract_info_field(
                info, r"Tree Size:\s+(\d+)", "tree size"))
            fec_roots = int(extract_info_field(
                info, r"FEC num roots:\s+(\d+)", "fec roots"))
            fec_offset = int(extract_info_field(
                info, r"FEC offset:\s+(\d+)", "fec offset"))
            fec_size = int(extract_info_field(
                info, r"FEC size:\s+(\d+)", "fec size"))
            root_digest = extract_info_field(
                info, r"Root Digest:\s+([0-9a-f]{64})", "root digest")
            salt = extract_info_field(info, r"Salt:\s+([0-9a-f]+)", "salt")
            check(tree_offset == len(erofs_bytes),
                  f"{partition_name}: tree offset {tree_offset} != {len(erofs_bytes)}")
            check(fec_roots == FEC_ROOTS,
                  f"{partition_name}: FEC roots {fec_roots} != {FEC_ROOTS}")
            check(fec_offset == tree_offset + tree_size,
                  f"{partition_name}: FEC offset {fec_offset} not after tree "
                  f"{tree_offset + tree_size}")
            check(fec_size > 0 and fec_offset + fec_size <= part_size,
                  f"{partition_name}: invalid FEC size {fec_size}")
            # Recompute FEC bytes independently with the fec CLI and compare.
            fec_in = temp_dir / f"fec-in-{partition_name}.bin"
            fec_out = temp_dir / f"fec-out-{partition_name}.bin"
            fec_in.write_bytes(signed[:fec_offset])
            fec_proc = subprocess.run(
                [fec_tool, "--encode", "--roots", str(FEC_ROOTS),
                 str(fec_in), str(fec_out)], capture_output=True, text=True)
            check(fec_proc.returncode == 0,
                  f"{partition_name}: fec encode failed: {fec_proc.stderr}")
            fec_blob = fec_out.read_bytes()
            check(len(fec_blob) >= 60, f"{partition_name}: fec output too small")
            (magic, _, _, out_roots, out_size, _, _) = struct.unpack(
                "<LLLLLQ32s", fec_blob[-60:])
            check(magic == 0xFECFECFE and out_roots == FEC_ROOTS and
                  out_size == fec_size, f"{partition_name}: fec footer mismatch")
            check(fec_blob[:fec_size] ==
                  signed[fec_offset:fec_offset + fec_size],
                  f"{partition_name}: FEC parity bytes differ from fec output")
            check(salt == AVB_SALT, f"{partition_name}: salt mismatch")
            _, img_hdr, img_descs, _, _ = parse_avb_image(avbmod, avb, work)
            check(img_hdr.algorithm_type == 0 and img_hdr.flags == 0 and
                  img_hdr.rollback_index == 0 and img_hdr.rollback_index_location == 0,
                  f"{partition_name}: unexpected AVB header")
            ht = [d for d in img_descs
                  if isinstance(d, avbmod.AvbHashtreeDescriptor)]
            check(len(ht) == 1 and ht[0].partition_name == partition_name,
                  f"{partition_name}: descriptor mismatch")
            ht = ht[0]
            check(ht.root_digest.hex() == root_digest, "root digest mismatch")
            check(ht.image_size == len(erofs_bytes), "descriptor image size")
            check(ht.tree_offset == tree_offset and ht.tree_size == tree_size,
                  "descriptor tree fields")
            check(ht.fec_num_roots == FEC_ROOTS and
                  ht.fec_offset == fec_offset and ht.fec_size == fec_size,
                  "descriptor FEC fields")
            check(ht.flags == 0, "descriptor flags")
            dlkm_results[partition_name] = {
                "file": f"{partition_name}.img",
                "size": len(signed),
                "sha256": sha256(signed),
                "partition_size": part_size,
                "stock_partition_size": SYSTEM_STOCK_PARTITION_SIZE
                if partition_name == "system_dlkm" else VENDOR_PARTITION_SIZE,
                "needs_logical_partition_resize": partition_name == "system_dlkm",
                "erofs": {
                    "original_image_size": len(erofs_bytes),
                    "original_image_sha256": sha256(erofs_bytes),
                    "blocks": meta["blocks"],
                    "inodes": meta["inodes"],
                    "root_nid": meta["root_nid"],
                    "uuid": meta["uuid"],
                    "superblock_checksum": meta["checksum"],
                    "feature_compat": 7,
                    "feature_incompat": 1,
                    "compression": "none",
                    "xattr_ids": meta["shared_xattr_ids"],
                    "build_time": STATIC_BUILD_TIME,
                },
                "avb": {
                    "hashtree_descriptor_version": 1,
                    "algorithm": "NONE",
                    "hash_algorithm": "sha256",
                    "salt": AVB_SALT,
                    "root_digest": root_digest,
                    "tree_offset": tree_offset,
                    "tree_size": tree_size,
                    "fec_num_roots": fec_roots,
                    "fec_offset": fec_offset,
                    "fec_size": fec_size,
                    "fec_generated": True,
                    "fec_parity_recomputed": True,
                    "flags": 0,
                    "rollback_index": 0,
                    "rollback_index_location": 0,
                    "props": [
                        f"com.android.build.{partition_name}.os_version:17",
                        f"com.android.build.{partition_name}.fingerprint:{AVB_FINGERPRINT}",
                    ],
                    "footer_and_hashtree_verified": True,
                },
                "modules": system["modules_meta"]
                if partition_name == "system_dlkm" else vendor["modules_meta"],
                "signed_image": signed,
            }
            if partition_name == "system_dlkm":
                system.update({"erofs_meta": sys_meta, "avb_meta": ht})
            else:
                vendor.update({"erofs_meta": ven_meta, "avb_meta": ht})

        # Build vbmeta_system/vbmeta_vendor from stock templates.
        stock_vbmeta_system = (STOCK_DIR / "vbmeta_system.img").read_bytes()
        stock_vbmeta_vendor = (STOCK_DIR / "vbmeta_vendor.img").read_bytes()
        _, s_hdr, _, s_size, _ = parse_avb_image(
            avbmod, avb, STOCK_DIR / "vbmeta_system.img")
        _, v_hdr, _, v_size, _ = parse_avb_image(
            avbmod, avb, STOCK_DIR / "vbmeta_vendor.img")
        check(s_size == 8192 and v_size == 4096, "stock vbmeta sizes changed")
        check(s_hdr.required_libavb_version_minor == 0 and
              v_hdr.required_libavb_version_minor == 0,
              "unexpected stock libavb minor")
        sys_vbmeta_path = temp_dir / "vbmeta_system.img"
        ven_vbmeta_path = temp_dir / "vbmeta_vendor.img"
        vbmeta_system_meta = build_vbmeta(
            ctx, avbmod, avb, "system_dlkm", STOCK_DIR / "vbmeta_system.img",
            temp_dir / "system_dlkm.img", system["avb_meta"], sys_vbmeta_path,
            8192, s_hdr.required_libavb_version_minor)
        vbmeta_vendor_meta = build_vbmeta(
            ctx, avbmod, avb, "vendor_dlkm", STOCK_DIR / "vbmeta_vendor.img",
            temp_dir / "vendor_dlkm.img", vendor["avb_meta"], ven_vbmeta_path,
            4096, v_hdr.required_libavb_version_minor)

        # Assemble manifest.
        manifest = {
            "package": out_dir.name,
            "type": "dlkm-images-and-vbmeta",
            "kernel_release": release,
            "source_artifact": rel(artifact),
            "ci_run": ci_run,
            "commit": commit,
            "revisions": revisions,
            "inputs_lock": {
                "file": rel(lock_path),
                "sha256": lock_sha,
                "aosp_boot_run_id": inputs_lock_data["aosp_boot"]["run_id"],
                "aosp_boot_artifact_name":
                    inputs_lock_data["aosp_boot"]["artifact_name"],
                "aosp_boot_tree_sha256":
                    inputs_lock_data["aosp_boot"]["tree_sha256"],
                "ota_url": inputs_lock_data["ota"]["url"],
                "ota_manifest_size": inputs_lock_data["ota"]["manifest_size"],
                "ota_manifest_sha256": inputs_lock_data["ota"]["manifest_sha256"],
            },
            "device_touched": False,
            "not_tested_on_device": True,
            "stock_reference": {
                "ota": "lineage-24.0-20261215-nightly-dodge-signed.zip",
                "images": {
                    name: {
                        "size": (STOCK_DIR / name).stat().st_size,
                        "sha256": sha256((STOCK_DIR / name).read_bytes()),
                    } for name in stock_names
                },
            },
            "images": {
                "system_dlkm.img": {
                    **{k: v for k, v in dlkm_results["system_dlkm"].items()
                       if k != "signed_image"},
                    "load_order": system["load_order"],
                    "load_count": system["load_count"],
                    "kunit_built": system["kunit_built"],
                    "kunit_missing": system["kunit_missing"],
                    "missing_reference": system["missing_ref"],
                    "dependency_added": system["closure_added"],
                    "metadata_files": system["meta_files"],
                    "softdep_count": system["softdep_count"],
                    "alias_file_lines": system["alias_lines"],
                },
                "vendor_dlkm.img": {
                    **{k: v for k, v in dlkm_results["vendor_dlkm"].items()
                       if k != "signed_image"},
                    "dependency_added": vendor["closure_added_built"],
                    "service_dependency_added": vendor["closure_added_service"],
                    "cross_partition_system_deps": vendor["cross_system"],
                    "first_stage_deps": vendor["cross_first"],
                    "builtin_deps": vendor["cross_builtin"],
                    "layout": "flat /lib/modules, no modules.load/modules.dep (stock vendor_dlkm layout)",
                },
                "vbmeta_system.img": vbmeta_system_meta,
                "vbmeta_vendor.img": vbmeta_vendor_meta,
            },
            "verification": {
                "erofs_roundtrip_ok": True,
                "erofs_checksum_ok": True,
                "module_vermagic_ok": True,
                "module_sha256_from_source": True,
                "system_dependency_closure_ok": True,
                "vendor_dependency_closure_ok": True,
                "avb_hashtree_verified": True,
                "avb_vbmeta_signature_verified": True,
                "vbmeta_other_descriptors_preserved": True,
                "avb_verification_enabled": True,
                "inputs_locked": True,
                "fec_generated": True,
                "fec_parity_recomputed": True,
                "fec_note": (f"FEC RS parity generated by AOSP libfec 'fec' with "
                             f"{FEC_ROOTS} roots and recomputed byte-for-byte; "
                             "AVB hashtree verification enabled."),
            },
            "untested_runtime_surfaces": [
                "device-side flashing and fastbootd system_dlkm partition resize",
                "device-side AVB vbmeta_system/vbmeta_vendor acceptance",
                "dm-verity mount of uncompressed EROFS system_dlkm/vendor_dlkm",
                "module loading from DLKM partitions on 6.18",
                "SELinux labels of newly built DLKM files",
            ],
        }
        readme = render_readme(manifest)
        manifest_bytes = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode()

        # Verify signed images again from their final bytes.
        check(dlkm_results["system_dlkm"]["signed_image"] ==
              (temp_dir / "system_dlkm.img").read_bytes(), "system_dlkm temp mismatch")
        check(dlkm_results["vendor_dlkm"]["signed_image"] ==
              (temp_dir / "vendor_dlkm.img").read_bytes(), "vendor_dlkm temp mismatch")
        check(vbmeta_system_meta["size"] == 8192 and vbmeta_vendor_meta["size"] == 4096,
              "vbmeta size mismatch")

        # Write package atomically.
        out_dir.mkdir(parents=True, exist_ok=True)
        outputs = {
            "system_dlkm.img": dlkm_results["system_dlkm"]["signed_image"],
            "vendor_dlkm.img": dlkm_results["vendor_dlkm"]["signed_image"],
            "vbmeta_system.img": sys_vbmeta_path.read_bytes(),
            "vbmeta_vendor.img": ven_vbmeta_path.read_bytes(),
            "README.txt": readme.encode(),
            "manifest.json": manifest_bytes,
        }
        for name, data in outputs.items():
            write_atomic(out_dir / name, data)
        for name in ("system_dlkm.img", "vendor_dlkm.img",
                     "vbmeta_system.img", "vbmeta_vendor.img"):
            check((out_dir / name).read_bytes() == outputs[name],
                  f"written package file verify failed: {name}")
        check((out_dir / "manifest.json").read_bytes() == manifest_bytes,
              "manifest verify failed")

        print("package:", rel(out_dir))
        for name in ("system_dlkm.img", "vendor_dlkm.img",
                     "vbmeta_system.img", "vbmeta_vendor.img"):
            print(f"{name}: {len(outputs[name])} bytes sha256={sha256(outputs[name])}")
        print(f"system_dlkm: {len(system['selected'])} modules, "
              f"{dlkm_results['system_dlkm']['erofs']['original_image_size']} bytes EROFS")
        print(f"vendor_dlkm: {len(vendor['selected'])} modules, "
              f"{dlkm_results['vendor_dlkm']['erofs']['original_image_size']} bytes EROFS")
        print("vbmeta_system root digest:",
              [d for d in vbmeta_system_meta["descriptors"]
               if d.get("partition_name") == "system_dlkm"][0]["root_digest"])
        print("vbmeta_vendor root digest:",
              [d for d in vbmeta_vendor_meta["descriptors"]
               if d.get("partition_name") == "vendor_dlkm"][0]["root_digest"])
        print(f"AVB verification enabled; FEC generated (roots={FEC_ROOTS}, parity verified)")
    finally:
        if not args.keep_temp:
            shutil.rmtree(temp_dir, ignore_errors=True)


def render_readme(manifest):
    images = manifest["images"]
    sysimg = images["system_dlkm.img"]
    venimg = images["vendor_dlkm.img"]
    vsys = images["vbmeta_system.img"]
    vven = images["vbmeta_vendor.img"]
    fec_block = (
        f"- system_dlkm/vendor_dlkm FEC: AOSP libfec 'fec' ile RS parite\n"
        f"  üretildi (roots {sysimg['avb']['fec_num_roots']}); system_dlkm\n"
        f"  FEC offset {sysimg['avb']['fec_offset']}, size {sysimg['avb']['fec_size']};\n"
        f"  vendor_dlkm FEC offset {venimg['avb']['fec_offset']}, size {venimg['avb']['fec_size']}.\n"
        f"  FEC baytları CI'da fec aracıyla yeniden hesaplanıp birebir karşılaştırıldı.\n"
        f"  FEC parite baytlarının yerel doğrulaması libfec 'fec' aracı gerektirir.\n"
        f"  AVB hashtree/dm-verity doğrulaması açıktır."
    )
    return f"""OnePlus 13 (dodge) - ACK 6.18 DLKM ve vbmeta test paketi ({manifest['commit']})
=====================================================================

Bu paket CI artifact {manifest['ci_run']} (commit {manifest['commit']}) ve stok
OTA referansları kullanılarak hazırlandı. Girdiler dlkm-fec-inputs.lock.json
ile sabitlendi (sha256 {manifest['inputs_lock']['sha256']}); aosp-boot ağacı
{manifest['inputs_lock']['aosp_boot_tree_sha256']} ve stok OTA manifesti
{manifest['inputs_lock']['ota_manifest_sha256']} SHA256 ile doğrulandı.
Cihaza hiçbir şey yüklenmedi veya flaşlanmadı. AVB doğrulaması açıktır;
ana vbmeta değiştirilmedi.

Paket içeriği
-------------
- system_dlkm.img   : EROFS + AVB hashtree footer, partition 16 MiB (resize gerekli)
                      size {sysimg['size']} sha256 {sysimg['sha256']}
                      {len(sysimg['modules'])} modül; {sysimg['load_count']} modül modules.load içinde
                      root digest {sysimg['avb']['root_digest']}
- vendor_dlkm.img   : EROFS + AVB hashtree footer, stok partition 60719104 bayt
                      size {venimg['size']} sha256 {venimg['sha256']}
                      {len(venimg['modules'])} modül; stok düzeni (modules.load/dep yok)
                      root digest {venimg['avb']['root_digest']}
- vbmeta_system.img : stok vbmeta_system tabanlı, yalnız system_dlkm hashtree
                      descriptor'ı değiştirildi; diğer tüm descriptor'lar aynı
                      size {vsys['size']} sha256 {vsys['sha256']}
- vbmeta_vendor.img : stok vbmeta_vendor tabanlı, yalnız vendor_dlkm hashtree
                      descriptor'ı değiştirildi; diğer tüm descriptor'lar aynı
                      size {vven['size']} sha256 {vven['sha256']}
- manifest.json     : modül listeleri, kaynak yolları, SHA256, EROFS/AVB ve
                      bağımlılık kapanış kayıtları
- README.txt        : bu dosya

İmza ve AVB
-----------
- vbmeta_system.img ve vbmeta_vendor.img: SHA256_RSA4096, testkey_rsa4096.pem,
  public key SHA1 {vsys['public_key_sha1']} (stok ile aynı), rollback index
  {vsys['rollback_index']}, location 0, flags 0.
- system_dlkm/vendor_dlkm footer'ı: algorithm NONE, hash sha256, salt
  {AVB_SALT}, flags 0, rollback index 0.
{fec_block}
- vbmeta dosyalarındaki diğer partition descriptor'ları (pvmfw, product,
  system, system_ext; odm, vendor) ve tüm property descriptor'ları stok
  imajla bayt bayt aynıdır. Ana vbmeta zinciri değiştirilmedi.

system_dlkm modülleri ({len(sysimg['modules'])})
--------------------------------
- Referans 76 derlenmiş modül + 16 derlenmiş KUnit modülü + bağımlılık
  kapanışı için eklenen {', '.join(sysimg['dependency_added'])}.
- Eksik referans: {', '.join(sysimg['missing_reference'])}; eksik KUnit:
  {', '.join(sysimg['kunit_missing'])}.
- modules.load, KUnit modüllerini içermez (stok düzeni); modül adları
  .ko'suz ve bağımlılık sırasındadır.
- modüller düz /lib/modules altındadır; etc/build.prop, fs_config_dirs,
  fs_config_files ve modules.dep/alias/softdep vardır.
- modules.dep stok biçimindedir: hem modül hem bağımlılık yolları
  /system_dlkm/lib/modules/<ad>.ko biçimindedir; modules.load adları
  .ko'suzdur. Boş fs_config_dirs/fs_config_files dosyaları stok gibi
  layout 0 / raw 0'dır.
- NOTICE.xml.gz bu test imajına eklenmedi.

vendor_dlkm modülleri ({len(venimg['modules'])})
--------------------------------
- 73 referans derlenmiş modül + 2 aday eşleşme (qcom_stats ->
  qcom_rpmh_stats_v4.ko, rproc_qcom_common -> qcom_common.ko) +
  referans dışı crm-v2.ko + bağımlılık kapanışı için eklenen
  {', '.join(venimg['dependency_added'])}, {', '.join(venimg['service_dependency_added'])}.
- 4 referans harici modül: msm_drm.ko, oplus_trackpoint_report.ko,
  oplus_bsp_tp_notify.ko, oplus_bsp_fpga_notify.ko.
- msm_drm.ko bağımlılık kapanışı için servis payload'undaki 7 modül
  (boot_mode, buildvariant, oplusboot, oplus_charger_present,
  oplus_ftm_mode, oplus_bsp_boot_projectinfo, oplus_bsp_fpga_monitor)
  imaja eklendi. Diğer servis modülü cdt_integrity.ko bu imajda yoktur.
- vendor_dlkm'nin system_dlkm'deki modüllere bağımlılıkları (ör. rfkill,
  libarc4) system_dlkm imajında karşılanır; first-stage bağımlılıkları
  vendor_boot ramdisk'indedir.

Erofs ve boyut notları
----------------------
- İmajlar sıkıştırılmamış EROFS'tur (blok 4096, compat 0x7, incompat 0x1,
  superblock CRC32C, sistem_dlkm_file / vendor_configs_file / vendor_file
  SELinux xattr'ları).
- system_dlkm EROFS boyutu {sysimg['erofs']['original_image_size']} bayt;
  stok system_dlkm partition'ı {sysimg['stock_partition_size']} bayttır.
  Bu yüzden bu imaj için 16 MiB'lık partition gerekir:
  fastbootd'de 'fastboot resize-logical-partition system_dlkm 16777216'
  (veya eşdeğeri) yapılmadan stok boyuta yazılamaz. Bu işlem cihazda
  ayrı onay ve yedek ister; bu araç cihaza dokunmaz.
- vendor_dlkm EROFS boyutu {venimg['erofs']['original_image_size']} bayt;
  stok partition {venimg['stock_partition_size']} bayttır, sığar.

Güvenli kullanım
----------------
- Cihazda test edilmedi. Yalnızca kullanıcı açıkça onayladığında, bilinen
  iyi 6.6 ROM/boot/vbmeta/DLKM/super yedeği varken kullan.
- Önce 'OnePlus13-dodge-ACK-6.18-{manifest['commit']}-test-package'
  içindeki boot/vendor_boot/dtbo ile temel 6.18 açılışı doğrulanmalıdır.
- DLKM imajları AVB doğrulamasından geçmeden ve system_dlkm partition
  boyutu ayarlanmadan flaşlanmamalıdır. Bu paket tek başına cihaz testi
  değildir.
- op13/ack-6.18/dlkm-fec/build_dlkm_images.py ve tools/avbtool.py ile
  yeniden üretilebilir; girdiler inputs.lock.json ile sabitlenir ve FEC için
  libfec 'fec' aracı gerekir.
"""


if __name__ == "__main__":
    main()
