# -*- coding: utf-8 -*-
"""Fast paginated Hex + ASCII viewer with Firmware vs Readback diff highlighting."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

BYTES_PER_ROW = 16
ROWS_PER_PAGE = 64  # 1 KB per page -> crisp, zero-lag rendering


class HexViewWidget(QWidget):
    """Displays firmware buffer, chip readback buffer, or diff view."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._fw_base = 0x08000000
        self._fw_data = b""
        self._rd_base = 0x08000000
        self._rd_data = b""
        self._page = 0
        self._dark = False
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        bar1 = QHBoxLayout()
        bar1.setSpacing(6)
        bar1.addWidget(QLabel("数据源:"))
        self.cmb_source = QComboBox()
        self.cmb_source.addItems(["固件缓冲区 (Firmware)", "芯片回读 (Readback)", "对比差异 (Diff)"])
        self.cmb_source.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_source.setMinimumContentsLength(10)
        self.cmb_source.currentIndexChanged.connect(self._reset_and_refresh)
        bar1.addWidget(self.cmb_source, 1)

        bar1.addStretch(1)
        self.btn_prev = QPushButton("◀ 上一页")
        self.btn_prev.clicked.connect(self._prev_page)
        bar1.addWidget(self.btn_prev)
        self.lbl_page = QLabel("0 / 0")
        self.lbl_page.setMinimumWidth(72)
        self.lbl_page.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bar1.addWidget(self.lbl_page)
        self.btn_next = QPushButton("下一页 ▶")
        self.btn_next.clicked.connect(self._next_page)
        bar1.addWidget(self.btn_next)
        root.addLayout(bar1)

        bar2 = QHBoxLayout()
        bar2.setSpacing(6)
        bar2.addWidget(QLabel("跳转地址:"))
        self.edt_jump = QLineEdit()
        self.edt_jump.setPlaceholderText("0x08000000")
        self.edt_jump.setMaximumWidth(130)
        self.edt_jump.returnPressed.connect(self._on_jump)
        bar2.addWidget(self.edt_jump, 1)
        btn_jump = QPushButton("跳转")
        btn_jump.clicked.connect(self._on_jump)
        bar2.addWidget(btn_jump)

        bar2.addSpacing(8)
        bar2.addWidget(QLabel("搜索 HEX:"))
        self.edt_search = QLineEdit()
        self.edt_search.setPlaceholderText("AA 55 00")
        self.edt_search.setMaximumWidth(140)
        self.edt_search.returnPressed.connect(self._on_search)
        bar2.addWidget(self.edt_search, 1)
        btn_search = QPushButton("查找")
        btn_search.clicked.connect(self._on_search)
        bar2.addWidget(btn_search)
        bar2.addStretch(1)
        root.addLayout(bar2)

        self.table = QTableWidget(0, 18)
        headers = ["Address"] + [f"{i:02X}" for i in range(16)] + ["ASCII"]
        self.table.setHorizontalHeaderLabels(headers)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        mono = QFont("Consolas", 9)
        mono.setStyleHint(QFont.StyleHint.Monospace)
        self.table.setFont(mono)
        self.table.setColumnWidth(0, 96)
        for c in range(1, 17):
            self.table.setColumnWidth(c, 34)
        self.table.setColumnWidth(17, 150)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().setDefaultSectionSize(20)
        root.addWidget(self.table, 1)

        self.lbl_summary = QLabel("当前无数据。可拖入或打开 .hex / .bin / .elf 固件，或执行「回读芯片」。")
        self.lbl_summary.setWordWrap(True)
        root.addWidget(self.lbl_summary)

    def set_theme(self, dark: bool) -> None:
        self._dark = dark
        self.refresh()

    def set_firmware(self, base: int, data: bytes) -> None:
        self._fw_base = base
        self._fw_data = data
        self.cmb_source.setCurrentIndex(0)
        self._page = 0
        self.refresh()

    def set_readback(self, base: int, data: bytes) -> None:
        self._rd_base = base
        self._rd_data = data
        self.cmb_source.setCurrentIndex(1)
        self._page = 0
        self.refresh()

    def _active_buffer(self):
        idx = self.cmb_source.currentIndex()
        if idx == 1:
            return self._rd_base, self._rd_data, False
        if idx == 2:
            return self._fw_base, self._fw_data, True
        return self._fw_base, self._fw_data, False

    def _page_count(self, data_len: int) -> int:
        page_bytes = BYTES_PER_ROW * ROWS_PER_PAGE
        return max((data_len + page_bytes - 1) // page_bytes, 1) if data_len else 0

    def _reset_and_refresh(self) -> None:
        self._page = 0
        self.refresh()

    def _prev_page(self) -> None:
        if self._page > 0:
            self._page -= 1
            self.refresh()

    def _next_page(self) -> None:
        _, data, _ = self._active_buffer()
        total = self._page_count(len(data))
        if self._page + 1 < total:
            self._page += 1
            self.refresh()

    def _on_jump(self) -> None:
        txt = self.edt_jump.text().strip()
        if not txt:
            return
        try:
            addr = int(txt, 16) if txt.lower().startswith("0x") else int(txt, 16)
        except ValueError:
            QMessageBox.warning(self, "地址无效", f"请输入合法的十六进制地址: {txt}")
            return
        base, data, _ = self._active_buffer()
        if not data:
            return
        if addr < base or addr >= base + len(data):
            QMessageBox.information(
                self, "超出范围", f"有效范围: 0x{base:08X} .. 0x{base + len(data) - 1:08X}"
            )
            return
        page_bytes = BYTES_PER_ROW * ROWS_PER_PAGE
        self._page = (addr - base) // page_bytes
        self.refresh()

    def _on_search(self) -> None:
        raw = self.edt_search.text().strip().replace(" ", "")
        if not raw:
            return
        try:
            needle = bytes.fromhex(raw)
        except ValueError:
            QMessageBox.warning(self, "格式错误", "请输入合法的 HEX 字节序列，如: AA 55 00")
            return
        base, data, _ = self._active_buffer()
        if not data:
            return
        page_bytes = BYTES_PER_ROW * ROWS_PER_PAGE
        start_from = (self._page + 1) * page_bytes if self._page > 0 else 0
        pos = data.find(needle, start_from)
        if pos == -1 and start_from > 0:
            pos = data.find(needle, 0)
        if pos == -1:
            QMessageBox.information(self, "未找到", f"未搜索到序列: {needle.hex(' ').upper()}")
            return
        self._page = pos // page_bytes
        self.refresh()
        self.lbl_summary.setText(f"已定位匹配地址: 0x{base + pos:08X}")

    def refresh(self) -> None:
        base, data, is_diff = self._active_buffer()
        total_pages = self._page_count(len(data))
        if total_pages == 0:
            self.table.setRowCount(0)
            self.lbl_page.setText("0 / 0")
            self.btn_prev.setEnabled(False)
            self.btn_next.setEnabled(False)
            self.lbl_summary.setText("当前缓冲区为空。")
            return

        self._page = min(self._page, total_pages - 1)
        page_bytes = BYTES_PER_ROW * ROWS_PER_PAGE
        start = self._page * page_bytes
        end = min(len(data), start + page_bytes)
        slice_data = data[start:end]
        rows = (len(slice_data) + BYTES_PER_ROW - 1) // BYTES_PER_ROW

        diff_bg = QColor("#7F1D1D") if self._dark else QColor("#FEE2E2")
        diff_fg = QColor("#FCA5A5") if self._dark else QColor("#B91C1C")
        ff_fg = QColor("#64748B") if self._dark else QColor("#94A3B8")
        addr_fg = QColor("#60A5FA") if self._dark else QColor("#1D4ED8")

        self.table.setRowCount(rows)
        diff_count = 0
        for r in range(rows):
            row_off = start + r * BYTES_PER_ROW
            row_addr = base + row_off
            addr_item = QTableWidgetItem(f"{row_addr:08X}")
            addr_item.setForeground(addr_fg)
            self.table.setItem(r, 0, addr_item)

            ascii_chars = []
            for c in range(BYTES_PER_ROW):
                idx = r * BYTES_PER_ROW + c
                if idx < len(slice_data):
                    val = slice_data[idx]
                    item = QTableWidgetItem(f"{val:02X}")
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    if is_diff and self._rd_data:
                        rd_idx = (row_addr + c) - self._rd_base
                        if 0 <= rd_idx < len(self._rd_data) and self._rd_data[rd_idx] != val:
                            item.setBackground(diff_bg)
                            item.setForeground(diff_fg)
                            item.setToolTip(f"FW=0x{val:02X}, Chip=0x{self._rd_data[rd_idx]:02X}")
                            diff_count += 1
                    elif val == 0xFF:
                        item.setForeground(ff_fg)
                    self.table.setItem(r, 1 + c, item)
                    ascii_chars.append(chr(val) if 32 <= val <= 126 else ".")
                else:
                    self.table.setItem(r, 1 + c, QTableWidgetItem(""))
            asc_item = QTableWidgetItem("".join(ascii_chars))
            self.table.setItem(r, 17, asc_item)

        self.lbl_page.setText(f"{self._page + 1} / {total_pages}")
        self.btn_prev.setEnabled(self._page > 0)
        self.btn_next.setEnabled(self._page + 1 < total_pages)
        extra = f" | 本页差异字节: {diff_count}" if is_diff else ""
        self.lbl_summary.setText(
            f"基址: 0x{base:08X} | 总长度: {len(data)} B ({len(data)/1024:.2f} KB) | "
            f"显示: 0x{base+start:08X}..0x{base+end-1:08X}{extra}"
        )
