#!/usr/bin/env python3
"""Host-side verifier for the stock 6.6 dodge rollback package.

Checks canonical file set, size/SHA256 against manifest.json, stock OTA
manifest digest facts, AVB footers/hashtrees/signatures, vbmeta chain keys,
init_boot hash descriptor, and stock DLKM hashtree descriptor parity.
Read-only; never touches a device.
"""
import argparse
import hashlib
import importlib.util
import json
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_PKG = ROOT / "OnePlus13-dodge-ACK-6.18-a8624a1e5-rollback-package"
DEFAULT_AVBTOOL = ROOT / ".freebuff/tools/avbtool.py"
DEFAULT_KEY = ROOT / ".freebuff/tools/testkey_rsa4096.pem"

EXPECTED_OTA_MANIFEST_SHA256 = (
    "0948d86f775ab4470ce6e414cdae87c968f3f8384df9eb9c99bb53a778e0dd3b")
EXPECTED_KEY_SHA1 = "2597c218aae470a130f61162feaae70afd97f011"
EXPECTED_CHAINS = {
    "boot": 4,
    "dtbo": 3,
    "recovery": 1,
    "vbmeta_system": 2,
    "vbmeta_vendor": 5,
    "vendor_boot": 6,
}
EXPECTED_IMAGES = {
    "boot": "boot.img",
    "vendor_boot": "vendor_boot.img",
    "dtbo": "dtbo.img",
    "recovery": "recovery.img",
    "init_boot": "init_boot.img",
    "vbmeta": "vbmeta.img",
    "vbmeta_system": "vbmeta_system.img",
    "vbmeta_vendor": "vbmeta_vendor.img",
    "system_dlkm": "system_dlkm.img",
    "vendor_dlkm": "vendor_dlkm.img",
}
EXPECTED_FULL_ROM_SHA256 = (
    "8125d5094d7ac3aff34b01ac3872660d6031239b9f21ee82d322a19a46e037ad")
EXPECTED_STOCK_ROLLBACK = 1796083200


def check(cond, msg):
    if not cond:
        raise SystemExit(f"VERIFY FAILED: {msg}")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_module(name, path):
    check(path.is_file(), f"missing tool: {path}")
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def verify_rsa(mod, hdr, blob):
    _, alg = mod.lookup_algorithm_by_type(hdr.algorithm_type)
    check(alg.hash_name == "sha256" and alg.signature_num_bytes == 512,
          "vbmeta algorithm is not SHA256_RSA4096")
    aux_off = 256 + hdr.authentication_data_block_size
    aux = blob[aux_off:aux_off + hdr.auxiliary_data_block_size]
    digest = hashlib.sha256(blob[:256] + aux).digest()
    check(blob[256:288] == digest, "vbmeta stored digest mismatch")
    pub = blob[aux_off + hdr.public_key_offset:
               aux_off + hdr.public_key_offset + hdr.public_key_size]
    sig = blob[256 + hdr.signature_offset:
               256 + hdr.signature_offset + hdr.signature_size]
    check(len(sig) == 512, "vbmeta signature size is not 4096-bit")
    check(struct.unpack("!I", pub[:4])[0] == 4096, "vbmeta pubkey is not 4096-bit")
    modulus = mod.decode_long(pub[8:8 + 512])
    em = pow(mod.decode_long(sig), 65537, modulus).to_bytes(512, "big")
    check(em == alg.padding + digest, "vbmeta RSA signature invalid")
    key_sha1 = hashlib.sha1(pub).hexdigest()
    check(key_sha1 == EXPECTED_KEY_SHA1, f"vbmeta key sha1 {key_sha1} != testkey")
    return key_sha1


def parse_image(mod, avb, path):
    _, hdr, descs, _ = avb._parse_image(mod.ImageHandler(str(path), read_only=True))
    return hdr, descs


def parse_vbmeta(mod, avb, path):
    hdr, descs = parse_image(mod, avb, path)
    blob_len = 256 + hdr.authentication_data_block_size + hdr.auxiliary_data_block_size
    return hdr, descs, path.read_bytes()[:blob_len]


def run_verify_image(avbtool, path, key=None):
    cmd = [sys.executable, "-B", str(avbtool), "verify_image", "--image", str(path)]
    if key is not None:
        cmd += ["--key", str(key)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    check(proc.returncode == 0,
          f"avbtool verify_image failed for {path.name}:\n{proc.stdout}{proc.stderr}")
    check("Successfully verified" in (proc.stdout + proc.stderr),
          f"avbtool verify_image gave no success line for {path.name}")
    return proc.stdout


def hashtree_for(descs, mod, partition):
    matches = [d for d in descs
               if isinstance(d, mod.AvbHashtreeDescriptor)
               and d.partition_name == partition]
    check(len(matches) == 1,
          f"expected one hashtree descriptor for {partition}, got {len(matches)}")
    return matches[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", default=str(DEFAULT_PKG))
    parser.add_argument("--avbtool", default=str(DEFAULT_AVBTOOL))
    parser.add_argument("--key", default=str(DEFAULT_KEY))
    args = parser.parse_args()

    pkg = Path(args.package)
    if not pkg.is_absolute():
        pkg = ROOT / pkg
    avbtool = Path(args.avbtool)
    if not avbtool.is_absolute():
        avbtool = ROOT / avbtool
    key = Path(args.key)
    if not key.is_absolute():
        key = ROOT / key
    check(pkg.is_dir(), f"package directory missing: {pkg}")
    check(avbtool.is_file(), f"avbtool missing: {avbtool}")
    check(key.is_file(), f"testkey missing: {key}")

    mod = load_module("avbtool_rollback_verify", avbtool)
    avb = mod.Avb()
    manifest_path = pkg / "manifest.json"
    check(manifest_path.is_file(), "manifest.json missing")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    check(manifest.get("package") == pkg.name, "manifest package name mismatch")
    check(manifest.get("device_touched") is False, "manifest device_touched is not false")
    source = manifest.get("source", {})
    check(source.get("ota_manifest_sha256") == EXPECTED_OTA_MANIFEST_SHA256,
          "source OTA manifest sha256 mismatch")
    images = manifest.get("images", {})
    check(set(images) == set(EXPECTED_IMAGES), "manifest image set mismatch")
    actual_img_files = {p.name for p in pkg.glob("*.img")}
    check(actual_img_files == set(EXPECTED_IMAGES.values()),
          f"package .img file set mismatch: {sorted(actual_img_files)}")

    parsed = {}
    for part, file_name in EXPECTED_IMAGES.items():
        entry = images[part]
        path = pkg / file_name
        check(entry.get("file") == file_name, f"{part}: manifest file name mismatch")
        check(entry.get("partition") == part, f"{part}: manifest partition mismatch")
        check(entry.get("ota_manifest_match") is True, f"{part}: OTA digest flag not true")
        size = path.stat().st_size
        digest = sha256_file(path)
        check(size == entry.get("size"), f"{part}: size {size} != manifest {entry.get('size')}")
        check(digest == entry.get("sha256"), f"{part}: SHA256 {digest} != manifest")
        hdr, descs = parse_image(mod, avb, path)
        parsed[part] = (hdr, descs, digest)
        print(f"HASH OK {part:14s} size={size} sha256={digest}")

    # Keyed footer/signature images.
    for part in ("boot", "vendor_boot", "dtbo", "recovery"):
        path = pkg / EXPECTED_IMAGES[part]
        # verify_image --key checks the footer signature with testkey and the image hash.
        run_verify_image(avbtool, path, key)
        hdr, _, _ = parsed[part]
        check(hdr.rollback_index == EXPECTED_STOCK_ROLLBACK,
              f"{part}: rollback index {hdr.rollback_index}")
        check(hdr.flags == 0, f"{part}: flags {hdr.flags}")
        print(f"AVB OK   {part:14s} SHA256_RSA4096 testkey rollback={hdr.rollback_index} flags=0")

    # init_boot: NONE footer verified without key.
    run_verify_image(avbtool, pkg / "init_boot.img")
    print("AVB OK   init_boot      NONE footer + hashtree")

    # Main vbmeta signature, chain descriptors, init_boot hash descriptor.
    vbmeta_path = pkg / "vbmeta.img"
    hdr, descs, blob = parse_vbmeta(mod, avb, vbmeta_path)
    verify_rsa(mod, hdr, blob)
    check(hdr.rollback_index == 0 and hdr.flags == 3,
          f"vbmeta rollback/flags unexpected: {hdr.rollback_index}/{hdr.flags}")
    chains = {d.partition_name: d for d in descs
              if isinstance(d, mod.AvbChainPartitionDescriptor)}
    check({k: v.rollback_index_location for k, v in chains.items()} == EXPECTED_CHAINS,
          f"vbmeta chain locations mismatch: {sorted((k, v.rollback_index_location) for k, v in chains.items())}")
    for name, desc in chains.items():
        check(hashlib.sha1(desc.public_key).hexdigest() == EXPECTED_KEY_SHA1,
              f"vbmeta chain key mismatch for {name}")
    hashes = {d.partition_name: d for d in descs
              if isinstance(d, mod.AvbHashDescriptor)}
    init_desc = hashes.get("init_boot")
    check(init_desc is not None, "vbmeta has no init_boot hash descriptor")
    init_bytes = (pkg / "init_boot.img").read_bytes()
    calc = hashlib.sha256(init_desc.salt + init_bytes[:init_desc.image_size]).hexdigest()
    check(calc == init_desc.digest.hex(), "init_boot hash descriptor digest mismatch")
    print(f"AVB OK   vbmeta         RSA testkey rollback=0 flags=3 chains={EXPECTED_CHAINS}")
    print(f"AVB OK   init_boot hash descriptor digest={calc}")

    # vbmeta_system / vbmeta_vendor signatures and DLKM descriptor parity.
    for vb_part, dlkm_part in (("vbmeta_system", "system_dlkm"),
                               ("vbmeta_vendor", "vendor_dlkm")):
        vb_header, vb_descs, vb_blob = parse_vbmeta(
            mod, avb, pkg / EXPECTED_IMAGES[vb_part])
        verify_rsa(mod, vb_header, vb_blob)
        check(vb_header.rollback_index == EXPECTED_STOCK_ROLLBACK,
              f"{vb_part}: rollback index {vb_header.rollback_index}")
        check(vb_header.flags == 0, f"{vb_part}: flags {vb_header.flags}")
        vb_ht = hashtree_for(vb_descs, mod, dlkm_part)
        _, dlkm_descs, _ = parsed[dlkm_part]
        dlkm_ht = hashtree_for(dlkm_descs, mod, dlkm_part)
        check(vb_ht.root_digest == dlkm_ht.root_digest,
              f"{vb_part}: {dlkm_part} root digest mismatch")
        check(vb_ht.image_size == dlkm_ht.image_size,
              f"{vb_part}: {dlkm_part} image size mismatch")
        check(vb_ht.salt == dlkm_ht.salt, f"{vb_part}: {dlkm_part} salt mismatch")
        check((vb_ht.fec_num_roots, vb_ht.fec_offset, vb_ht.fec_size) ==
              (dlkm_ht.fec_num_roots, dlkm_ht.fec_offset, dlkm_ht.fec_size),
              f"{vb_part}: {dlkm_part} FEC fields mismatch")
        check(vb_ht.fec_num_roots == 2, f"{vb_part}: {dlkm_part} FEC roots != 2")
        print(f"AVB OK   {vb_part:14s} RSA testkey rollback={vb_header.rollback_index} "
              f"flags=0 descs={len(vb_descs)}; {dlkm_part} hashtree/FEC descriptor matches footer")

    # Stock DLKM footers: verify_image without key, FEC roots 2.
    for part in ("system_dlkm", "vendor_dlkm"):
        run_verify_image(avbtool, pkg / EXPECTED_IMAGES[part])
        _, descs, _ = parsed[part]
        ht = hashtree_for(descs, mod, part)
        check(ht.fec_num_roots == 2, f"{part}: FEC roots {ht.fec_num_roots} != 2")
        print(f"AVB OK   {part:14s} NONE footer + hashtree + FEC roots=2")

    # Open backup requirements pinned in manifest.
    missing = manifest.get("missing_before_device_write", {})
    super_missing = missing.get("super.img", {})
    check(super_missing.get("expected_size") == 13329498112,
          "super.img expected_size mismatch")
    rom = missing.get("full_6.6_rom_zip", {})
    check(rom.get("expected_sha256") == EXPECTED_FULL_ROM_SHA256,
          "full ROM expected sha256 mismatch")
    check(rom.get("local_sha256_verified") is False,
          "full ROM local_sha256_verified must stay false until ZIP is hashed locally")
    check(manifest.get("verification", {}).get("device_test_ready") is False,
          "device_test_ready must stay false before device-side backups")
    resize = manifest.get("system_dlkm_resize", {})
    check(resize.get("fits") is True, "resize geometry does not fit")
    check(resize.get("system_dlkm_new_size") == 16777216, "new system_dlkm size mismatch")
    check(resize.get("free_after_resize") == 6098665472, "free_after_resize mismatch")

    print(f"MANIFEST OK sha256={sha256_file(manifest_path)}")
    print("ROLLBACK SET VERIFY OK: 10 images; full ROM digest pinned, "
          "local ZIP not downloaded; device-side super backup still required")


if __name__ == "__main__":
    main()
