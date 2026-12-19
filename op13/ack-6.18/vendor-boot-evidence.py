#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Record module, DTB and DTBO evidence from a stock vendor_boot image.

Reads a local image only. Writes JSON for the port audit tools. It never
creates, modifies or flashes an image.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct


def lz4_block(src):
    out = bytearray()
    pos = 0
    n = len(src)
    while pos < n:
        token = src[pos]
        pos += 1
        lit = token >> 4
        if lit == 15:
            while True:
                b = src[pos]
                pos += 1
                lit += b
                if b != 255:
                    break
        out += src[pos:pos + lit]
        pos += lit
        if pos >= n:
            break
        off = src[pos] | (src[pos + 1] << 8)
        pos += 2
        if off == 0 or off > len(out):
            raise SystemExit(f"Invalid LZ4 offset {off}")
        mlen = (token & 0xF) + 4
        if (token & 0xF) == 15:
            while True:
                b = src[pos]
                pos += 1
                mlen += b
                if b != 255:
                    break
        start = len(out) - off
        for i in range(mlen):
            out.append(out[start + i])
    return bytes(out)


def lz4_legacy(data):
    if data[:4] != bytes.fromhex("02214c18"):
        raise SystemExit("Ramdisk is not LZ4 legacy data")
    pos = 4
    out = bytearray()
    while pos + 4 <= len(data):
        size = struct.unpack("<I", data[pos:pos + 4])[0]
        pos += 4
        if size == 0 or size > len(data) - pos:
            break
        out += lz4_block(data[pos:pos + size])
        pos += size
    return bytes(out)


def parse_cpio(data):
    pos = 0
    entries = []
    while True:
        if data[pos:pos + 6] not in (b"070701", b"070702"):
            if data[pos:pos + 4] == b"\0\0\0\0":
                break
            raise SystemExit(f"Bad cpio magic at {pos}")
        fields = [int(data[pos + i:pos + i + 8], 16)
                  for i in range(6, 110, 8)]
        _, _, _, _, _, _, filesize, _, _, _, _, namesize, _ = fields
        name_start = pos + 110
        name = data[name_start:name_start + namesize - 1].decode("utf-8", "replace")
        data_start = (name_start + namesize + 3) & ~3
        entries.append((name, data[data_start:data_start + filesize]))
        pos = (data_start + filesize + 3) & ~3
        if name == "TRAILER!!!":
            break
    return entries


def fdt_strings(blob, offset, length):
    return [x.decode("latin1") for x in blob[offset:offset + length].split(b"\0") if x]


def fdt_root(blob):
    magic, total, off_struct, off_strings, _, _, _, _, sz_str, _ = struct.unpack_from(
        ">10I", blob, 0)
    if magic != 0xd00dfeed or total > len(blob):
        raise ValueError("Invalid FDT")
    strings = blob[off_strings:off_strings + sz_str]
    pos = off_struct
    depth = 0
    root = {}
    while True:
        tag, = struct.unpack_from(">I", blob, pos)
        pos += 4
        if tag == 1:
            end = blob.index(b"\0", pos)
            depth += 1
            pos = (end + 4) & ~3
            if depth > 1:
                return root
        elif tag == 3:
            length, nameoff = struct.unpack_from(">2I", blob, pos)
            pos += 8
            value = blob[pos:pos + length]
            pos = (pos + length + 3) & ~3
            key = strings[nameoff:strings.index(b"\0", nameoff)].decode("latin1")
            root[key] = value
        elif tag == 2:
            depth -= 1
            if depth <= 0:
                return root
        elif tag == 9:
            return root
        elif tag != 4:
            raise ValueError(f"Unexpected FDT token {tag}")


def fdt_root_summary(blob, offset=0, size=None):
    data = blob[offset:offset + size] if size else blob[offset:]
    root = fdt_root(data)
    return {
        "model": fdt_strings(root.get("model", b""), 0, len(root.get("model", b""))),
        "compatible": fdt_strings(root.get("compatible", b""), 0,
                                  len(root.get("compatible", b""))),
        "msm_id": root.get("qcom,msm-id", b"").hex(),
        "board_id": root.get("qcom,board-id", b"").hex(),
        "size": len(data),
    }


def dtb_section(data):
    result = []
    pos = 0
    while True:
        start = data.find(b"\xd0\x0d\xfe\xed", pos)
        if start < 0:
            break
        if start + 40 > len(data):
            break
        total = struct.unpack_from(">I", data, start + 4)[0]
        if total < 40 or start + total > len(data):
            pos = start + 4
            continue
        try:
            summary = fdt_root_summary(data, start, total)
        except (ValueError, struct.error, IndexError):
            pos = start + 4
            continue
        summary["offset"] = start
        result.append(summary)
        pos = start + total
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("vendor_boot", type=Path)
    parser.add_argument("--dtbo", type=Path)
    parser.add_argument("-o", "--output", type=Path, required=True)
    args = parser.parse_args()

    image = args.vendor_boot.read_bytes()
    header_version, page_size, _, _, ramdisk_size = struct.unpack_from("<5I", image, 8)
    dtb_size = struct.unpack_from("<I", image, 2100)[0]
    haddr = image[:8]
    if haddr != b"VNDRBOOT":
        raise SystemExit("Not an Android vendor_boot image")
    ramdisk = image[page_size:page_size + ramdisk_size]
    cpio = lz4_legacy(ramdisk)
    entries = parse_cpio(cpio)
    modules = sorted(name.rsplit("/", 1)[-1] for name, _ in entries if name.endswith(".ko"))
    load = next(data for name, data in entries if name.endswith("/modules.load"))
    recovery = next(data for name, data in entries if name.endswith("/modules.load.recovery"))
    dtb_offset = page_size + ((ramdisk_size + page_size - 1) & ~(page_size - 1))
    dtb = image[dtb_offset:dtb_offset + dtb_size]
    result = {
        "source_file": args.vendor_boot.name,
        "sha256": hashlib.sha256(image).hexdigest(),
        "image_size": len(image),
        "vendor_boot_header": {
            "header_version": header_version,
            "page_size": page_size,
            "ramdisk_size": ramdisk_size,
            "dtb_size": dtb_size,
        },
        "ramdisk": {
            "format": "lz4_legacy",
            "entries": len(entries),
            "module_count": len(modules),
            "modules": modules,
            "modules_load": [x.decode() for x in load.splitlines() if x.strip()],
            "modules_load_recovery": [x.decode() for x in recovery.splitlines() if x.strip()],
        },
        "dtb": dtb_section(dtb),
    }
    if args.dtbo:
        dtbo = args.dtbo.read_bytes()
        magic, total, hsize, esize, count, ent_size, page, ver = struct.unpack_from(">8I", dtbo, 0)
        if magic != 0xd7b7ab1e:
            raise SystemExit("Not a DTBO table image")
        entries = []
        for i in range(count):
            fields = struct.unpack_from(">8I", dtbo, 32 + i * esize)
            entries.append({
                "size": fields[0], "offset": fields[1], "id": fields[2],
                "rev": fields[3], "custom": list(fields[4:8]),
            })
        result["dtbo"] = {
            "source_file": args.dtbo.name,
            "sha256": hashlib.sha256(dtbo).hexdigest(),
            "total_size": total,
            "header_size": hsize,
            "entry_size": esize,
            "entry_count": count,
            "page_size": page,
            "version": ver,
            "entries": entries,
        }
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(f"Wrote {args.output}: {len(modules)} ramdisk modules, "
          f"{len(result['dtb'])} DTBs, {result.get('dtbo', {}).get('entry_count', 0)} DTBOs")


if __name__ == "__main__":
    main()
