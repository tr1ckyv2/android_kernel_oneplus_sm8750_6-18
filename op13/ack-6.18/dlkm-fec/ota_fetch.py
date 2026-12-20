#!/usr/bin/env python3
"""Extract selected partition images from the OTA payload using range requests."""
import argparse
import bz2
import hashlib
import lzma
import struct
import urllib.request
from pathlib import Path

URL = ("https://mirrorbits.lineageos.org/full/dodge/20261215/"
       "lineage-24.0-20261215-nightly-dodge-signed.zip")
PAYLOAD_OFFSET = 5325
HEADER_SIZE = 24
MANIFEST_FILE = Path(".freebuff/ota_manifest.bin")
OUT_DIR = Path(".freebuff/ota_stock")

BLOCK = 4096


def range_fetch(url, start, end):
    request = urllib.request.Request(url)
    request.add_header("Range", f"bytes={start}-{end}")
    with urllib.request.urlopen(request, timeout=300) as response:
        data = response.read()
    if len(data) != end - start + 1:
        raise SystemExit(f"short read: {len(data)} != {end - start + 1}")
    return data


def read_varint(data, pos):
    result = 0
    shift = 0
    while True:
        byte = data[pos]
        pos += 1
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result, pos
        shift += 7


def parse_fields(data):
    fields = []
    pos = 0
    while pos < len(data):
        key, pos = read_varint(data, pos)
        number, wire = key >> 3, key & 7
        if wire == 0:
            value, pos = read_varint(data, pos)
        elif wire == 1:
            value = data[pos:pos + 8]
            pos += 8
        elif wire == 2:
            length, pos = read_varint(data, pos)
            value = data[pos:pos + length]
            pos += length
        elif wire == 5:
            value = data[pos:pos + 4]
            pos += 4
        else:
            raise SystemExit(f"unsupported wire type {wire}")
        fields.append((number, wire, value))
    return fields


def parse_extent(blob):
    start = count = None
    for number, wire, value in parse_fields(blob):
        if number == 1 and wire == 0:
            start = value
        elif number == 2 and wire == 0:
            count = value
    return start, count


def fetch_images(wanted, url=URL, payload_offset=PAYLOAD_OFFSET,
                 manifest_file=MANIFEST_FILE, out_dir=OUT_DIR,
                 manifest_size_expected=None, manifest_sha256=None):
    header = range_fetch(url, payload_offset, payload_offset + HEADER_SIZE - 1)
    version = struct.unpack_from(">Q", header, 4)[0]
    manifest_size = struct.unpack_from(">Q", header, 12)[0]
    meta_sig_size = struct.unpack_from(">I", header, 20)[0]
    if version != 2:
        raise SystemExit(f"unexpected version {version}")
    if manifest_size_expected is not None and manifest_size != manifest_size_expected:
        raise SystemExit(f"manifest size {manifest_size} != pinned {manifest_size_expected}")
    manifest = (manifest_file.read_bytes()
                if manifest_file.is_file() else b"")
    bad_hash = (manifest and manifest_sha256 is not None and
                hashlib.sha256(manifest).hexdigest() != manifest_sha256)
    if len(manifest) != manifest_size or bad_hash:
        print("fetching payload manifest via range request")
        manifest = range_fetch(url, payload_offset + HEADER_SIZE,
                               payload_offset + HEADER_SIZE + manifest_size - 1)
        if len(manifest) != manifest_size:
            raise SystemExit("manifest size mismatch")
        if manifest_sha256 is not None:
            actual_manifest = hashlib.sha256(manifest).hexdigest()
            if actual_manifest != manifest_sha256:
                raise SystemExit(f"manifest hash mismatch {actual_manifest} != "
                                 f"{manifest_sha256}")
        manifest_file.parent.mkdir(parents=True, exist_ok=True)
        manifest_file.write_bytes(manifest)
    data_base = payload_offset + HEADER_SIZE + manifest_size + meta_sig_size
    print("data base offset", data_base, "meta_sig", meta_sig_size)
    parts = {}
    for number, wire, blob in parse_fields(manifest):
        if number != 13 or wire != 2:
            continue
        inner = parse_fields(blob)
        name = None
        info = None
        ops = []
        for inum, iwire, ivalue in inner:
            if inum == 1 and iwire == 2:
                name = ivalue.decode()
            elif inum == 7 and iwire == 2:
                info = ivalue
            elif inum == 8 and iwire == 2:
                ops.append(ivalue)
        if name is None or info is None:
            continue
        size = None
        digest = None
        for inum, iwire, ivalue in parse_fields(info):
            if inum == 1 and iwire == 0:
                size = ivalue
            elif inum == 2 and iwire == 2:
                digest = ivalue
        parts[name] = (size, digest, ops)
    out_dir.mkdir(parents=True, exist_ok=True)
    for name in wanted:
        if name not in parts:
            raise SystemExit(f"partition not found: {name}")
        size, digest, ops = parts[name]
        image = bytearray(size)
        print(f"== {name}: size={size} ops={len(ops)} sha256={digest.hex() if digest else None}")
        for index, opblob in enumerate(ops):
            fields = parse_fields(opblob)
            op_type = None
            data_offset = 0
            data_length = 0
            dst = []
            data_hash = None
            for onum, owire, oval in fields:
                if onum == 1 and owire == 0:
                    op_type = oval
                elif onum == 2 and owire == 0:
                    data_offset = oval
                elif onum == 3 and owire == 0:
                    data_length = oval
                elif onum == 6 and owire == 2:
                    dst.append(parse_extent(oval))
                elif onum == 8 and owire == 2:
                    data_hash = oval
            print(f" op {index}: type={op_type} offset={data_offset} length={data_length} dst={dst}")
            if op_type == 6:  # ZERO
                payload = bytes(data_length)
            elif op_type in (0, 1, 8):
                if data_offset + data_length > 4_000_000_000:
                    raise SystemExit("bad data range")
                raw = range_fetch(url, data_base + data_offset,
                                  data_base + data_offset + data_length - 1)
                if data_hash is not None:
                    actual = hashlib.sha256(raw).digest()
                    if actual != data_hash:
                        raise SystemExit(f"{name} op {index}: data hash mismatch "
                                         f"{actual.hex()} != {data_hash.hex()}")
                if op_type == 1:
                    payload = bz2.decompress(raw)
                elif op_type == 8:
                    payload = lzma.decompress(raw)
                else:
                    payload = raw
            else:
                raise SystemExit(f"{name} op {index}: unsupported type {op_type}")
            cursor = 0
            for start_block, num_blocks in dst:
                length = num_blocks * BLOCK
                chunk = payload[cursor:cursor + length]
                if len(chunk) != length:
                    raise SystemExit(f"{name} op {index}: short payload for dst")
                begin = start_block * BLOCK
                image[begin:begin + length] = chunk
                cursor += length
            if cursor != len(payload):
                raise SystemExit(f"{name} op {index}: extra payload {len(payload) - cursor}")
        actual = hashlib.sha256(image).hexdigest()
        if digest is not None and bytes.fromhex(actual) != digest:
            raise SystemExit(f"{name}: full image hash mismatch {actual} != {digest.hex()}")
        out = out_dir / f"{name}.img"
        out.write_bytes(image)
        print(f"wrote {out} sha256={actual}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default=URL)
    parser.add_argument("--payload-offset", type=int, default=PAYLOAD_OFFSET)
    parser.add_argument("--manifest-file", default=str(MANIFEST_FILE))
    parser.add_argument("--out-dir", default=str(OUT_DIR))
    parser.add_argument("--manifest-size", type=int)
    parser.add_argument("--manifest-sha256")
    parser.add_argument("parts", nargs="+")
    args = parser.parse_args()
    fetch_images(args.parts, url=args.url,
                 payload_offset=args.payload_offset,
                 manifest_file=Path(args.manifest_file),
                 out_dir=Path(args.out_dir),
                 manifest_size_expected=args.manifest_size,
                 manifest_sha256=args.manifest_sha256)


if __name__ == "__main__":
    main()
