# -*- coding: utf-8 -*-
"""Pure-Python CMSIS-Pack Flash Algorithm (.FLM / ELF32) parser + SRAM layout planner."""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple


@dataclass
class FlashSectorInfo:
    size: int
    address: int


@dataclass
class FlashDeviceInfo:
    vers: int = 0
    dev_name: str = ""
    dev_type: int = 1
    dev_addr: int = 0
    dev_size: int = 0
    page_size: int = 0
    empty_val: int = 0xFF
    time_out_prog: int = 100
    time_out_erase: int = 1000
    sectors: List[FlashSectorInfo] = field(default_factory=list)

    @property
    def dev_type_name(self) -> str:
        return {
            0: "UNKNOWN",
            1: "ONCHIP",
            2: "EXT8BIT",
            3: "EXT16BIT",
            4: "EXT32BIT",
            5: "EXTSPI",
        }.get(self.dev_type, f"TYPE_{self.dev_type}")


@dataclass
class RamPlan:
    rambase: int
    ramsize: int
    code_start: int
    code_size: int
    data_size: int
    static_base: int
    stack_size: int
    stack_pointer: int
    buffer_count: int
    buffer_size: int
    program_buffer: int
    breakpoint_addr: int
    ramfree: int
    warning: str = ""

    @property
    def is_valid(self) -> bool:
        return self.ramfree >= 0


@dataclass
class FlmAlgorithm:
    path: str
    device: FlashDeviceInfo
    prg_code_addr: int
    prg_code: bytes
    prg_data_addr: int
    prg_data: bytes
    symbols: Dict[str, int] = field(default_factory=dict)
    raw_sections: List[Tuple[str, int, int, int]] = field(default_factory=list)  # name, addr, size, type

    def symbol(self, name: str) -> Optional[int]:
        return self.symbols.get(name)

    def plan_ram(
        self,
        rambase: int,
        ramsize: int,
        preferred_stack: int = 512,
        double_buffer: bool = True,
    ) -> RamPlan:
        """Compute SRAM layout for algorithm + stack + buffer(s) with overflow guard."""
        # Reserve 4 bytes at rambase for halt trampoline: BKPT #0; B . (0xE7FEBE00)
        header_size = 4
        code_start = rambase + header_size
        code_size = len(self.prg_code)
        data_size = len(self.prg_data)
        static_base = code_start + code_size

        # Align after code+data to 4 bytes
        used_base = (code_start + code_size + data_size + 3) & ~3
        avail = (rambase + ramsize) - used_base
        page = max(self.device.page_size or 256, 64)

        stack_candidates = [preferred_stack, 512, 256, 128]
        # Try double buffer -> single buffer -> reduced page buffer
        warning = ""
        chosen: Optional[Tuple[int, int, int]] = None
        for nbuf in ([2, 1] if double_buffer else [1]):
            for stack in stack_candidates:
                if avail >= stack + nbuf * page:
                    chosen = (stack, nbuf, page)
                    if nbuf < (2 if double_buffer else 1):
                        warning = f"SRAM tight: downgraded from double buffer to single buffer ({page} B)."
                    elif stack < preferred_stack:
                        warning = f"SRAM tight: stack shrunk to {stack} B."
                    break
            if chosen:
                break

        if chosen is None:
            # Try halving buffer size while keeping alignment >= 64 B
            stack = 128
            rem = avail - stack
            if rem >= 64:
                buf_sz = (rem // 64) * 64
                buf_sz = min(buf_sz, page)
                chosen = (stack, 1, buf_sz)
                warning = f"SRAM very tight: buffer reduced to {buf_sz} B (page={page} B), stack={stack} B."
            else:
                stack = preferred_stack
                nbuf = 1
                buf_sz = page
                ramfree = avail - stack - nbuf * buf_sz
                return RamPlan(
                    rambase=rambase,
                    ramsize=ramsize,
                    code_start=code_start,
                    code_size=code_size,
                    data_size=data_size,
                    static_base=static_base,
                    stack_size=stack,
                    stack_pointer=rambase + ramsize,
                    buffer_count=nbuf,
                    buffer_size=buf_sz,
                    program_buffer=used_base,
                    breakpoint_addr=rambase,
                    ramfree=ramfree,
                    warning=f"OVERFLOW GUARD: insufficient SRAM! ramfree={ramfree} B "
                    f"(need code+data+stack+buf > ramsize={ramsize} B).",
                )

        stack, nbuf, buf_sz = chosen
        prog_buf = used_base
        stack_ptr = (rambase + ramsize) & ~7
        ramfree = avail - stack - nbuf * buf_sz
        return RamPlan(
            rambase=rambase,
            ramsize=ramsize,
            code_start=code_start,
            code_size=code_size,
            data_size=data_size,
            static_base=static_base,
            stack_size=stack,
            stack_pointer=stack_ptr,
            buffer_count=nbuf,
            buffer_size=buf_sz,
            program_buffer=prog_buf,
            breakpoint_addr=rambase,
            ramfree=ramfree,
            warning=warning,
        )


def _read_cstr(buf: bytes, offset: int) -> str:
    end = buf.find(b"\x00", offset)
    if end == -1:
        end = len(buf)
    return buf[offset:end].decode("utf-8", errors="replace")


def _parse_flash_device_struct(data: bytes) -> FlashDeviceInfo:
    # ARM CMSIS FlashDevice layout:
    # uint16_t Vers; char DevName[128]; uint16_t DevType;
    # uint32_t DevAdr; uint32_t szDev; uint32_t szPage; uint32_t res;
    # uint8_t valEmpty; uint8_t pad[3];
    # uint32_t toProg; uint32_t toErase;
    # FlashSectors sectors[];  (uint32_t szSector, uint32_t AddrSector) terminated by 0xFFFFFFFF
    if len(data) < 160:
        raise ValueError(f"FlashDevice section too small ({len(data)} bytes)")
    vers = struct.unpack_from("<H", data, 0)[0]
    dev_name = _read_cstr(data[2:130], 0).strip()
    dev_type, dev_addr, dev_size, page_size, _res = struct.unpack_from("<HIIII", data, 130)
    empty_val = data[148]
    to_prog, to_erase = struct.unpack_from("<II", data, 152)

    sectors: List[FlashSectorInfo] = []
    pos = 160
    while pos + 8 <= len(data):
        sz, addr = struct.unpack_from("<II", data, pos)
        if sz == 0xFFFFFFFF and addr == 0xFFFFFFFF:
            break
        if sz == 0 and addr == 0:
            break
        sectors.append(FlashSectorInfo(size=sz, address=addr))
        pos += 8

    return FlashDeviceInfo(
        vers=vers,
        dev_name=dev_name,
        dev_type=dev_type,
        dev_addr=dev_addr,
        dev_size=dev_size,
        page_size=page_size,
        empty_val=empty_val,
        time_out_prog=to_prog,
        time_out_erase=to_erase,
        sectors=sectors,
    )


def parse_flm(path: str | Path) -> FlmAlgorithm:
    """Parse a standard ARM CMSIS-Pack .FLM ELF32 file."""
    p = Path(path)
    raw = p.read_bytes()
    if len(raw) < 52 or raw[:4] != b"\x7fELF":
        raise ValueError("Not a valid ELF32 .FLM file")
    if raw[4] != 1 or raw[5] != 1:
        raise ValueError("FLM must be 32-bit little-endian ARM ELF")

    e_shoff = struct.unpack_from("<I", raw, 32)[0]
    e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHH", raw, 46)

    sections: List[Tuple[int, int, int, int, int, int, int, int]] = []
    for i in range(e_shnum):
        off = e_shoff + i * e_shentsize
        sections.append(struct.unpack_from("<IIIIIIII", raw, off))
        # (sh_name, sh_type, sh_flags, sh_addr, sh_offset, sh_size, sh_link, sh_info)

    shstr_off = sections[e_shstrndx][4]
    shstr_sz = sections[e_shstrndx][5]
    shstrtab = raw[shstr_off : shstr_off + shstr_sz]

    sec_by_name: Dict[str, Tuple[int, bytes]] = {}
    raw_sec_list: List[Tuple[str, int, int, int]] = []
    symbols: Dict[str, int] = {}

    for sec in sections:
        sh_name, sh_type, _sh_flags, sh_addr, sh_offset, sh_size, sh_link, _sh_info = sec
        name = _read_cstr(shstrtab, sh_name)
        body = b"" if sh_type == 8 else raw[sh_offset : sh_offset + sh_size]
        raw_sec_list.append((name, sh_addr, sh_size, sh_type))
        if name:
            sec_by_name[name] = (sh_addr, body)

        # SHT_SYMTAB = 2
        if sh_type == 2 and sh_link < len(sections):
            str_sec = sections[sh_link]
            strtab = raw[str_sec[4] : str_sec[4] + str_sec[5]]
            for pos in range(0, len(body), 16):
                if pos + 16 > len(body):
                    break
                st_name, st_value, _st_size, st_info, _st_other, st_shndx = struct.unpack_from("<IIIBBH", body, pos)
                sym_name = _read_cstr(strtab, st_name)
                if sym_name and st_shndx != 0:
                    symbols[sym_name] = st_value

    prg_code_addr, prg_code = sec_by_name.get("PrgCode", (0, b""))
    prg_data_addr, prg_data = sec_by_name.get("PrgData", (0, b""))
    dev_desc_bytes = sec_by_name.get("DevDscr", (0, b""))[1]
    if not dev_desc_bytes:
        # Fallback: locate FlashDevice symbol inside its section
        if "FlashDevice" in symbols:
            for name, addr, size, stype in raw_sec_list:
                if stype != 8 and addr <= symbols["FlashDevice"] < addr + size:
                    off = symbols["FlashDevice"] - addr
                    dev_desc_bytes = sec_by_name[name][1][off:]
                    break

    if not dev_desc_bytes:
        raise ValueError("FLM missing DevDscr / FlashDevice descriptor")

    device = _parse_flash_device_struct(dev_desc_bytes)
    return FlmAlgorithm(
        path=str(p),
        device=device,
        prg_code_addr=prg_code_addr,
        prg_code=prg_code,
        prg_data_addr=prg_data_addr,
        prg_data=prg_data,
        symbols=symbols,
        raw_sections=raw_sec_list,
    )
