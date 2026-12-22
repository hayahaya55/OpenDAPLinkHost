# -*- coding: utf-8 -*-
"""Dialogs: Timing/Connection Settings and About."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QSpinBox,
    QVBoxLayout,
)

from core.config import APP_NAME, APP_VERSION, ICON_PNG_PATH, AppConfig


class SettingsDialog(QDialog):
    """Configures reset timing delays and connection retry count."""

    def __init__(self, cfg: AppConfig, parent=None) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.setWindowTitle("时序与连接高级设置")
        self.setMinimumWidth(380)
        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.spn_retry = QSpinBox()
        self.spn_retry.setRange(1, 20)
        self.spn_retry.setValue(int(cfg.get("connectRetry", 5)))
        form.addRow("连接重试次数:", self.spn_retry)

        self.spn_por_up = QSpinBox()
        self.spn_por_up.setRange(0, 5000)
        self.spn_por_up.setSuffix(" ms")
        self.spn_por_up.setValue(int(cfg.get("powerOnResetUpDelay", 50)))
        form.addRow("上电复位拉高延时:", self.spn_por_up)

        self.spn_por_dn = QSpinBox()
        self.spn_por_dn.setRange(0, 5000)
        self.spn_por_dn.setSuffix(" ms")
        self.spn_por_dn.setValue(int(cfg.get("powerOnResetDownDelay", 500)))
        form.addRow("上电复位拉低延时:", self.spn_por_dn)

        self.spn_off_up = QSpinBox()
        self.spn_off_up.setRange(0, 5000)
        self.spn_off_up.setSuffix(" ms")
        self.spn_off_up.setValue(int(cfg.get("powerOffResetUpDelay", 100)))
        form.addRow("断电复位拉高延时:", self.spn_off_up)

        self.spn_off_dn = QSpinBox()
        self.spn_off_dn.setRange(0, 5000)
        self.spn_off_dn.setSuffix(" ms")
        self.spn_off_dn.setValue(int(cfg.get("powerOffResetDownDelay", 500)))
        form.addRow("断电复位拉低延时:", self.spn_off_dn)

        self.chk_show_all_algos = QCheckBox(
            "显示辅助/高级算法（OPT / OB / USD / OTP / BootMem / EEPROM / 外置 Flash 等）"
        )
        self.chk_show_all_algos.setChecked(bool(cfg.get("showAllAlgos", False)))

        layout.addLayout(form)
        layout.addWidget(self.chk_show_all_algos)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self._save)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

    def _save(self) -> None:
        self.cfg.set("connectRetry", self.spn_retry.value())
        self.cfg.set("powerOnResetUpDelay", self.spn_por_up.value())
        self.cfg.set("powerOnResetDownDelay", self.spn_por_dn.value())
        self.cfg.set("powerOffResetUpDelay", self.spn_off_up.value())
        self.cfg.set("powerOffResetDownDelay", self.spn_off_dn.value())
        self.cfg.set("showAllAlgos", self.chk_show_all_algos.isChecked())
        self.cfg.save()
        self.accept()


class AboutDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"关于 {APP_NAME}")
        self.setMinimumWidth(420)
        lay = QVBoxLayout(self)
        header = QHBoxLayout()
        header.setSpacing(14)
        if ICON_PNG_PATH.exists():
            pm = QPixmap(str(ICON_PNG_PATH)).scaled(
                64,
                64,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            icon_lbl = QLabel()
            icon_lbl.setPixmap(pm)
            icon_lbl.setFixedSize(64, 64)
            header.addWidget(icon_lbl)
        title_lbl = QLabel(
            f"<h2 style='margin:0;'>{APP_NAME}</h2>"
            f"<p style='margin:2px 0 0 0; color:#64748B;'>v{APP_VERSION} · Open CMSIS-DAP Programmer</p>"
        )
        header.addWidget(title_lbl, 1)
        lay.addLayout(header)
        lbl = QLabel(
            "<p>基于 <b>PySide6 (Qt 6)</b> 与标准 <b>ARM CMSIS-DAP / ADIv5</b> 协议从零编写的开源烧录调试上位机。</p>"
            "<ul>"
            "<li>支持原生 Windows HID CMSIS-DAP v1 直连（免第三方依赖），兼容标准 DAPLink / CMSIS-DAP 探针</li>"
            "<li>内置离线模拟调试器 <code>[SIM]</code>，无硬件时也可完整体验 UI 与烧录/校验/回读流程</li>"
            "<li>内置纯 Python <b>Intel HEX / BIN / ELF32 / CMSIS .FLM</b> 解析器</li>"
            "<li>FLM 算法分析器内置 <b>SRAM 布局与 ramfree 溢出保护</b>（自动降级双缓冲→单缓冲→缩减页缓冲）</li>"
            "<li>支持 Option Bytes JSON Schema 编辑、多固件合并与重叠检测、Diff 对比视图</li>"
            "</ul>"
        )
        lbl.setWordWrap(True)
        lay.addWidget(lbl)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)
