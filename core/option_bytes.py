# -*- coding: utf-8 -*-
"""Option Bytes open JSON schema loader and sample MCU schemas."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from core.config import DATA_DIR, IS_FROZEN, USER_DATA_DIR

OB_DIR = DATA_DIR / "option_bytes"
USER_OB_DIR = USER_DATA_DIR / "option_bytes"


@dataclass
class OptionField:
    name: str
    label: str
    byte_offset: int
    bit_offset: int
    bit_width: int
    description: str = ""
    choices: List[Dict[str, str]] = field(default_factory=list)  # [{"value": "0xAA", "label": "Level 0"}]


@dataclass
class OptionSchema:
    name: str
    base_address: int
    length: int
    default_bytes: List[int]
    fields: List[OptionField] = field(default_factory=list)
    notes: str = ""


SAMPLE_SCHEMAS: Dict[str, dict] = {
    "STM32F103_OB.json": {
        "name": "STM32F103 Option Bytes",
        "base_address": "0x1FFFF800",
        "length": 16,
        "default_bytes": [
            0xA5, 0x5A, 0xFF, 0x00, 0xFF, 0x00, 0xFF, 0x00,
            0xFF, 0x00, 0xFF, 0x00, 0xFF, 0x00, 0xFF, 0x00,
        ],
        "notes": "标准 STM32F103 选项字节（含 RDP / USER / Data0 / Data1 / WRP0..3 及其反码）。",
        "fields": [
            {
                "name": "RDP",
                "label": "读保护 (RDP)",
                "byte_offset": 0,
                "bit_offset": 0,
                "bit_width": 8,
                "description": "0xA5 表示解除读保护，其他值表示启用读保护。",
                "choices": [
                    {"value": "0xA5", "label": "0xA5 - Level 0 (未保护)"},
                    {"value": "0x00", "label": "0x00 - Level 1 (读保护)"},
                ],
            },
            {
                "name": "WDG_SW",
                "label": "独立看门狗模式 (WDG_SW)",
                "byte_offset": 2,
                "bit_offset": 0,
                "bit_width": 1,
                "description": "1=软件看门狗，0=硬件看门狗。",
                "choices": [
                    {"value": "1", "label": "1 - 软件看门狗"},
                    {"value": "0", "label": "0 - 硬件看门狗"},
                ],
            },
            {
                "name": "nRST_STOP",
                "label": "Stop 模式复位 (nRST_STOP)",
                "byte_offset": 2,
                "bit_offset": 1,
                "bit_width": 1,
                "choices": [
                    {"value": "1", "label": "1 - 进入 Stop 不复位"},
                    {"value": "0", "label": "0 - 进入 Stop 产生复位"},
                ],
            },
            {
                "name": "nRST_STDBY",
                "label": "Standby 模式复位 (nRST_STDBY)",
                "byte_offset": 2,
                "bit_offset": 2,
                "bit_width": 1,
                "choices": [
                    {"value": "1", "label": "1 - 进入 Standby 不复位"},
                    {"value": "0", "label": "0 - 进入 Standby 产生复位"},
                ],
            },
            {
                "name": "Data0",
                "label": "用户数据 Data0",
                "byte_offset": 4,
                "bit_offset": 0,
                "bit_width": 8,
                "choices": [],
            },
            {
                "name": "Data1",
                "label": "用户数据 Data1",
                "byte_offset": 6,
                "bit_offset": 0,
                "bit_width": 8,
                "choices": [],
            },
        ],
    },
    "PY32F0xx_OB.json": {
        "name": "PY32F0xx Option Bytes (Open Schema)",
        "base_address": "0x1FFF0E80",
        "length": 16,
        "default_bytes": [
            0xAA, 0xBE, 0x55, 0x41, 0xFF, 0x00, 0x00, 0xFF,
            0xFF, 0xFF, 0x00, 0x00, 0xFF, 0xFF, 0x00, 0x00,
        ],
        "notes": "PY32F0xx 通用选项字节参考模板，请结合芯片手册核对具体位域。",
        "fields": [
            {
                "name": "RDP",
                "label": "读保护 (RDP)",
                "byte_offset": 0,
                "bit_offset": 0,
                "bit_width": 8,
                "choices": [
                    {"value": "0xAA", "label": "0xAA - Level 0 (未保护)"},
                    {"value": "0x55", "label": "0x55 - Level 1 (读保护)"},
                ],
            },
            {
                "name": "BOR_EN",
                "label": "欠压复位使能 (BOR_EN)",
                "byte_offset": 1,
                "bit_offset": 0,
                "bit_width": 1,
                "choices": [
                    {"value": "0", "label": "0 - 关闭 BOR"},
                    {"value": "1", "label": "1 - 开启 BOR"},
                ],
            },
            {
                "name": "BOR_LEV",
                "label": "BOR 阈值档位",
                "byte_offset": 1,
                "bit_offset": 1,
                "bit_width": 3,
                "choices": [
                    {"value": "0", "label": "0 - 1.7V/1.8V"},
                    {"value": "1", "label": "1 - 1.9V/2.0V"},
                    {"value": "2", "label": "2 - 2.1V/2.2V"},
                    {"value": "3", "label": "3 - 2.3V/2.4V"},
                    {"value": "4", "label": "4 - 2.5V/2.6V"},
                    {"value": "5", "label": "5 - 2.7V/2.8V"},
                    {"value": "6", "label": "6 - 2.9V/3.0V"},
                    {"value": "7", "label": "7 - 3.1V/3.2V"},
                ],
            },
            {
                "name": "IWDG_SW",
                "label": "IWDG 软件/硬件",
                "byte_offset": 1,
                "bit_offset": 4,
                "bit_width": 1,
                "choices": [
                    {"value": "1", "label": "1 - 软件看门狗"},
                    {"value": "0", "label": "0 - 硬件看门狗"},
                ],
            },
        ],
    },
    "GD32F103_OB.json": {
        "name": "GD32F103 Option Bytes",
        "base_address": "0x1FFFF800",
        "length": 16,
        "default_bytes": [
            0xA5, 0x5A, 0xFF, 0x00, 0xFF, 0x00, 0xFF, 0x00,
            0xFF, 0x00, 0xFF, 0x00, 0xFF, 0x00, 0xFF, 0x00,
        ],
        "notes": "GD32F103 FMC_OB 选项字节参考模板。",
        "fields": [
            {
                "name": "SPC",
                "label": "安全保护 (SPC)",
                "byte_offset": 0,
                "bit_offset": 0,
                "bit_width": 8,
                "choices": [
                    {"value": "0xA5", "label": "0xA5 - 无保护"},
                    {"value": "0x00", "label": "0x00 - 启用保护"},
                ],
            },
            {
                "name": "nWDG_HW",
                "label": "看门狗模式 (nWDG_HW)",
                "byte_offset": 2,
                "bit_offset": 0,
                "bit_width": 1,
                "choices": [
                    {"value": "1", "label": "1 - 软件看门狗"},
                    {"value": "0", "label": "0 - 硬件看门狗"},
                ],
            },
        ],
    },
}


def ensure_sample_schemas() -> None:
    if IS_FROZEN and OB_DIR.exists():
        # Bundled schemas inside PyInstaller _MEIPASS are read-only
        return
    try:
        OB_DIR.mkdir(parents=True, exist_ok=True)
        for fname, obj in SAMPLE_SCHEMAS.items():
            p = OB_DIR / fname
            if not p.exists():
                p.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def list_schemas() -> List[Path]:
    ensure_sample_schemas()
    found: Dict[str, Path] = {}
    if OB_DIR.exists():
        for p in sorted(OB_DIR.glob("*.json")):
            found[p.name] = p
    if USER_OB_DIR != OB_DIR and USER_OB_DIR.exists():
        for p in sorted(USER_OB_DIR.glob("*.json")):
            found[p.name] = p
    return [found[k] for k in sorted(found.keys())]


def load_schema(path: str | Path) -> OptionSchema:
    p = Path(path)
    obj = json.loads(p.read_text(encoding="utf-8"))
    base_raw = obj.get("base_address", "0x1FFFF800")
    base = int(base_raw, 16) if isinstance(base_raw, str) else int(base_raw)
    fields: List[OptionField] = []
    for f in obj.get("fields", []):
        fields.append(
            OptionField(
                name=f["name"],
                label=f.get("label", f["name"]),
                byte_offset=int(f["byte_offset"]),
                bit_offset=int(f.get("bit_offset", 0)),
                bit_width=int(f.get("bit_width", 8)),
                description=f.get("description", ""),
                choices=f.get("choices", []),
            )
        )
    return OptionSchema(
        name=obj.get("name", p.stem),
        base_address=base,
        length=int(obj.get("length", 16)),
        default_bytes=[int(b) & 0xFF for b in obj.get("default_bytes", [0xFF] * 16)],
        fields=fields,
        notes=obj.get("notes", ""),
    )


def get_field_value(raw: bytes | bytearray, fld: OptionField) -> int:
    if fld.byte_offset >= len(raw):
        return 0
    mask = (1 << fld.bit_width) - 1
    return (raw[fld.byte_offset] >> fld.bit_offset) & mask


def set_field_value(raw: bytearray, fld: OptionField, value: int) -> None:
    if fld.byte_offset >= len(raw):
        return
    mask = ((1 << fld.bit_width) - 1) << fld.bit_offset
    raw[fld.byte_offset] = (raw[fld.byte_offset] & (~mask & 0xFF)) | ((value << fld.bit_offset) & mask)
