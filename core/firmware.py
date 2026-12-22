# -*- coding: utf-8 -*-
"""Pure-Python firmware loader/writer (Intel HEX, Raw BIN, ELF32) and merger."""

from __future__ import annotations

import hashlib
import struct
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple


@dataclass
class FirmwareSegment:
    address: int
    data: bytes
    source: str = ""

    @property
    def end(self) -> int:
        return self.address + len(self.data)


@dataclass
class FirmwareImage:
    path: str
    fmt: str  # HEX, BIN, ELF, MERGED
    segments: List[FirmwareSegment] = field(default_factory=list)
    entry_point: Optional[int] = None

    def normalize(self) -> None:
        """Sort and coalesce adjacent/touching segments."""
        if not self.segments:
            return
        ordered = sorted(self.segments, key=lambda s: s.address)
        merged: List[FirmwareSegment] = [ordered[0]]
        for seg in ordered[1:]:
            prev = merged[-1]
            if seg.address == prev.end:
                merged[-1] = FirmwareSegment(prev.address, prev.data + seg.data, prev.source)
            elif seg.address < prev.end:
                # Overwrite overlapping region with later segment
                prefix = prev.data[: seg.address - prev.address]
                suffix = prev.data[seg.end - prev.address :] if seg.end < prev.end else b""
                merged[-1] = FirmwareSegment(prev.address, prefix + seg.data + suffix, prev.source)
            else:
                merged.append(seg)
        self.segments = merged

    @property
    def base_address(self) -> int:
        return self.segments[0].address if self.segments else 0

    @property
    def end_address(self) -> int:
        return max((s.end for s in self.segments), default=0)

    @property
    def total_bytes(self) -> int:
        return sum(len(s.data) for s in self.segments)

    def to_flat_bytes(self, fill: int = 0xFF) -> Tuple[int, bytes]:
        if not self.segments:
            return 0, b""
        self.normalize()
        base = self.base_address
        size = self.end_address - base
        buf = bytearray([fill & 0xFF]) * size
        for seg in self.segments:
            off = seg.address - base
            buf[off : off + len(seg.data)] = seg.data
        return base, bytes(buf)

    def hashes(self) -> Dict[str, str]:
        _, flat = self.to_flat_bytes()
        crc = zlib.crc32(flat) & 0xFFFFFFFF
        return {
            "crc32": f"0x{crc:08X}",
            "md5": hashlib.md5(flat).hexdigest().upper(),
            "sha256": hashlib.sha256(flat).hexdigest().upper(),
        }


def parse_intel_hex(text: str, source: str = "") -> Tuple[List[FirmwareSegment], Optional[int]]:
    upper_addr = 0
    entry: Optional[int] = None
    chunks: Dict[int, bytearray] = {}
    cur_start: Optional[int] = None
    cur_buf: Optional[bytearray] = None

    for lineno, raw_line in enumerate(text.splitlines(), 1):
        line = raw_line.strip()
        if not line:
            continue
        if not line.startswith(":"):
            raise ValueError(f"Line {lineno}: missing ':' prefix in Intel HEX")
        try:
            rec = bytes.fromhex(line[1:])
        except ValueError as exc:
            raise ValueError(f"Line {lineno}: invalid hex characters") from exc
        if len(rec) < 5:
            raise ValueError(f"Line {lineno}: record too short")
        length = rec[0]
        addr16 = (rec[1] << 8) | rec[2]
        rtype = rec[3]
        data = rec[4 : 4 + length]
        if len(rec) != length + 5:
            raise ValueError(f"Line {lineno}: length mismatch")
        if (sum(rec) & 0xFF) != 0:
            raise ValueError(f"Line {lineno}: checksum mismatch")

        if rtype == 0x00:  # Data
            abs_addr = upper_addr + addr16
            if cur_start is not None and cur_buf is not None and abs_addr == cur_start + len(cur_buf):
                cur_buf.extend(data)
            else:
                if cur_start is not None and cur_buf is not None:
                    chunks[cur_start] = cur_buf
                cur_start = abs_addr
                cur_buf = bytearray(data)
        elif rtype == 0x01:  # EOF
            break
        elif rtype == 0x02:  # Extended Segment Address
            if length != 2:
                raise ValueError(f"Line {lineno}: invalid record 02 length")
            upper_addr = ((data[0] << 8) | data[1]) << 4
        elif rtype == 0x03:  # Start Segment Address
            if length == 4:
                cs = (data[0] << 8) | data[1]
                ip = (data[2] << 8) | data[3]
                entry = (cs << 4) + ip
        elif rtype == 0x04:  # Extended Linear Address
            if length != 2:
                raise ValueError(f"Line {lineno}: invalid record 04 length")
            upper_addr = ((data[0] << 8) | data[1]) << 16
        elif rtype == 0x05:  # Start Linear Address
            if length == 4:
                entry = struct.unpack(">I", data)[0]

    if cur_start is not None and cur_buf is not None:
        chunks[cur_start] = cur_buf

    segments = [FirmwareSegment(addr, bytes(buf), source) for addr, buf in sorted(chunks.items())]
    return segments, entry


def format_intel_hex(segments: List[FirmwareSegment], entry_point: Optional[int] = None, row_size: int = 16) -> str:
    def _rec(rtype: int, addr16: int, payload: bytes) -> str:
        header = bytes([len(payload), (addr16 >> 8) & 0xFF, addr16 & 0xFF, rtype]) + payload
        csum = (-sum(header)) & 0xFF
        return ":" + (header + bytes([csum])).hex().upper()

    lines: List[str] = []
    cur_upper: Optional[int] = None

    for seg in sorted(segments, key=lambda s: s.address):
        addr = seg.address
        data = seg.data
        pos = 0
        while pos < len(data):
            upper = (addr >> 16) & 0xFFFF
            if upper != cur_upper:
                lines.append(_rec(0x04, 0x0000, struct.pack(">H", upper)))
                cur_upper = upper
            rem_in_bank = 0x10000 - (addr & 0xFFFF)
            take = min(row_size, len(data) - pos, rem_in_bank)
            lines.append(_rec(0x00, addr & 0xFFFF, data[pos : pos + take]))
            addr += take
            pos += take

    if entry_point is not None:
        lines.append(_rec(0x05, 0x0000, struct.pack(">I", entry_point & 0xFFFFFFFF)))
    lines.append(":00000001FF")
    return "\n".join(lines) + "\n"


def parse_elf32_loadable(raw: bytes, source: str = "") -> Tuple[List[FirmwareSegment], Optional[int]]:
    if len(raw) < 52 or raw[:4] != b"\x7fELF":
        raise ValueError("Not a valid ELF file")
    ei_class = raw[4]
    ei_data = raw[5]
    if ei_class != 1:
        raise ValueError("Only 32-bit ELF (ARM Cortex-M) is supported")
    endian = "<" if ei_data == 1 else ">"

    e_entry, e_phoff, _e_shoff, _e_flags, _e_ehsize, e_phentsize, e_phnum = struct.unpack_from(
        f"{endian}III IHHH", raw, 24
    )
    segments: List[FirmwareSegment] = []
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        if off + 32 > len(raw):
            break
        p_type, p_offset, p_vaddr, p_paddr, p_filesz, _p_memsz, _p_flags, _p_align = struct.unpack_from(
            f"{endian}IIIIIIII", raw, off
        )
        # PT_LOAD = 1
        if p_type == 1 and p_filesz > 0:
            addr = p_paddr if p_paddr != 0 else p_vaddr
            chunk = raw[p_offset : p_offset + p_filesz]
            segments.append(FirmwareSegment(addr, chunk, source))

    return segments, e_entry


def load_firmware(path: str | Path, bin_base: int = 0x08000000) -> FirmwareImage:
    p = Path(path)
    ext = p.suffix.lower()
    if ext in (".hex", ".ihx", ".ihex"):
        segs, entry = parse_intel_hex(p.read_text(encoding="utf-8", errors="replace"), p.name)
        img = FirmwareImage(str(p), "HEX", segs, entry)
    elif ext in (".elf", ".axf", ".out"):
        segs, entry = parse_elf32_loadable(p.read_bytes(), p.name)
        img = FirmwareImage(str(p), "ELF", segs, entry)
    else:
        data = p.read_bytes()
        img = FirmwareImage(str(p), "BIN", [FirmwareSegment(bin_base, data, p.name)], bin_base)
    img.normalize()
    return img


def save_firmware(img: FirmwareImage, path: str | Path, fill: int = 0xFF) -> None:
    p = Path(path)
    ext = p.suffix.lower()
    if ext in (".hex", ".ihx", ".ihex"):
        p.write_text(format_intel_hex(img.segments, img.entry_point), encoding="utf-8")
    else:
        _, flat = img.to_flat_bytes(fill=fill)
        p.write_bytes(flat)


def find_overlaps(items: List[Tuple[str, int, bytes]]) -> List[str]:
    """Return human-readable warnings for overlapping address ranges."""
    ranges = sorted((addr, addr + len(data), name) for name, addr, data in items if data)
    warnings: List[str] = []
    for i in range(len(ranges) - 1):
        s1, e1, n1 = ranges[i]
        s2, e2, n2 = ranges[i + 1]
        if s2 < e1:
            warnings.append(
                f"Overlap: {n1} [0x{s1:08X}..0x{e1:08X}) <-> {n2} [0x{s2:08X}..0x{e2:08X})"
            )
    return warnings


def merge_firmwares(
    entries: List[Tuple[str, int, bytes]], fill: int = 0xFF
) -> FirmwareImage:
    segs = [FirmwareSegment(addr, data, name) for name, addr, data in entries if data]
    img = FirmwareImage(path="<merged>", fmt="MERGED", segments=segs)
    img.normalize()
    return img
