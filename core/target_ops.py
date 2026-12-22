# -*- coding: utf-8 -*-
"""High-level target operations controller supporting real CMSIS-DAP and Simulation."""

from __future__ import annotations

import struct
import time
from dataclasses import dataclass
from typing import Callable, Optional, Tuple

from core.chips import ChipSpec
from core.dap_hid import CmsisDapHidClient, DapError, ProbeInfo
from core.firmware import FirmwareImage
from core.flm_parser import FlmAlgorithm, RamPlan

LogFn = Callable[[str, str], None]  # (level, message)
ProgressFn = Callable[[int, str], None]  # (0..100, text)
CancelFn = Callable[[], bool]


@dataclass
class ConnectOptions:
    speed_hz: int = 2_000_000
    swj_type: int = 1  # 1=SWD, 0=JTAG
    conn_type: int = 1  # 0=Normal, 1=Under Reset, 2=POR, 3=Pre-reset
    reset_type: int = 0  # 0=Auto, 1=SYSRESETREQ, 2=VECTRESET, 3=HW nRST
    retries: int = 5
    por_up_delay_ms: int = 50
    por_down_delay_ms: int = 500
    off_up_delay_ms: int = 100
    off_down_delay_ms: int = 500


@dataclass
class TargetStatus:
    connected: bool = False
    is_sim: bool = False
    probe_name: str = ""
    vendor: str = ""
    product: str = ""
    serial: str = ""
    fw_version: str = ""
    dpidr: int = 0
    cpuid: int = 0
    core_name: str = ""


def decode_cpuid(cpuid: int) -> str:
    part = (cpuid >> 4) & 0xFFF
    return {
        0xC20: "Cortex-M0",
        0xC60: "Cortex-M0+",
        0xC23: "Cortex-M3",
        0xC24: "Cortex-M4",
        0xC27: "Cortex-M7",
        0xD20: "Cortex-M23",
        0xD21: "Cortex-M33",
    }.get(part, f"ARM Part 0x{part:03X}")


class TargetController:
    """Orchestrates Connect / Erase / Program / Verify / Read / BlankCheck / Reset."""

    def __init__(self, log: LogFn) -> None:
        self.log = log
        self.status = TargetStatus()
        self.probe: Optional[ProbeInfo] = None
        self.client: Optional[CmsisDapHidClient] = None
        self._sim_flash: bytearray = bytearray()
        self._sim_base: int = 0x08000000
        self._sim_ob: bytearray = bytearray(
            [0xA5, 0x5A, 0xFF, 0x00, 0xFF, 0x00, 0xFF, 0x00, 0xFF, 0x00, 0xFF, 0x00, 0xFF, 0x00, 0xFF, 0x00]
        )

    def _ensure_sim_mem(self, chip: ChipSpec) -> None:
        if len(self._sim_flash) != chip.flash_size or self._sim_base != chip.flash_base:
            self._sim_base = chip.flash_base
            self._sim_flash = bytearray([chip.empty_val & 0xFF]) * chip.flash_size

    def connect(self, probe: ProbeInfo, chip: ChipSpec, opts: ConnectOptions) -> TargetStatus:
        self.disconnect()
        self.probe = probe

        if probe.is_sim:
            self._ensure_sim_mem(chip)
            fake_dpidr = 0x2BA01477
            fake_cpuid = 0x412FC231 if "M3" in chip.core else (0x410CC601 if "M0+" in chip.core else 0x410FC241)
            self.status = TargetStatus(
                connected=True,
                is_sim=True,
                probe_name=probe.name,
                vendor=probe.vendor,
                product=probe.product,
                serial=probe.serial,
                fw_version=probe.fw_version,
                dpidr=fake_dpidr,
                cpuid=fake_cpuid,
                core_name=f"{chip.core} (Simulated)",
            )
            self.log("INFO", f"[SIM] 已连接虚拟调试器: {probe.serial} @ {opts.speed_hz // 1000} kHz")
            self.log("INFO", f"[SIM] Target DPIDR=0x{fake_dpidr:08X}, CPUID=0x{fake_cpuid:08X} ({chip.core})")
            return self.status

        if probe.backend == "pyocd":
            self.log("WARN", "pyOCD 后端探测已识别该设备；当前直连引擎优先使用原生 HID CMSIS-DAP v1 通道。")
            raise DapError("请先使用 CMSIS-DAP v1 HID 通道或安装匹配版本的 pyOCD 驱动。")

        last_err: Optional[Exception] = None
        for attempt in range(1, max(opts.retries, 1) + 1):
            client = CmsisDapHidClient(probe.path)
            try:
                client.open()
                vendor = client.get_info_str(0x01) or probe.vendor
                product = client.get_info_str(0x02) or probe.product
                serial = client.get_info_str(0x03) or probe.serial
                fw_ver = client.get_info_str(0x04) or "1.0"
                under_rst = opts.conn_type in (1, 2, 3)
                dpidr, cpuid = client.init_swd_target(opts.speed_hz, under_reset=under_rst)
                self.client = client
                self.status = TargetStatus(
                    connected=True,
                    is_sim=False,
                    probe_name=probe.name,
                    vendor=vendor,
                    product=product,
                    serial=serial,
                    fw_version=fw_ver,
                    dpidr=dpidr,
                    cpuid=cpuid,
                    core_name=decode_cpuid(cpuid),
                )
                self.log("INFO", f"已连接硬件调试器: {product} (SN={serial}, FW={fw_ver})")
                self.log(
                    "INFO",
                    f"DPIDR=0x{dpidr:08X}, CPUID=0x{cpuid:08X} ({self.status.core_name}), "
                    f"SWD={opts.speed_hz // 1000} kHz",
                )
                return self.status
            except Exception as exc:
                last_err = exc
                client.close()
                self.log("WARN", f"第 {attempt}/{opts.retries} 次连接失败: {exc}")
                time.sleep(0.15)
        raise DapError(f"连接目标芯片失败（已重试 {opts.retries} 次）: {last_err}")

    def disconnect(self) -> None:
        if self.client is not None:
            try:
                self.client.close()
            except Exception:
                pass
            self.client = None
        if self.status.connected:
            self.log("INFO", "已断开调试器连接。")
        self.status = TargetStatus()

    def _check_connected(self) -> None:
        if not self.status.connected:
            raise DapError("尚未连接目标设备，请先点击「连接」。")

    def _prepare_flm(self, flm: Optional[FlmAlgorithm], chip: ChipSpec) -> Tuple[FlmAlgorithm, RamPlan]:
        if flm is None:
            raise DapError("硬件烧录/擦除需要先在左侧或工具栏加载目标芯片的 CMSIS .FLM 算法文件。")
        plan = flm.plan_ram(chip.ram_base, chip.ram_size)
        if not plan.is_valid:
            raise DapError(plan.warning)
        if plan.warning:
            self.log("WARN", plan.warning)
        assert self.client is not None
        # Write BKPT #0; B . trampoline at rambase + PrgCode + PrgData
        trampoline = struct.pack("<HH", 0xBE00, 0xE7FE)
        self.client.write_memory(plan.breakpoint_addr, trampoline)
        self.client.write_memory(plan.code_start, flm.prg_code)
        if flm.prg_data:
            self.client.write_memory(plan.static_base, flm.prg_data)
        self.log(
            "DEBUG",
            f"FLM 已加载至 SRAM: base=0x{plan.rambase:08X}, code={plan.code_size}B, "
            f"buf={plan.buffer_count}x{plan.buffer_size}B, ramfree={plan.ramfree}B",
        )
        return flm, plan

    def _call_flm(self, flm: FlmAlgorithm, plan: RamPlan, name: str, r0=0, r1=0, r2=0, r3=0, timeout_s=10.0) -> int:
        sym = flm.symbol(name)
        if sym is None:
            raise DapError(f"FLM 缺少必需符号: {name}")
        assert self.client is not None
        addr = plan.code_start + (sym - flm.prg_code_addr)
        return self.client.run_flm_function(
            addr, plan.static_base, plan.stack_pointer, plan.breakpoint_addr, r0, r1, r2, r3, timeout_s
        )

    def erase_chip(
        self, chip: ChipSpec, flm: Optional[FlmAlgorithm], progress: ProgressFn, cancelled: CancelFn
    ) -> None:
        self._check_connected()
        progress(10, "正在全片擦除...")
        if self.status.is_sim:
            self._ensure_sim_mem(chip)
            steps = 8
            for i in range(steps):
                if cancelled():
                    raise DapError("操作已取消。")
                time.sleep(0.05)
                progress(10 + int((i + 1) * 90 / steps), f"[SIM] 擦除中 {i + 1}/{steps}...")
            self._sim_flash[:] = bytes([chip.empty_val & 0xFF]) * chip.flash_size
            self.log("INFO", f"[SIM] 全片擦除完成 ({chip.flash_size // 1024} KB)。")
            progress(100, "全片擦除完成")
            return

        alg, plan = self._prepare_flm(flm, chip)
        init_rc = self._call_flm(alg, plan, "Init", chip.flash_base, 0, 1)
        if init_rc != 0:
            raise DapError(f"FLM Init(Erase) 返回错误码: {init_rc}")
        try:
            rc = self._call_flm(alg, plan, "EraseChip", timeout_s=max(alg.device.time_out_erase / 1000.0, 15.0))
            if rc != 0:
                raise DapError(f"FLM EraseChip 返回错误码: {rc}")
        finally:
            try:
                self._call_flm(alg, plan, "UnInit", 1)
            except Exception:
                pass
        progress(100, "全片擦除完成")
        self.log("INFO", "硬件全片擦除完成。")

    def blank_check(
        self, chip: ChipSpec, progress: ProgressFn, cancelled: CancelFn
    ) -> Tuple[bool, Optional[int]]:
        self._check_connected()
        empty = chip.empty_val & 0xFF
        chunk = max(chip.sector_size, 1024)
        total = chip.flash_size
        pos = 0
        while pos < total:
            if cancelled():
                raise DapError("操作已取消。")
            take = min(chunk, total - pos)
            if self.status.is_sim:
                self._ensure_sim_mem(chip)
                data = bytes(self._sim_flash[pos : pos + take])
                time.sleep(0.015)
            else:
                assert self.client is not None
                data = self.client.read_memory(chip.flash_base + pos, take)
            for i, b in enumerate(data):
                if b != empty:
                    bad_addr = chip.flash_base + pos + i
                    self.log("WARN", f"查空未通过: 首个非空字节 @ 0x{bad_addr:08X} = 0x{b:02X}")
                    progress(100, f"发现非空地址 0x{bad_addr:08X}")
                    return False, bad_addr
            pos += take
            progress(int(pos * 100 / total), f"查空进度: 0x{chip.flash_base + pos:08X}")
        self.log("INFO", f"查空通过: {total // 1024} KB 全部为 0x{empty:02X}。")
        progress(100, "查空通过")
        return True, None

    def read_flash(
        self, chip: ChipSpec, addr: int, size: int, progress: ProgressFn, cancelled: CancelFn
    ) -> bytes:
        self._check_connected()
        out = bytearray()
        chunk = 1024
        pos = 0
        while pos < size:
            if cancelled():
                raise DapError("操作已取消。")
            take = min(chunk, size - pos)
            if self.status.is_sim:
                self._ensure_sim_mem(chip)
                rel = addr + pos - self._sim_base
                if 0 <= rel < len(self._sim_flash):
                    seg = bytes(self._sim_flash[rel : rel + take])
                    if len(seg) < take:
                        seg += bytes([chip.empty_val]) * (take - len(seg))
                else:
                    seg = bytes([chip.empty_val]) * take
                time.sleep(0.008)
            else:
                assert self.client is not None
                seg = self.client.read_memory(addr + pos, take)
            out.extend(seg)
            pos += take
            progress(int(pos * 100 / max(size, 1)), f"读取中 {pos}/{size} B")
        self.log("INFO", f"回读完成: 0x{addr:08X}, 共 {size} 字节。")
        progress(100, "回读完成")
        return bytes(out)

    def program_and_verify(
        self,
        chip: ChipSpec,
        fw: FirmwareImage,
        flm: Optional[FlmAlgorithm],
        erase_mode: int,  # 0=none, 1=full, 2=sectors
        do_program: bool,
        do_verify: bool,
        do_reset_run: bool,
        reset_hw: bool,
        progress: ProgressFn,
        cancelled: CancelFn,
    ) -> None:
        self._check_connected()
        if not fw.segments:
            raise DapError("请先加载固件文件 (.hex / .bin / .elf)。")

        t0 = time.monotonic()
        if self.status.is_sim:
            self._ensure_sim_mem(chip)
            if erase_mode in (1, 2):
                progress(10, "[SIM] 擦除目标区域...")
                time.sleep(0.12)
                if erase_mode == 1:
                    self._sim_flash[:] = bytes([chip.empty_val & 0xFF]) * chip.flash_size
                else:
                    for seg in fw.segments:
                        rel_s = max(0, seg.address - self._sim_base)
                        rel_e = min(len(self._sim_flash), seg.end - self._sim_base)
                        if rel_e > rel_s:
                            self._sim_flash[rel_s:rel_e] = bytes([chip.empty_val & 0xFF]) * (rel_e - rel_s)
                self.log("INFO", "[SIM] 擦除完成。")

            if do_program:
                total = max(fw.total_bytes, 1)
                written = 0
                for seg in fw.segments:
                    pos = 0
                    step = max(chip.page_size, 256)
                    while pos < len(seg.data):
                        if cancelled():
                            raise DapError("操作已取消。")
                        chunk = seg.data[pos : pos + step]
                        rel = seg.address + pos - self._sim_base
                        if rel < 0 or rel + len(chunk) > len(self._sim_flash):
                            raise DapError(
                                f"固件地址超出芯片 Flash 范围: 0x{seg.address + pos:08X} "
                                f"(允许 0x{self._sim_base:08X}..0x{self._sim_base + chip.flash_size:08X})"
                            )
                        self._sim_flash[rel : rel + len(chunk)] = chunk
                        pos += len(chunk)
                        written += len(chunk)
                        pct = 15 + int(written * 55 / total)
                        progress(pct, f"[SIM] 编程 {written}/{total} B")
                        time.sleep(0.008)
                self.log("INFO", f"[SIM] 编程完成: {fw.total_bytes} 字节。")

            if do_verify:
                total = max(fw.total_bytes, 1)
                checked = 0
                for seg in fw.segments:
                    rel = seg.address - self._sim_base
                    actual = bytes(self._sim_flash[rel : rel + len(seg.data)])
                    if actual != seg.data:
                        for i, (a, b) in enumerate(zip(actual, seg.data)):
                            if a != b:
                                raise DapError(
                                    f"校验失败 @ 0x{seg.address + i:08X}: 期望 0x{b:02X}, 实际 0x{a:02X}"
                                )
                    checked += len(seg.data)
                    progress(70 + int(checked * 25 / total), f"[SIM] 校验 {checked}/{total} B")
                    time.sleep(0.006)
                self.log("INFO", "[SIM] 校验通过，数据 100% 一致。")

            if do_reset_run:
                progress(98, "[SIM] 复位运行...")
                time.sleep(0.05)
                self.log("INFO", "[SIM] 目标芯片已复位并运行。")

            dt = time.monotonic() - t0
            progress(100, f"全部完成 ({dt:.2f}s)")
            self.log("INFO", f"[SIM] 下载流程完成，耗时 {dt:.2f}s。")
            return

        # Real CMSIS-DAP hardware path with CMSIS .FLM execution
        alg, plan = self._prepare_flm(flm, chip)
        if erase_mode == 1:
            progress(5, "全片擦除...")
            if self._call_flm(alg, plan, "Init", chip.flash_base, 0, 1) != 0:
                raise DapError("FLM Init(EraseChip) 失败")
            if self._call_flm(alg, plan, "EraseChip", timeout_s=max(alg.device.time_out_erase / 1000.0, 15.0)) != 0:
                raise DapError("FLM EraseChip 失败")
            self._call_flm(alg, plan, "UnInit", 1)
            self.log("INFO", "全片擦除完成。")
        elif erase_mode == 2:
            progress(5, "按扇区擦除...")
            sec_sz = max(chip.sector_size, 512)
            addrs = set()
            for seg in fw.segments:
                s = (seg.address // sec_sz) * sec_sz
                while s < seg.end:
                    addrs.add(s)
                    s += sec_sz
            if self._call_flm(alg, plan, "Init", chip.flash_base, 0, 1) != 0:
                raise DapError("FLM Init(EraseSector) 失败")
            for idx, sa in enumerate(sorted(addrs)):
                if cancelled():
                    raise DapError("操作已取消。")
                if self._call_flm(alg, plan, "EraseSector", sa) != 0:
                    raise DapError(f"EraseSector 失败 @ 0x{sa:08X}")
                progress(5 + int((idx + 1) * 20 / max(len(addrs), 1)), f"擦除扇区 0x{sa:08X}")
            self._call_flm(alg, plan, "UnInit", 1)
            self.log("INFO", f"已擦除 {len(addrs)} 个扇区。")

        if do_program:
            if self._call_flm(alg, plan, "Init", chip.flash_base, 0, 2) != 0:
                raise DapError("FLM Init(Program) 失败")
            try:
                assert self.client is not None
                total = max(fw.total_bytes, 1)
                written = 0
                step = plan.buffer_size
                for seg in fw.segments:
                    pos = 0
                    while pos < len(seg.data):
                        if cancelled():
                            raise DapError("操作已取消。")
                        chunk = seg.data[pos : pos + step]
                        self.client.write_memory(plan.program_buffer, chunk)
                        rc = self._call_flm(
                            alg, plan, "ProgramPage", seg.address + pos, len(chunk), plan.program_buffer
                        )
                        if rc != 0:
                            raise DapError(f"ProgramPage 失败 @ 0x{seg.address + pos:08X}, rc={rc}")
                        pos += len(chunk)
                        written += len(chunk)
                        progress(25 + int(written * 45 / total), f"编程 {written}/{total} B")
                self.log("INFO", f"编程完成: {fw.total_bytes} 字节。")
            finally:
                try:
                    self._call_flm(alg, plan, "UnInit", 2)
                except Exception:
                    pass

        if do_verify:
            assert self.client is not None
            total = max(fw.total_bytes, 1)
            checked = 0
            for seg in fw.segments:
                pos = 0
                step = 1024
                while pos < len(seg.data):
                    if cancelled():
                        raise DapError("操作已取消。")
                    chunk = seg.data[pos : pos + step]
                    actual = self.client.read_memory(seg.address + pos, len(chunk))
                    if actual != chunk:
                        for i, (a, b) in enumerate(zip(actual, chunk)):
                            if a != b:
                                raise DapError(
                                    f"校验失败 @ 0x{seg.address + pos + i:08X}: 期望 0x{b:02X}, 实际 0x{a:02X}"
                                )
                    pos += len(chunk)
                    checked += len(chunk)
                    progress(70 + int(checked * 25 / total), f"校验 {checked}/{total} B")
            self.log("INFO", "校验通过，数据完全一致。")

        if do_reset_run:
            self.reset_and_run(hw_rst=reset_hw)

        dt = time.monotonic() - t0
        progress(100, f"全部完成 ({dt:.2f}s)")
        self.log("INFO", f"硬件下载流程完成，耗时 {dt:.2f}s。")

    def reset_and_run(self, hw_rst: bool = False) -> None:
        self._check_connected()
        if self.status.is_sim:
            self.log("INFO", "[SIM] 已发送复位运行指令。")
            return
        assert self.client is not None
        self.client.reset_and_run(hw_rst=hw_rst)
        self.log("INFO", "目标芯片已复位并开始运行。")

    def read_option_bytes(self, base_addr: int, length: int) -> bytes:
        self._check_connected()
        if self.status.is_sim:
            if len(self._sim_ob) < length:
                self._sim_ob.extend([0xFF] * (length - len(self._sim_ob)))
            self.log("INFO", f"[SIM] 读取选项字节 @ 0x{base_addr:08X} ({length} B)")
            return bytes(self._sim_ob[:length])
        assert self.client is not None
        data = self.client.read_memory(base_addr, length)
        self.log("INFO", f"读取选项字节 @ 0x{base_addr:08X} ({length} B)")
        return data

    def write_option_bytes_sim(self, data: bytes) -> None:
        self._sim_ob = bytearray(data)
        self.log("INFO", f"[SIM] 已写入选项字节 ({len(data)} B)")
