# -*- coding: utf-8 -*-
"""Configuration persistence (INI) and i18n strings for OpenDAPLinkHost."""

from __future__ import annotations

import configparser
import sys
from pathlib import Path
from typing import Any, Dict, List

APP_NAME = "OpenDAPLinkHost"
APP_VERSION = "1.0.0"

IS_FROZEN = bool(getattr(sys, "frozen", False))
# APP_DIR: writable folder next to the EXE (or project root when running from source)
APP_DIR = Path(sys.executable).resolve().parent if IS_FROZEN else Path(__file__).resolve().parent.parent
# RESOURCE_DIR: read-only bundle folder (sys._MEIPASS when PyInstaller --onefile)
RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))

ROOT_DIR = APP_DIR
CONFIG_PATH = APP_DIR / "open_daplink_host.ini"
LOG_DIR = APP_DIR / "logs"
USER_DATA_DIR = APP_DIR / "data"
USER_FLM_DIR = APP_DIR / "flm"

DATA_DIR = RESOURCE_DIR / "data"
FLM_DIR = DATA_DIR / "flm"
ICON_DIR = DATA_DIR / "icons"
ICON_ICO_PATH = ICON_DIR / "app_icon.ico"
ICON_PNG_PATH = ICON_DIR / "app_icon.png"

DEFAULTS: Dict[str, Any] = {
    "language": "chinese",
    "darkTheme": False,
    "toolBar": True,
    "toolBarArea": 4,  # TopToolBarArea
    "chipManufacturer": "STM32 (意法半导体)",
    "chipSeries": "STM32F1 Series",
    "chipModel": "STM32F103C8T6",
    "customFlmPath": "",
    "algoId": 0,
    "showAllAlgos": False,
    "lastDevice": "",
    "swjType": 1,  # 1=SWD, 0=JTAG
    "progSpeed": 3,  # index into SPEED_PRESETS
    "connType": 1,  # 0=Normal, 1=Under Reset, 2=Power-on Reset, 3=Pre-reset
    "resetType": 0,  # 0=Auto, 1=SYSRESETREQ, 2=VECTRESET, 3=Hardware nRST
    "connectRetry": 5,
    "powerOnResetUpDelay": 50,
    "powerOffResetUpDelay": 100,
    "powerOnResetDownDelay": 500,
    "powerOffResetDownDelay": 500,
    "eraseType": 1,  # 0=None, 1=Full Chip, 2=Sectors
    "isProgram": True,
    "isVerify": True,
    "isSecure": False,
    "isUnsecure": False,
    "isResetAndRun": True,
    "binBaseAddress": "0x08000000",
    "lastOpenPath": "",
    "lastSavePath": "",
    "mergeFwLastOpenPath": "",
    "mergeFwLastSavePath": "",
    "windowWidth": 1380,
    "windowHeight": 860,
    "commonlyChips": [
        "STM32 (意法半导体)/STM32F1 Series/STM32F103C8T6",
        "PY32 (普冉半导体)/PY32F0 Series/PY32F002Bx5",
        "HK32 (航顺半导体)/HK32F030xMxx Series/HK32F0301Mx4xxC",
        "GD32 (兆易创新)/GD32F30x Series/GD32F303CCT6",
        "CH32 (南京沁恒)/CH32F2 Series/CH32F207VC",
        "MM32 (灵动微)/MM32F0 Series/MM32F0020B",
        "HC32 (小华半导体)/HC32F4xx Series/HC32F460xC",
        "ACM32 (航芯)/ACM32G103 Series/ACM32G103CCT6",
    ],
}

SPEED_PRESETS = [
    ("100 kHz", 100_000),
    ("500 kHz", 500_000),
    ("1 MHz", 1_000_000),
    ("2 MHz", 2_000_000),
    ("4 MHz", 4_000_000),
    ("5 MHz", 5_000_000),
    ("10 MHz", 10_000_000),
    ("20 MHz", 20_000_000),
]


class AppConfig:
    """INI-backed application configuration."""

    def __init__(self, path: Path = CONFIG_PATH) -> None:
        self.path = path
        self.data: Dict[str, Any] = dict(DEFAULTS)
        self.data["commonlyChips"] = list(DEFAULTS["commonlyChips"])
        self.load()

    def load(self) -> None:
        if not self.path.exists():
            return
        parser = configparser.ConfigParser(interpolation=None)
        parser.optionxform = str  # preserve case
        try:
            parser.read(self.path, encoding="utf-8")
        except Exception:
            return
        if "General" not in parser:
            return
        sec = parser["General"]
        for key, default in DEFAULTS.items():
            if key not in sec:
                continue
            raw = sec[key]
            try:
                if isinstance(default, bool):
                    self.data[key] = raw.strip().lower() in ("true", "1", "yes", "on")
                elif isinstance(default, int):
                    self.data[key] = int(raw.strip())
                elif isinstance(default, list):
                    items = [x.strip() for x in raw.split(",") if x.strip()]
                    self.data[key] = items
                else:
                    self.data[key] = raw
            except Exception:
                self.data[key] = default

    def save(self) -> None:
        parser = configparser.ConfigParser(interpolation=None)
        parser.optionxform = str
        parser["General"] = {}
        sec = parser["General"]
        for key, value in self.data.items():
            if isinstance(value, bool):
                sec[key] = "true" if value else "false"
            elif isinstance(value, list):
                sec[key] = ", ".join(str(v) for v in value)
            else:
                sec[key] = str(value)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("w", encoding="utf-8") as fh:
            parser.write(fh)

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self.data[key] = value


_STRINGS: Dict[str, Dict[str, str]] = {
    "chinese": {
        "window_title": "OpenDAPLinkHost — 开源 CMSIS-DAP 烧录调试上位机",
        "menu_file": "文件(&F)",
        "menu_device": "设备(&D)",
        "menu_tools": "工具(&T)",
        "menu_view": "视图(&V)",
        "menu_help": "帮助(&H)",
        "act_open_fw": "打开固件",
        "act_save_read": "保存回读",
        "act_load_flm": "加载 FLM",
        "act_merge_fw": "固件合并",
        "act_option_bytes": "选项字节",
        "act_settings": "时序与高级设置",
        "act_refresh": "刷新设备",
        "act_connect": "连接",
        "act_disconnect": "断开",
        "act_download": "下载",
        "act_erase": "全片擦除",
        "act_blank": "查空",
        "act_read": "回读芯片",
        "act_verify": "校验",
        "act_reset_run": "复位运行",
        "act_stop": "停止",
        "act_dark_theme": "深色主题",
        "act_toolbar": "显示工具栏",
        "act_lang_zh": "中文",
        "act_lang_en": "English",
        "act_about": "关于",
        "grp_favorites": "常用芯片",
        "grp_chip_sel": "芯片型号选择",
        "grp_chip_info": "芯片与算法信息",
        "grp_probe": "调试器 / 连接配置",
        "grp_firmware": "固件文件",
        "grp_options": "下载选项",
        "grp_actions": "烧录操作",
        "lbl_mfg": "厂商",
        "lbl_series": "系列",
        "lbl_model": "型号",
        "lbl_algo": "算法",
        "lbl_probe": "设备",
        "lbl_swj": "协议",
        "lbl_speed": "速率",
        "lbl_conn": "连接",
        "lbl_reset": "复位",
        "lbl_erase": "擦除方式",
        "lbl_bin_addr": "BIN 基址",
        "chk_program": "编程 (Program)",
        "chk_verify": "校验 (Verify)",
        "chk_secure": "读保护 (Secure)",
        "chk_unsecure": "解除保护 (Unsecure)",
        "chk_reset_run": "下载后复位运行",
        "erase_none": "不擦除",
        "erase_chip": "全片擦除",
        "erase_sector": "按扇区擦除",
        "conn_normal": "Normal (常规)",
        "conn_under_reset": "Under Reset (复位下连接)",
        "conn_por": "Power-on Reset (上电复位)",
        "conn_pre_reset": "Pre-reset (预复位)",
        "rst_auto": "自动 (Auto)",
        "rst_sys": "SYSRESETREQ",
        "rst_vect": "VECTRESET",
        "rst_hw": "硬件 nRST",
        "tab_hex": "固件 / 内存视图",
        "tab_ob": "选项字节 (Option Bytes)",
        "tab_flm": "FLM 算法分析",
        "tab_merge": "固件合并",
        "tab_log": "运行日志",
        "btn_add_fav": "收藏",
        "btn_del_fav": "移除",
        "btn_browse": "浏览...",
        "btn_refresh": "刷新",
        "btn_open_flm": "导入 .FLM",
        "ready": "就绪",
        "connected": "已连接",
        "disconnected": "未连接",
        "sim_badge": "模拟模式",
        "hw_badge": "硬件模式",
    },
    "english": {
        "window_title": "OpenDAPLinkHost — Open CMSIS-DAP Programmer",
        "menu_file": "&File",
        "menu_device": "&Device",
        "menu_tools": "&Tools",
        "menu_view": "&View",
        "menu_help": "&Help",
        "act_open_fw": "Open Firmware",
        "act_save_read": "Save Readback",
        "act_load_flm": "Load FLM",
        "act_merge_fw": "Merge Firmware",
        "act_option_bytes": "Option Bytes",
        "act_settings": "Timing & Settings",
        "act_refresh": "Refresh Probes",
        "act_connect": "Connect",
        "act_disconnect": "Disconnect",
        "act_download": "Download",
        "act_erase": "Erase Chip",
        "act_blank": "Blank Check",
        "act_read": "Read Flash",
        "act_verify": "Verify",
        "act_reset_run": "Reset & Run",
        "act_stop": "Stop",
        "act_dark_theme": "Dark Theme",
        "act_toolbar": "Show Toolbar",
        "act_lang_zh": "中文",
        "act_lang_en": "English",
        "act_about": "About",
        "grp_favorites": "Favorites",
        "grp_chip_sel": "Target Selection",
        "grp_chip_info": "Chip & Algorithm Info",
        "grp_probe": "Probe & Connection",
        "grp_firmware": "Firmware File",
        "grp_options": "Program Options",
        "grp_actions": "Actions",
        "lbl_mfg": "Vendor",
        "lbl_series": "Series",
        "lbl_model": "Model",
        "lbl_algo": "Algo",
        "lbl_probe": "Probe",
        "lbl_swj": "SWJ",
        "lbl_speed": "Speed",
        "lbl_conn": "Connect",
        "lbl_reset": "Reset",
        "lbl_erase": "Erase",
        "lbl_bin_addr": "BIN Addr",
        "chk_program": "Program",
        "chk_verify": "Verify",
        "chk_secure": "Secure (RDP)",
        "chk_unsecure": "Unsecure (Unlock)",
        "chk_reset_run": "Reset & Run after Program",
        "erase_none": "None",
        "erase_chip": "Full Chip",
        "erase_sector": "Sectors",
        "conn_normal": "Normal",
        "conn_under_reset": "Under Reset",
        "conn_por": "Power-on Reset",
        "conn_pre_reset": "Pre-reset",
        "rst_auto": "Auto",
        "rst_sys": "SYSRESETREQ",
        "rst_vect": "VECTRESET",
        "rst_hw": "Hardware nRST",
        "tab_hex": "Hex / Memory View",
        "tab_ob": "Option Bytes",
        "tab_flm": "FLM Inspector",
        "tab_merge": "Firmware Merger",
        "tab_log": "Run Log",
        "btn_add_fav": "Pin",
        "btn_del_fav": "Remove",
        "btn_browse": "Browse...",
        "btn_refresh": "Refresh",
        "btn_open_flm": "Load .FLM",
        "ready": "Ready",
        "connected": "Connected",
        "disconnected": "Disconnected",
        "sim_badge": "Simulation",
        "hw_badge": "Hardware",
    },
}


def tr(lang: str, key: str) -> str:
    table = _STRINGS.get(lang, _STRINGS["chinese"])
    return table.get(key, _STRINGS["english"].get(key, key))
