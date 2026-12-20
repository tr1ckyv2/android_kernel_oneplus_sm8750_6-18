#!/usr/bin/env python3
"""Small EROFS reader used to inspect and validate host-built DLKM images."""
import struct

BS_DEFAULT = 4096
EROFS_NULL_ADDR = 0xFFFFFFFF


class ErofsImage:
    def __init__(self, data):
        self.data = data
        sb = data[1024:1024 + 128]
        (self.magic, self.checksum, self.feature_compat, self.blkszbits,
         self.sb_extslots, self.root_nid, self.inos, self.build_time,
         self.build_time_nsec, self.blocks, self.meta_blkaddr,
         self.xattr_blkaddr, self.uuid, self.volume_name,
         self.feature_incompat, self.u1, self.extra_devices,
         self.devt_slotoff, self.dirblkbits, self.xattr_prefix_count,
         self.xattr_prefix_start, self.packed_nid,
         self.xattr_filter_reserved) = struct.unpack_from(
            "<3I2BHQQIIII16s16sIHHHBBIQB", sb, 0)
        self.bs = 1 << self.blkszbits
        self.dirblksize = self.bs << self.dirblkbits
        self.inode_start = self.meta_blkaddr * self.bs

    def inode(self, nid):
        off = self.inode_start + nid * 32
        fmt, xic, mode = struct.unpack_from("<HHH", self.data, off)
        version = fmt & 1
        layout = (fmt >> 1) & 7
        if version == 0:
            (fmt, xic, mode, nlink, size, res, raw, ino, uid, gid,
             res2) = struct.unpack_from("<HHHHIIIIHHI", self.data, off)
        else:
            (fmt, xic, mode, res, size, raw, ino, uid, gid, mtime,
             mtime_nsec, nlink, res2) = struct.unpack_from(
                "<HHHQIIIIQII16s", self.data, off)
        xattr_size = 0 if xic == 0 else 12 + 4 * (xic - 1)
        inline_off = off + (32 if version == 0 else 64) + xattr_size
        return {
            "nid": nid, "off": off, "version": version, "layout": layout,
            "mode": mode, "nlink": nlink, "size": size, "raw": raw,
            "ino": ino, "uid": uid, "gid": gid, "xic": xic,
            "xattr_size": xattr_size, "inline_off": inline_off,
        }

    def read_data(self, nid, limit=None):
        ino = self.inode(nid)
        size = ino["size"] if limit is None else min(ino["size"], limit)
        layout = ino["layout"]
        if layout not in (0, 2):
            raise ValueError(f"unsupported layout {layout} for nid {nid}")
        full = size // self.bs if layout == 2 else (size + self.bs - 1) // self.bs
        full_bytes = min(size, full * self.bs)
        if full_bytes and ino["raw"] != EROFS_NULL_ADDR:
            start = ino["raw"] * self.bs
            out = bytearray(self.data[start:start + full_bytes])
        else:
            out = bytearray()
        if layout == 2:
            tail = size - len(out)
            if tail > 0:
                out += self.data[ino["inline_off"]:ino["inline_off"] + tail]
        return bytes(out)

    def readdir(self, nid):
        data = self.read_data(nid)
        entries = []
        if len(data) < 12:
            return entries
        first_nameoff = struct.unpack_from("<H", data, 8)[0] & (self.dirblksize - 1)
        if not first_nameoff:
            raise ValueError(f"bad dir block for nid {nid}")
        ndirents = first_nameoff // 12
        for index in range(ndirents):
            dnid, nameoff, ftype, reserved = struct.unpack_from("<QHBB", data, index * 12)
            nameoff &= self.dirblksize - 1
            if index + 1 < ndirents:
                nxt = struct.unpack_from("<H", data, (index + 1) * 12 + 8)[0] & (self.dirblksize - 1)
            else:
                nxt = len(data)
            name = data[nameoff:nxt].split(b"\0", 1)[0].decode("utf-8")
            entries.append((name, dnid, ftype))
        return entries

    def lookup(self, nid, name):
        for entry_name, entry_nid, _ in self.readdir(nid):
            if entry_name == name:
                return entry_nid
        return None

    def walk(self, nid=None):
        if nid is None:
            nid = self.root_nid
        out = []
        for name, child, ftype in self.readdir(nid):
            if name in (".", ".."):
                continue
            ino = self.inode(child)
            out.append((name, child, ftype, ino))
            if ftype == 2:
                out.extend((name + "/" + sub, *rest)
                           for sub, *rest in self.walk(child))
        return out


def read_superblock(path):
    data = open(path, "rb").read()
    return ErofsImage(data)


if __name__ == "__main__":
    import sys
    image = read_superblock(sys.argv[1])
    print(f"magic={image.magic:#x} blocks={image.blocks} size={image.blocks * image.bs}")
    print(f"compat={image.feature_compat:#x} incompat={image.feature_incompat:#x} "
          f"root_nid={image.root_nid} inos={image.inos} meta_blkaddr={image.meta_blkaddr} "
          f"uuid={image.uuid.hex()}")
    for name, nid, ftype, ino in image.walk():
        print(f"{name} nid={nid} ft={ftype} mode={oct(ino['mode'])} size={ino['size']} "
              f"layout={ino['layout']} ver={ino['version']} raw={ino['raw']} xic={ino['xic']} ino={ino['ino']}")
