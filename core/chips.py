# -*- coding: utf-8 -*-
"""Open target MCU chip database (extensible via data/chips.json)."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from core.config import DATA_DIR, IS_FROZEN, USER_DATA_DIR

_AUX_FLM_RE = re.compile(
    r"(?:OPT|_OB\b|_OB\.|OTP|USD|BOOTMEM|EEPROM|DATAFLASH|QUAD_?SPI|QSPI|OSPI|OCTO|"
    r"_sde\.|_ecb\.|FMC-NOR|EVAL_FMC|PSRAM|EVAL|DISCO|APS6408L|MTFC4GACAJCN)",
    re.IGNORECASE,
)


def is_auxiliary_flm(rel_path: str) -> bool:
    """Return True for non-main-Flash FLMs (OPT/OB/OTP/USD/BOOTMEM/EEPROM/external)."""
    return bool(_AUX_FLM_RE.search(Path(rel_path).name))


def filter_flm_files(flm_files: List[str], show_all: bool = False) -> List[str]:
    """Filter FLM list to main Flash algorithm(s) by default, keeping at least one entry."""
    if show_all or not flm_files:
        return list(flm_files)
    mains = [f for f in flm_files if not is_auxiliary_flm(f)]
    return mains if mains else [flm_files[0]]


@dataclass
class ChipSpec:
    manufacturer: str
    series: str
    model: str
    core: str
    flash_base: int
    flash_size: int
    page_size: int
    sector_size: int
    ram_base: int
    ram_size: int
    empty_val: int = 0xFF
    ob_schema: str = ""
    algos: List[str] = field(default_factory=lambda: ["Built-in SWD / FLM"])
    flm_files: List[str] = field(default_factory=list)

    @property
    def full_key(self) -> str:
        return f"{self.manufacturer}/{self.series}/{self.model}"


DEFAULT_CHIPS: List[ChipSpec] = [
    # STM32
    ChipSpec("STM32 (意法半导体)", "STM32F1 Series", "STM32F103C8T6", "Cortex-M3",
             0x08000000, 64 * 1024, 1024, 1024, 0x20000000, 20 * 1024,
             ob_schema="STM32F103_OB.json",
             flm_files=["stm32/STM32F10x_128.FLM"]),
    ChipSpec("STM32 (意法半导体)", "STM32F1 Series", "STM32F103RCT6", "Cortex-M3",
             0x08000000, 256 * 1024, 2048, 2048, 0x20000000, 48 * 1024,
             ob_schema="STM32F103_OB.json",
             flm_files=["stm32/STM32F10x_512.FLM"]),
    ChipSpec("STM32 (意法半导体)", "STM32F1 Series", "STM32F103ZET6", "Cortex-M3",
             0x08000000, 512 * 1024, 2048, 2048, 0x20000000, 64 * 1024,
             ob_schema="STM32F103_OB.json",
             flm_files=["stm32/STM32F10x_512.FLM"]),
    ChipSpec("STM32 (意法半导体)", "STM32F0 Series", "STM32F030C8T6", "Cortex-M0",
             0x08000000, 64 * 1024, 1024, 1024, 0x20000000, 8 * 1024,
             flm_files=["stm32/STM32F0xx_64.FLM"]),
    ChipSpec("STM32 (意法半导体)", "STM32F4 Series", "STM32F405RGT6", "Cortex-M4",
             0x08000000, 1024 * 1024, 4096, 16 * 1024, 0x20000000, 128 * 1024,
             flm_files=["stm32/STM32F4xx_1024.FLM"]),
    ChipSpec("STM32 (意法半导体)", "STM32F4 Series", "STM32F407VET6", "Cortex-M4",
             0x08000000, 512 * 1024, 4096, 16 * 1024, 0x20000000, 128 * 1024,
             flm_files=["stm32/STM32F4xx_512.FLM"]),
    ChipSpec("STM32 (意法半导体)", "STM32G0 Series", "STM32G030C8T6", "Cortex-M0+",
             0x08000000, 64 * 1024, 2048, 2048, 0x20000000, 8 * 1024,
             flm_files=["stm32/STM32G0xx_64.FLM"]),
    ChipSpec("STM32 (意法半导体)", "STM32H7 Series", "STM32H743VIT6", "Cortex-M7",
             0x08000000, 2048 * 1024, 4096, 128 * 1024, 0x24000000, 512 * 1024,
             flm_files=["stm32/STM32H7x_2048.FLM"]),
    # Puya
    ChipSpec("PY32 (普冉半导体)", "PY32F0 Series", "PY32F002Bx5", "Cortex-M0+",
             0x08000000, 24 * 1024, 128, 4096, 0x20000000, 3 * 1024,
             ob_schema="PY32F0xx_OB.json",
             flm_files=["py32/PY32F002Bxx_24.FLM", "py32/PY32F002Bxx_OPT.FLM", "py32/PY32F002Bxx_OTP.FLM"]),
    ChipSpec("PY32 (普冉半导体)", "PY32F0 Series", "PY32F003x8", "Cortex-M0+",
             0x08000000, 64 * 1024, 128, 4096, 0x20000000, 8 * 1024,
             ob_schema="PY32F0xx_OB.json",
             flm_files=["py32/PY32F003xx_64.FLM", "py32/PY32F003xx_OPT.FLM"]),
    ChipSpec("PY32 (普冉半导体)", "PY32F0 Series", "PY32F030x8", "Cortex-M0+",
             0x08000000, 64 * 1024, 128, 4096, 0x20000000, 8 * 1024,
             ob_schema="PY32F0xx_OB.json",
             flm_files=["py32/PY32F030xx_64.FLM", "py32/PY32F030xx_OPT.FLM"]),
    ChipSpec("PY32 (普冉半导体)", "PY32F0 Series", "PY32F064xx", "Cortex-M0+",
             0x08000000, 24 * 1024, 128, 4096, 0x20000000, 8 * 1024,
             ob_schema="PY32F0xx_OB.json",
             flm_files=["py32/PY064xx_24.FLM", "py32/PY064xx_OB.FLM", "py32/PY064xx_OTP.FLM"]),
    # GD32
    ChipSpec("GD32 (兆易创新)", "GD32F10x Series", "GD32F103C8T6", "Cortex-M3",
             0x08000000, 64 * 1024, 1024, 1024, 0x20000000, 20 * 1024,
             ob_schema="GD32F103_OB.json",
             flm_files=["gd32/GD32F10x_MD.FLM"]),
    ChipSpec("GD32 (兆易创新)", "GD32F30x Series", "GD32F303CCT6", "Cortex-M4",
             0x08000000, 256 * 1024, 2048, 2048, 0x20000000, 48 * 1024,
             ob_schema="GD32F103_OB.json",
             flm_files=["gd32/GD32F30x_HD.FLM"]),
    ChipSpec("GD32 (兆易创新)", "GD32F4xx Series", "GD32F407VET6", "Cortex-M4",
             0x08000000, 512 * 1024, 4096, 16 * 1024, 0x20000000, 192 * 1024,
             flm_files=["gd32/GD32F4xx_512KB.FLM", "gd32/GD32F4xx_1MB.FLM"]),
    # HK32
    ChipSpec("HK32 (航顺半导体)", "HK32F030xMxx Series", "HK32F0301Mx4xxC", "Cortex-M0",
             0x08000000, 16 * 1024, 128, 128, 0x20000000, 2 * 1024,
             flm_files=["hk32/HK32F0301MxxC_16.FLM", "hk32/HK32F0301MxxC_OPT.FLM"]),
    ChipSpec("HK32 (航顺半导体)", "HK32F005 Series", "HK32F005x6", "Cortex-M0",
             0x08000000, 32 * 1024, 512, 512, 0x20000000, 4 * 1024),
    ChipSpec("HK32 (航顺半导体)", "HK32F103 Series", "HK32F103C8T6", "Cortex-M3",
             0x08000000, 64 * 1024, 1024, 1024, 0x20000000, 20 * 1024,
             flm_files=["hk32/HK32F10x_64.FLM", "hk32/HK32F10x_128.FLM", "hk32/HK32F10x_OPT.FLM"]),
    # WCH CH32
    ChipSpec("CH32 (南京沁恒)", "CH32F2 Series", "CH32F207VC", "Cortex-M3",
             0x08000000, 256 * 1024, 256, 4096, 0x20000000, 64 * 1024,
             flm_files=["ch32/CH32F2xx.FLM", "ch32/CH32F2xx_OPT.FLM"]),
    ChipSpec("CH32 (南京沁恒)", "CH32F1 Series", "CH32F103C8T6", "Cortex-M3",
             0x08000000, 64 * 1024, 128, 1024, 0x20000000, 20 * 1024),
    # MindMotion MM32
    ChipSpec("MM32 (灵动微)", "MM32F0 Series", "MM32F0020B", "Cortex-M0",
             0x08000000, 32 * 1024, 1024, 1024, 0x20000000, 2 * 1024),
    ChipSpec("MM32 (灵动微)", "MM32F3 Series", "MM32F3273G", "Cortex-M3",
             0x08000000, 512 * 1024, 1024, 1024, 0x20000000, 128 * 1024,
             flm_files=["mm32/MM32F3270_512.FLM", "mm32/MM32F3270_256.FLM"]),
    # HC32
    ChipSpec("HC32 (小华半导体)", "HC32F4xx Series", "HC32F460xC", "Cortex-M4",
             0x00000000, 256 * 1024, 512, 8192, 0x1FFF8000, 192 * 1024,
             flm_files=["hc32/HC32F460_256K.FLM", "hc32/HC32F460_512K.FLM", "hc32/HC32F460_otp.FLM"]),
    # ACM32
    ChipSpec("ACM32 (航芯)", "ACM32G103 Series", "ACM32G103CCT6", "Cortex-M33",
             0x00000000, 320 * 1024, 512, 512, 0x20000000, 96 * 1024),
    # AT32
    ChipSpec("AT32 (雅特力)", "AT32F405 Series", "AT32F405RCT7", "Cortex-M4",
             0x08000000, 256 * 1024, 2048, 2048, 0x20000000, 96 * 1024,
             flm_files=["at32/AT32F405_256.FLM", "at32/AT32F405_128.FLM", "at32/AT32F405_USD.FLM", "at32/AT32F405_BOOTMEM_AP.FLM"]),
    ChipSpec("AT32 (雅特力)", "AT32F415 Series", "AT32F415CBT7", "Cortex-M4",
             0x08000000, 128 * 1024, 1024, 1024, 0x20000000, 32 * 1024,
             flm_files=["at32/AT32F415_128.FLM", "at32/AT32F415_64.FLM", "at32/AT32F415_USD.FLM", "at32/AT32F415_BOOTMEM_AP.FLM"]),
    # NXP
    ChipSpec("NXP (恩智浦)", "K60 Series", "MK66FN2M0xxx18", "Cortex-M4",
             0x00000000, 2048 * 1024, 4096, 4096, 0x1FFF0000, 256 * 1024,
             flm_files=["nxp/MK_P2M0.FLM"]),
    # Nordic
    ChipSpec("Nordic", "nRF52 Series", "nRF52832_xxAA", "Cortex-M4",
             0x00000000, 512 * 1024, 4096, 4096, 0x20000000, 64 * 1024,
             flm_files=["nordic/nrf52xxx.flm"]),
    ChipSpec("Nordic", "nRF52 Series", "nRF52840_xxAA", "Cortex-M4",
             0x00000000, 1024 * 1024, 4096, 4096, 0x20000000, 256 * 1024,
             flm_files=["nordic/nrf52xxx.flm"]),
    # Raspberry Pi
    ChipSpec("Raspberry Pi", "RP2040 Series", "RP2040", "Dual Cortex-M0+",
             0x10000000, 2048 * 1024, 256, 4096, 0x20000000, 264 * 1024,
             flm_files=["rp2040/Raspberry_Pi_Pico.FLM"]),
]


class ChipDatabase:
    """Manages hierarchical chip specs with bundled and optional user JSON extension."""

    def __init__(self, json_path: Optional[Path] = None) -> None:
        self.json_path = json_path or (DATA_DIR / "chips.json")
        self.user_json_path = USER_DATA_DIR / "chips.json"
        self.chips: List[ChipSpec] = list(DEFAULT_CHIPS)
        self._load_json(self.json_path, allow_override=True)
        if json_path is None and self.user_json_path != self.json_path:
            self._load_json(self.user_json_path, allow_override=True)
        self._rebuild_index()

    def _rebuild_index(self) -> None:
        self._mfg_order: List[str] = []
        self._series_by_mfg: Dict[str, List[str]] = {}
        self._models_by_key: Dict[Tuple[str, str], List[str]] = {}
        self._by_triple: Dict[Tuple[str, str, str], ChipSpec] = {}
        for c in self.chips:
            if c.manufacturer not in self._series_by_mfg:
                self._mfg_order.append(c.manufacturer)
                self._series_by_mfg[c.manufacturer] = []
            slist = self._series_by_mfg[c.manufacturer]
            ms_key = (c.manufacturer, c.series)
            if ms_key not in self._models_by_key:
                slist.append(c.series)
                self._models_by_key[ms_key] = []
            self._models_by_key[ms_key].append(c.model)
            self._by_triple[(c.manufacturer, c.series, c.model)] = c

    def _load_json(self, path: Path, allow_override: bool = False) -> None:
        if not path.exists():
            return
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            index_by_key = {c.full_key: i for i, c in enumerate(self.chips)}
            for item in raw:
                spec = ChipSpec(**item)
                if spec.full_key in index_by_key:
                    if allow_override:
                        self.chips[index_by_key[spec.full_key]] = spec
                else:
                    index_by_key[spec.full_key] = len(self.chips)
                    self.chips.append(spec)
        except Exception:
            pass

    def save_template_if_missing(self) -> None:
        if IS_FROZEN or self.json_path.exists():
            return
        try:
            self.json_path.parent.mkdir(parents=True, exist_ok=True)
            self.json_path.write_text(
                json.dumps([asdict(c) for c in self.chips], ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass

    def manufacturers(self) -> List[str]:
        return list(self._mfg_order)

    def series(self, manufacturer: str) -> List[str]:
        return list(self._series_by_mfg.get(manufacturer, ()))

    def models(self, manufacturer: str, series: str) -> List[str]:
        return list(self._models_by_key.get((manufacturer, series), ()))

    def find(self, manufacturer: str, series: str, model: str) -> Optional[ChipSpec]:
        return self._by_triple.get((manufacturer, series, model))

    def find_by_key(self, full_key: str) -> Optional[ChipSpec]:
        parts = [p.strip() for p in full_key.split("/")]
        if len(parts) == 3:
            return self._by_triple.get((parts[0], parts[1], parts[2]))
        return None

    def search(self, query: str) -> List[Tuple[str, ChipSpec]]:
        q = query.strip().lower()
        if not q:
            return [(c.full_key, c) for c in self.chips]
        return [
            (c.full_key, c)
            for c in self.chips
            if q in c.model.lower() or q in c.series.lower() or q in c.manufacturer.lower()
        ]
