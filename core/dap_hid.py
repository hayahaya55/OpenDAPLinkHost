# -*- coding: utf-8 -*-
"""Windows native CMSIS-DAP v1 HID transport via ctypes (zero external dependencies).

Implements standard ARM CMSIS-DAP commands and ADIv5 / Cortex-M SWD primitives.
"""

from __future__ import annotations

import ctypes
import sys
import struct
import time
from ctypes import wintypes
from dataclasses import dataclass
from typing import List, Optional, Tuple


# CMSIS-DAP command IDs
ID_DAP_INFO = 0x00
ID_DAP_CONNECT = 0x02
ID_DAP_DISCONNECT = 0x03
ID_DAP_TRANSFER_CONFIG = 0x04
ID_DAP_TRANSFER = 0x05
ID_DAP_TRANSFER_BLOCK = 0x06
ID_DAP_WRITE_ABORT = 0x08
ID_DAP_SWJ_PINS = 0x10
ID_DAP_SWJ_CLOCK = 0x11
ID_DAP_SWJ_SEQUENCE = 0x12

# DAP_Info IDs
INFO_VENDOR = 0x01
INFO_PRODUCT = 0x02
INFO_SERIAL = 0x03
INFO_FW_VER = 0x04
INFO_CAPS = 0xF0
INFO_PACKET_COUNT = 0xFE
INFO_PACKET_SIZE = 0xFF

# DAP transfer request bits
DAP_AP = 1 << 0
DAP_DP = 0 << 0
DAP_READ = 1 << 1
DAP_WRITE = 0 << 1

# Cortex-M debug registers
REG_CPUID = 0xE000ED00
REG_AIRCR = 0xE000ED0C
REG_DHCSR = 0xE000EDF0
REG_DCRSR = 0xE000EDF4
REG_DCRDR = 0xE000EDF8
REG_DEMCR = 0xE000EDFC

DHCSR_DBGKEY = 0xA05F0000
DHCSR_C_DEBUGEN = 1 << 0
DHCSR_C_HALT = 1 << 1
DHCSR_C_STEP = 1 << 2
DHCSR_S_HALT = 1 << 17
DHCSR_S_RESET_ST = 1 << 25


@dataclass
class ProbeInfo:
    id: str
    name: str
    backend: str  # "hid", "pyocd", "sim"
    path: str = ""
    vid: int = 0
    pid: int = 0
    vendor: str = ""
    product: str = ""
    serial: str = ""
    fw_version: str = ""
    is_sim: bool = False


class DapError(RuntimeError):
    """Raised when CMSIS-DAP communication fails."""


# ---------------------------------------------------------------------------
# Windows SetupAPI / HID enumeration and overlapped-free Read/WriteFile
# ---------------------------------------------------------------------------

if sys.platform == "win32":
    setupapi = ctypes.WinDLL("setupapi", use_last_error=True)
    hid_dll = ctypes.WinDLL("hid", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    DIGCF_PRESENT = 0x00000002
    DIGCF_DEVICEINTERFACE = 0x00000010
    GENERIC_READ = 0x80000000
    GENERIC_WRITE = 0x40000000
    FILE_SHARE_READ = 0x00000001
    FILE_SHARE_WRITE = 0x00000002
    OPEN_EXISTING = 3
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    class SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("InterfaceClassGuid", GUID),
            ("Flags", wintypes.DWORD),
            ("Reserved", ctypes.POINTER(ctypes.c_ulong)),
        ]

    class HIDD_ATTRIBUTES(ctypes.Structure):
        _fields_ = [
            ("Size", wintypes.ULONG),
            ("VendorID", wintypes.USHORT),
            ("ProductID", wintypes.USHORT),
            ("VersionNumber", wintypes.USHORT),
        ]

    class HIDP_CAPS(ctypes.Structure):
        _fields_ = [
            ("Usage", wintypes.USHORT),
            ("UsagePage", wintypes.USHORT),
            ("InputReportByteLength", wintypes.USHORT),
            ("OutputReportByteLength", wintypes.USHORT),
            ("FeatureReportByteLength", wintypes.USHORT),
            ("Reserved", wintypes.USHORT * 17),
            ("NumberLinkCollectionNodes", wintypes.USHORT),
            ("NumberInputButtonCaps", wintypes.USHORT),
            ("NumberInputValueCaps", wintypes.USHORT),
            ("NumberInputDataIndices", wintypes.USHORT),
            ("NumberOutputButtonCaps", wintypes.USHORT),
            ("NumberOutputValueCaps", wintypes.USHORT),
            ("NumberOutputDataIndices", wintypes.USHORT),
            ("NumberFeatureButtonCaps", wintypes.USHORT),
            ("NumberFeatureValueCaps", wintypes.USHORT),
            ("NumberFeatureDataIndices", wintypes.USHORT),
        ]

    hid_dll.HidD_GetHidGuid.argtypes = [ctypes.POINTER(GUID)]
    hid_dll.HidD_GetAttributes.argtypes = [wintypes.HANDLE, ctypes.POINTER(HIDD_ATTRIBUTES)]
    hid_dll.HidD_GetAttributes.restype = wintypes.BOOLEAN
    hid_dll.HidD_GetProductString.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.ULONG]
    hid_dll.HidD_GetProductString.restype = wintypes.BOOLEAN
    hid_dll.HidD_GetManufacturerString.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.ULONG]
    hid_dll.HidD_GetManufacturerString.restype = wintypes.BOOLEAN
    hid_dll.HidD_GetSerialNumberString.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.ULONG]
    hid_dll.HidD_GetSerialNumberString.restype = wintypes.BOOLEAN
    hid_dll.HidD_GetPreparsedData.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p)]
    hid_dll.HidD_GetPreparsedData.restype = wintypes.BOOLEAN
    hid_dll.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
    hid_dll.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(HIDP_CAPS)]
    hid_dll.HidP_GetCaps.restype = wintypes.LONG

    setupapi.SetupDiGetClassDevsW.argtypes = [ctypes.POINTER(GUID), wintypes.LPCWSTR, wintypes.HWND, wintypes.DWORD]
    setupapi.SetupDiGetClassDevsW.restype = ctypes.c_void_p
    setupapi.SetupDiEnumDeviceInterfaces.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(GUID), wintypes.DWORD, ctypes.POINTER(SP_DEVICE_INTERFACE_DATA)
    ]
    setupapi.SetupDiEnumDeviceInterfaces.restype = wintypes.BOOLEAN
    setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(SP_DEVICE_INTERFACE_DATA), ctypes.c_void_p,
        wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p
    ]
    setupapi.SetupDiGetDeviceInterfaceDetailW.restype = wintypes.BOOLEAN
    setupapi.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]

    kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE
    ]
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.ReadFile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    kernel32.ReadFile.restype = wintypes.BOOLEAN
    kernel32.WriteFile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    kernel32.WriteFile.restype = wintypes.BOOLEAN

    def _get_hid_string(fn, handle) -> str:
        buf = ctypes.create_unicode_buffer(256)
        if fn(handle, buf, ctypes.sizeof(buf)):
            return buf.value.strip()
        return ""

    def enumerate_cmsis_dap_hid() -> List[ProbeInfo]:
        """Enumerate connected CMSIS-DAP v1 HID probes on Windows."""
        found: List[ProbeInfo] = []
        hid_guid = GUID()
        hid_dll.HidD_GetHidGuid(ctypes.byref(hid_guid))
        hdev = setupapi.SetupDiGetClassDevsW(
            ctypes.byref(hid_guid), None, None, DIGCF_PRESENT | DIGCF_DEVICEINTERFACE
        )
        if not hdev or hdev == INVALID_HANDLE_VALUE:
            return found

        try:
            idx = 0
            while True:
                ifdata = SP_DEVICE_INTERFACE_DATA()
                ifdata.cbSize = ctypes.sizeof(SP_DEVICE_INTERFACE_DATA)
                if not setupapi.SetupDiEnumDeviceInterfaces(
                    hdev, None, ctypes.byref(hid_guid), idx, ctypes.byref(ifdata)
                ):
                    break
                idx += 1

                req_len = wintypes.DWORD(0)
                setupapi.SetupDiGetDeviceInterfaceDetailW(
                    hdev, ctypes.byref(ifdata), None, 0, ctypes.byref(req_len), None
                )
                if req_len.value == 0:
                    continue
                detail_buf = ctypes.create_string_buffer(req_len.value)
                # cbSize = 8 on 64-bit Windows, 6 on 32-bit Windows (Unicode)
                cb_size = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
                ctypes.cast(detail_buf, ctypes.POINTER(wintypes.DWORD))[0] = cb_size
                if not setupapi.SetupDiGetDeviceInterfaceDetailW(
                    hdev, ctypes.byref(ifdata), detail_buf, req_len.value, None, None
                ):
                    continue
                path = ctypes.wstring_at(ctypes.addressof(detail_buf) + 4)

                # Open with 0 access first or RW to read strings
                handle = kernel32.CreateFileW(
                    path, GENERIC_READ | GENERIC_WRITE,
                    FILE_SHARE_READ | FILE_SHARE_WRITE, None, OPEN_EXISTING, 0, None
                )
                if handle == INVALID_HANDLE_VALUE:
                    handle = kernel32.CreateFileW(
                        path, 0, FILE_SHARE_READ | FILE_SHARE_WRITE, None, OPEN_EXISTING, 0, None
                    )
                if handle == INVALID_HANDLE_VALUE:
                    continue
                try:
                    attrs = HIDD_ATTRIBUTES()
                    attrs.Size = ctypes.sizeof(HIDD_ATTRIBUTES)
                    if not hid_dll.HidD_GetAttributes(handle, ctypes.byref(attrs)):
                        continue
                    product = _get_hid_string(hid_dll.HidD_GetProductString, handle)
                    vendor = _get_hid_string(hid_dll.HidD_GetManufacturerString, handle)
                    serial = _get_hid_string(hid_dll.HidD_GetSerialNumberString, handle)

                    # Match standard CMSIS-DAP naming convention or known DAPLink VIDs
                    hay = f"{vendor} {product}".lower()
                    is_dap = (
                        "cmsis-dap" in hay
                        or "daplink" in hay
                        or "cmsis dap" in hay
                        or "pyocd" in hay
                        or "wch-link" in hay
                        or "at-link" in hay
                        or (attrs.VendorID == 0x0D28 and attrs.ProductID == 0x0204)
                        or (attrs.VendorID == 0xC251 and attrs.ProductID in (0xF001, 0xF002))
                    )
                    if is_dap:
                        label = product or f"CMSIS-DAP ({attrs.VendorID:04X}:{attrs.ProductID:04X})"
                        if serial:
                            label = f"{label} [{serial}]"
                        found.append(
                            ProbeInfo(
                                id=f"hid:{attrs.VendorID:04X}:{attrs.ProductID:04X}:{serial or idx}",
                                name=label,
                                backend="hid",
                                path=path,
                                vid=attrs.VendorID,
                                pid=attrs.ProductID,
                                vendor=vendor,
                                product=product,
                                serial=serial,
                            )
                        )
                finally:
                    kernel32.CloseHandle(handle)
        finally:
            setupapi.SetupDiDestroyDeviceInfoList(hdev)
        return found
else:
    def enumerate_cmsis_dap_hid() -> List[ProbeInfo]:
        return []


def enumerate_all_probes() -> List[ProbeInfo]:
    """List hardware CMSIS-DAP probes (HID + optional pyOCD) plus simulation probe."""
    probes: List[ProbeInfo] = []
    seen_serials = set()

    # 1) Native Windows HID CMSIS-DAP v1
    try:
        for p in enumerate_cmsis_dap_hid():
            probes.append(p)
            if p.serial:
                seen_serials.add(p.serial)
    except Exception:
        pass

    # 2) Optional pyOCD discovery (supports CMSIS-DAP v2 bulk, ST-Link, J-Link, etc.)
    try:
        from pyocd.core.helpers import ConnectHelper  # type: ignore

        for dev in ConnectHelper.get_all_connected_probes(blocking=False):
            uid = getattr(dev, "unique_id", "")
            if uid and uid in seen_serials:
                continue
            desc = getattr(dev, "description", "pyOCD Probe")
            probes.append(
                ProbeInfo(
                    id=f"pyocd:{uid}",
                    name=f"{desc} [{uid}]" if uid else desc,
                    backend="pyocd",
                    vendor=getattr(dev, "vendor_name", ""),
                    product=getattr(dev, "product_name", ""),
                    serial=uid,
                )
            )
    except Exception:
        pass

    # 3) Always provide an explicit offline simulation probe for UI testing / demos
    probes.append(
        ProbeInfo(
            id="sim:SIM-DAP-0001",
            name="[SIM] Virtual DAPLink (离线模拟调试器)",
            backend="sim",
            vendor="OpenDAPLinkHost",
            product="Virtual CMSIS-DAP v1/v2",
            serial="SIM-DAP-0001",
            fw_version="2.1.0-sim",
            is_sim=True,
        )
    )
    return probes


class CmsisDapHidClient:
    """Direct CMSIS-DAP v1 HID client + ADIv5 SWD + Cortex-M debug helper."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.handle: Optional[int] = None
        self.packet_size = 64
        self.in_report_len = 65
        self.out_report_len = 65
        self.dp_select_cache: Optional[int] = None
        self.csw_cache: Optional[int] = None

    def open(self) -> None:
        if sys.platform != "win32":
            raise DapError("Native HID backend currently supports Windows.")
        h = kernel32.CreateFileW(
            self.path,
            GENERIC_READ | GENERIC_WRITE,
            FILE_SHARE_READ | FILE_SHARE_WRITE,
            None,
            OPEN_EXISTING,
            0,
            None,
        )
        if h == INVALID_HANDLE_VALUE:
            err = ctypes.get_last_error()
            raise DapError(f"Failed to open HID probe (WinError {err}). Ensure no other debugger holds it.")
        self.handle = h
        # Query report lengths
        pp = ctypes.c_void_p()
        if hid_dll.HidD_GetPreparsedData(h, ctypes.byref(pp)):
            try:
                caps = HIDP_CAPS()
                if hid_dll.HidP_GetCaps(pp, ctypes.byref(caps)) == 0x00110000:
                    if caps.OutputReportByteLength:
                        self.out_report_len = caps.OutputReportByteLength
                    if caps.InputReportByteLength:
                        self.in_report_len = caps.InputReportByteLength
                    self.packet_size = max(self.out_report_len - 1, 64)
            finally:
                hid_dll.HidD_FreePreparsedData(pp)

        pkt_sz = self.get_info_u16(INFO_PACKET_SIZE)
        if pkt_sz and pkt_sz >= 32:
            self.packet_size = min(pkt_sz, self.out_report_len - 1)

    def close(self) -> None:
        if self.handle is not None:
            try:
                self.disconnect_dap()
            except Exception:
                pass
            kernel32.CloseHandle(self.handle)
            self.handle = None

    def _exchange(self, payload: bytes) -> bytes:
        if self.handle is None:
            raise DapError("HID probe is not open")
        out_buf = bytearray(self.out_report_len)
        out_buf[0] = 0x00  # Report ID
        take = min(len(payload), self.out_report_len - 1)
        out_buf[1 : 1 + take] = payload[:take]
        written = wintypes.DWORD(0)
        c_out = (ctypes.c_ubyte * len(out_buf)).from_buffer(out_buf)
        if not kernel32.WriteFile(self.handle, c_out, len(out_buf), ctypes.byref(written), None):
            raise DapError(f"HID WriteFile failed (WinError {ctypes.get_last_error()})")

        in_buf = bytearray(self.in_report_len)
        read = wintypes.DWORD(0)
        c_in = (ctypes.c_ubyte * len(in_buf)).from_buffer(in_buf)
        if not kernel32.ReadFile(self.handle, c_in, len(in_buf), ctypes.byref(read), None):
            raise DapError(f"HID ReadFile failed (WinError {ctypes.get_last_error()})")
        return bytes(in_buf[1 : read.value]) if read.value > 1 else bytes(in_buf)

    def get_info_str(self, info_id: int) -> str:
        resp = self._exchange(bytes([ID_DAP_INFO, info_id]))
        if len(resp) < 2 or resp[0] != ID_DAP_INFO:
            return ""
        n = resp[1]
        if n == 0:
            return ""
        return resp[2 : 2 + n].rstrip(b"\x00").decode("utf-8", errors="replace")

    def get_info_u16(self, info_id: int) -> int:
        resp = self._exchange(bytes([ID_DAP_INFO, info_id]))
        if len(resp) < 4 or resp[0] != ID_DAP_INFO or resp[1] < 2:
            return 0
        return struct.unpack_from("<H", resp, 2)[0]

    def get_info_u8(self, info_id: int) -> int:
        resp = self._exchange(bytes([ID_DAP_INFO, info_id]))
        if len(resp) < 3 or resp[0] != ID_DAP_INFO or resp[1] < 1:
            return 0
        return resp[2]

    def connect_dap(self, port: int = 1) -> int:
        resp = self._exchange(bytes([ID_DAP_CONNECT, port]))
        if len(resp) < 2 or resp[0] != ID_DAP_CONNECT or resp[1] == 0:
            raise DapError("DAP_Connect failed (no SWD/JTAG port active)")
        return resp[1]

    def disconnect_dap(self) -> None:
        self._exchange(bytes([ID_DAP_DISCONNECT]))

    def set_swj_clock(self, hz: int) -> None:
        resp = self._exchange(struct.pack("<BI", ID_DAP_SWJ_CLOCK, hz))
        if len(resp) < 2 or resp[1] != 0:
            raise DapError(f"DAP_SWJ_Clock({hz} Hz) rejected")

    def transfer_configure(self, idle_cycles: int = 0, wait_retry: int = 100, match_retry: int = 0) -> None:
        resp = self._exchange(struct.pack("<BBHH", ID_DAP_TRANSFER_CONFIG, idle_cycles, wait_retry, match_retry))
        if len(resp) < 2 or resp[1] != 0:
            raise DapError("DAP_TransferConfigure failed")

    def swj_pins(self, output: int, select: int, wait_us: int = 0) -> int:
        resp = self._exchange(struct.pack("<BBBI", ID_DAP_SWJ_PINS, output, select, wait_us))
        if len(resp) < 2:
            raise DapError("DAP_SWJ_Pins failed")
        return resp[1]

    def swj_sequence(self, bit_count: int, data: bytes) -> None:
        resp = self._exchange(bytes([ID_DAP_SWJ_SEQUENCE, bit_count]) + data)
        if len(resp) < 2 or resp[1] != 0:
            raise DapError("DAP_SWJ_Sequence failed")

    def swd_line_reset_to_swd(self) -> None:
        # JTAG-to-SWD switch sequence (ARM ADIv5)
        self.swj_sequence(56, b"\xFF\xFF\xFF\xFF\xFF\xFF\xFF")
        self.swj_sequence(16, b"\x9E\xE7")
        self.swj_sequence(56, b"\xFF\xFF\xFF\xFF\xFF\xFF\xFF")
        self.swj_sequence(8, b"\x00")
        self.dp_select_cache = None
        self.csw_cache = None

    def transfer(self, req: int, value: int = 0) -> int:
        if req & DAP_READ:
            cmd = bytes([ID_DAP_TRANSFER, 0, 1, req])
        else:
            cmd = struct.pack("<BBBBI", ID_DAP_TRANSFER, 0, 1, req, value & 0xFFFFFFFF)
        resp = self._exchange(cmd)
        if len(resp) < 3 or resp[0] != ID_DAP_TRANSFER:
            raise DapError("DAP_Transfer invalid response")
        ack = resp[2] & 0x07
        if ack != 0x01:  # OK
            raise DapError(f"SWD transfer fault (ACK={ack}, req=0x{req:02X})")
        if req & DAP_READ:
            if len(resp) < 7:
                raise DapError("DAP_Transfer truncated read data")
            return struct.unpack_from("<I", resp, 3)[0]
        return 0

    def dp_read(self, reg: int) -> int:
        return self.transfer(DAP_DP | DAP_READ | (reg & 0x0C))

    def dp_write(self, reg: int, val: int) -> None:
        self.transfer(DAP_DP | DAP_WRITE | (reg & 0x0C), val)

    def _select_ap(self, apsel: int, bank: int) -> None:
        val = ((apsel & 0xFF) << 24) | (bank & 0xF0)
        if self.dp_select_cache != val:
            self.dp_write(0x08, val)
            self.dp_select_cache = val

    def ap_read(self, ap_reg: int, apsel: int = 0) -> int:
        self._select_ap(apsel, ap_reg & 0xF0)
        return self.transfer(DAP_AP | DAP_READ | (ap_reg & 0x0C))

    def ap_write(self, ap_reg: int, val: int, apsel: int = 0) -> None:
        self._select_ap(apsel, ap_reg & 0xF0)
        self.transfer(DAP_AP | DAP_WRITE | (ap_reg & 0x0C), val)

    def init_swd_target(self, clock_hz: int = 2_000_000, under_reset: bool = False) -> Tuple[int, int]:
        """Connect to SWD, power up debug domain, return (DPIDR, CPUID)."""
        self.connect_dap(1)  # SWD
        self.set_swj_clock(clock_hz)
        self.transfer_configure(0, 100, 0)
        if under_reset:
            # Assert nRST (bit 7 = 0)
            self.swj_pins(0x00, 0x80, 1000)
            time.sleep(0.02)
        self.swd_line_reset_to_swd()
        dpidr = self.dp_read(0x00)
        # Clear sticky errors
        self.dp_write(0x00, 0x1E)
        # Power up debug & system domains (CSYSPWRUPREQ | CDBGPWRUPREQ)
        self.dp_write(0x04, 0x50000000)
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline:
            stat = self.dp_read(0x04)
            if (stat & 0xA0000000) == 0xA0000000:
                break
            time.sleep(0.01)
        else:
            raise DapError("Debug domain power-up timeout")

        # Configure MEM-AP CSW: 32-bit, auto-increment single
        self.ap_write(0x00, 0x23000012)
        self.csw_cache = 0x23000012
        cpuid = self.read_mem32(REG_CPUID)
        if under_reset:
            self.halt()
            # Release nRST (bit 7 = 1)
            self.swj_pins(0x80, 0x80, 1000)
            time.sleep(0.02)
        return dpidr, cpuid

    def read_mem32(self, addr: int) -> int:
        self.ap_write(0x04, addr & 0xFFFFFFFF)
        return self.ap_read(0x0C)

    def write_mem32(self, addr: int, val: int) -> None:
        self.ap_write(0x04, addr & 0xFFFFFFFF)
        self.ap_write(0x0C, val & 0xFFFFFFFF)

    def read_memory(self, addr: int, size: int) -> bytes:
        aligned = addr & ~3
        end = (addr + size + 3) & ~3
        words = (end - aligned) // 4
        out = bytearray()
        # Use DAP_TransferBlock when possible (chunk at 1KB boundary for TAR auto-inc safety)
        cur = aligned
        rem = words
        while rem > 0:
            to_boundary = (0x400 - (cur & 0x3FF)) // 4
            max_pkt_words = max((self.packet_size - 8) // 4, 1)
            chunk = min(rem, to_boundary or 1, max_pkt_words)
            self._select_ap(0, 0x00)
            self.ap_write(0x04, cur)
            cmd = struct.pack("<BBHB", ID_DAP_TRANSFER_BLOCK, 0, chunk, DAP_AP | DAP_READ | 0x0C)
            resp = self._exchange(cmd)
            if len(resp) < 4 or resp[0] != ID_DAP_TRANSFER_BLOCK or (resp[3] & 0x07) != 0x01:
                # Fallback to word reads
                for i in range(chunk):
                    w = self.read_mem32(cur + i * 4)
                    out.extend(struct.pack("<I", w))
            else:
                cnt = struct.unpack_from("<H", resp, 1)[0]
                out.extend(resp[4 : 4 + cnt * 4])
            cur += chunk * 4
            rem -= chunk
        start_off = addr - aligned
        return bytes(out[start_off : start_off + size])

    def write_memory(self, addr: int, data: bytes) -> None:
        if len(data) % 4 != 0:
            pad = 4 - (len(data) % 4)
            data = data + (b"\xFF" * pad)
        words = len(data) // 4
        cur = addr
        idx = 0
        while words > 0:
            to_boundary = (0x400 - (cur & 0x3FF)) // 4
            max_pkt_words = max((self.packet_size - 8) // 4, 1)
            chunk = min(words, to_boundary or 1, max_pkt_words)
            self._select_ap(0, 0x00)
            self.ap_write(0x04, cur)
            payload = data[idx * 4 : (idx + chunk) * 4]
            cmd = struct.pack("<BBHB", ID_DAP_TRANSFER_BLOCK, 0, chunk, DAP_AP | DAP_WRITE | 0x0C) + payload
            resp = self._exchange(cmd)
            if len(resp) < 4 or resp[0] != ID_DAP_TRANSFER_BLOCK or (resp[3] & 0x07) != 0x01:
                for i in range(chunk):
                    w = struct.unpack_from("<I", payload, i * 4)[0]
                    self.write_mem32(cur + i * 4, w)
            cur += chunk * 4
            idx += chunk
            words -= chunk

    def halt(self) -> None:
        self.write_mem32(REG_DHCSR, DHCSR_DBGKEY | DHCSR_C_DEBUGEN | DHCSR_C_HALT)
        deadline = time.monotonic() + 0.5
        while time.monotonic() < deadline:
            if self.read_mem32(REG_DHCSR) & DHCSR_S_HALT:
                return
            time.sleep(0.005)

    def resume(self) -> None:
        self.write_mem32(REG_DHCSR, DHCSR_DBGKEY | DHCSR_C_DEBUGEN)

    def reset_and_run(self, hw_rst: bool = False) -> None:
        if hw_rst:
            self.swj_pins(0x00, 0x80, 1000)
            time.sleep(0.05)
            self.swj_pins(0x80, 0x80, 1000)
        else:
            self.write_mem32(REG_AIRCR, 0x05FA0004)  # SYSRESETREQ
        time.sleep(0.02)

    def write_core_reg(self, reg_idx: int, value: int) -> None:
        self.write_mem32(REG_DCRDR, value & 0xFFFFFFFF)
        self.write_mem32(REG_DCRSR, (1 << 16) | (reg_idx & 0x1F))
        deadline = time.monotonic() + 0.2
        while time.monotonic() < deadline:
            if self.read_mem32(REG_DHCSR) & (1 << 16):  # S_REGRDY
                return

    def read_core_reg(self, reg_idx: int) -> int:
        self.write_mem32(REG_DCRSR, reg_idx & 0x1F)
        deadline = time.monotonic() + 0.2
        while time.monotonic() < deadline:
            if self.read_mem32(REG_DHCSR) & (1 << 16):
                return self.read_mem32(REG_DCRDR)
        raise DapError(f"Timeout reading core register r{reg_idx}")

    def run_flm_function(
        self,
        func_addr: int,
        static_base: int,
        stack_ptr: int,
        bkpt_addr: int,
        r0: int = 0,
        r1: int = 0,
        r2: int = 0,
        r3: int = 0,
        timeout_s: float = 10.0,
    ) -> int:
        self.halt()
        self.write_core_reg(0, r0)
        self.write_core_reg(1, r1)
        self.write_core_reg(2, r2)
        self.write_core_reg(3, r3)
        self.write_core_reg(9, static_base)
        self.write_core_reg(13, stack_ptr)        # SP
        self.write_core_reg(14, bkpt_addr | 1)    # LR -> BKPT trampoline
        self.write_core_reg(15, func_addr | 1)    # PC -> Thumb entry
        self.write_core_reg(16, 0x01000000)       # xPSR (Thumb bit set)
        self.resume()
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self.read_mem32(REG_DHCSR) & DHCSR_S_HALT:
                return self.read_core_reg(0)
            time.sleep(0.005)
        self.halt()
        raise DapError(f"FLM function at 0x{func_addr:08X} timed out after {timeout_s:.1f}s")
