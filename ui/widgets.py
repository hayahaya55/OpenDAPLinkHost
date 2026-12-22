# -*- coding: utf-8 -*-
"""Option Bytes Editor, FLM Algorithm Inspector, and Firmware Merger widgets."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, List, Optional, Tuple

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.chips import ChipSpec
from core.firmware import find_overlaps, load_firmware, merge_firmwares, save_firmware
from core.flm_parser import FlmAlgorithm, RamPlan
from core.option_bytes import (
    OptionSchema,
    get_field_value,
    list_schemas,
    load_schema,
    set_field_value,
)


class MemoryBarWidget(QWidget):
    """Compact horizontal segmented bar for SRAM layout or firmware address map."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._segments: List[Tuple[str, float, str]] = []  # (label, weight, hex_color)
        self.setMinimumHeight(34)

    def set_segments(self, segments: List[Tuple[str, float, str]]) -> None:
        self._segments = segments
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width() - 2
        h = self.height() - 2
        p.fillRect(1, 1, w, h, QColor("#E2E8F0"))
        total = sum(max(s[1], 0.0) for s in self._segments)
        if total <= 0:
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No data")
            return
        x = 1.0
        font = p.font()
        font.setPointSize(8)
        p.setFont(font)
        for label, val, color in self._segments:
            if val <= 0:
                continue
            seg_w = max((val / total) * w, 2.0)
            p.fillRect(int(x), 1, int(seg_w), h, QColor(color))
            if seg_w >= 48:
                p.setPen(QColor("#FFFFFF"))
                p.drawText(int(x) + 3, 1, int(seg_w) - 6, h, Qt.AlignmentFlag.AlignCenter, label)
            x += seg_w
        p.setPen(QColor("#64748B"))
        p.drawRect(1, 1, w, h)


class OptionBytesWidget(QWidget):
    """JSON-schema driven Option Bytes viewer/editor."""

    def __init__(
        self,
        read_cb: Callable[[int, int], Optional[bytes]],
        write_cb: Callable[[bytes], None],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._read_cb = read_cb
        self._write_cb = write_cb
        self._schema: Optional[OptionSchema] = None
        self._raw = bytearray()
        self._controls: List[Tuple[object, object]] = []
        self._build_ui()
        self._load_schema_list()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        top = QHBoxLayout()
        top.addWidget(QLabel("模板 Schema:"))
        self.cmb_schema = QComboBox()
        self.cmb_schema.currentIndexChanged.connect(self._on_schema_changed)
        top.addWidget(self.cmb_schema, 1)

        btn_load = QPushButton("加载 JSON...")
        btn_load.clicked.connect(self._browse_json)
        top.addWidget(btn_load)

        btn_read = QPushButton("读取芯片")
        btn_read.clicked.connect(self._on_read)
        top.addWidget(btn_read)

        btn_write = QPushButton("写入 (模拟/校验)")
        btn_write.setObjectName("primaryBtn")
        btn_write.clicked.connect(self._on_write)
        top.addWidget(btn_write)
        root.addLayout(top)

        self.lbl_notes = QLabel("")
        self.lbl_notes.setWordWrap(True)
        root.addWidget(self.lbl_notes)

        self.grp_fields = QGroupBox("位域配置")
        self.form_fields = QFormLayout(self.grp_fields)
        root.addWidget(self.grp_fields)

        grp_hex = QGroupBox("原始字节预览 (Hex)")
        hv = QVBoxLayout(grp_hex)
        self.tbl_hex = QTableWidget(1, 16)
        self.tbl_hex.setHorizontalHeaderLabels([f"+{i:02X}" for i in range(16)])
        self.tbl_hex.verticalHeader().setVisible(False)
        self.tbl_hex.setFixedHeight(62)
        for c in range(16):
            self.tbl_hex.setColumnWidth(c, 42)
        self.tbl_hex.itemChanged.connect(self._on_hex_edited)
        hv.addWidget(self.tbl_hex)
        root.addWidget(grp_hex)
        root.addStretch(1)

    def _load_schema_list(self) -> None:
        self.cmb_schema.blockSignals(True)
        self.cmb_schema.clear()
        for p in list_schemas():
            self.cmb_schema.addItem(p.name, str(p))
        self.cmb_schema.blockSignals(False)
        if self.cmb_schema.count() > 0:
            self._on_schema_changed(0)

    def select_schema_by_name(self, filename: str) -> None:
        for i in range(self.cmb_schema.count()):
            if self.cmb_schema.itemText(i).lower() == filename.lower():
                self.cmb_schema.setCurrentIndex(i)
                return

    def _browse_json(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "打开 Option Bytes JSON", "", "JSON Files (*.json)")
        if path:
            self.cmb_schema.addItem(Path(path).name, path)
            self.cmb_schema.setCurrentIndex(self.cmb_schema.count() - 1)

    def _on_schema_changed(self, idx: int) -> None:
        path = self.cmb_schema.itemData(idx)
        if not path:
            return
        try:
            self._schema = load_schema(path)
            self._raw = bytearray(self._schema.default_bytes[: self._schema.length])
            while len(self._raw) < self._schema.length:
                self._raw.append(0xFF)
            self.lbl_notes.setText(
                f"基址: 0x{self._schema.base_address:08X} | 长度: {self._schema.length} B | {self._schema.notes}"
            )
            self._rebuild_controls()
            self._refresh_hex()
        except Exception as exc:
            QMessageBox.warning(self, "Schema 解析失败", str(exc))

    def _rebuild_controls(self) -> None:
        while self.form_fields.rowCount() > 0:
            self.form_fields.removeRow(0)
        self._controls.clear()
        if not self._schema:
            return
        for fld in self._schema.fields:
            cur = get_field_value(self._raw, fld)
            if fld.choices:
                cmb = QComboBox()
                sel_idx = 0
                for i, ch in enumerate(fld.choices):
                    val_s = ch["value"]
                    val = int(val_s, 16) if val_s.lower().startswith("0x") else int(val_s)
                    cmb.addItem(ch.get("label", val_s), val)
                    if val == cur:
                        sel_idx = i
                cmb.setCurrentIndex(sel_idx)
                cmb.currentIndexChanged.connect(lambda _, f=fld, w=cmb: self._on_choice_changed(f, w))
                if fld.description:
                    cmb.setToolTip(fld.description)
                self.form_fields.addRow(fld.label, cmb)
                self._controls.append((fld, cmb))
            else:
                edt = QLineEdit(f"0x{cur:02X}")
                edt.setFixedWidth(100)
                edt.editingFinished.connect(lambda f=fld, w=edt: self._on_text_changed(f, w))
                self.form_fields.addRow(fld.label, edt)
                self._controls.append((fld, edt))

    def _on_choice_changed(self, fld, cmb: QComboBox) -> None:
        val = cmb.currentData()
        if val is not None:
            set_field_value(self._raw, fld, int(val))
            self._refresh_hex()

    def _on_text_changed(self, fld, edt: QLineEdit) -> None:
        txt = edt.text().strip()
        try:
            val = int(txt, 16) if txt.lower().startswith("0x") else int(txt)
            set_field_value(self._raw, fld, val)
            self._refresh_hex()
        except ValueError:
            pass

    def _refresh_hex(self) -> None:
        self.tbl_hex.blockSignals(True)
        n = len(self._raw)
        self.tbl_hex.setColumnCount(n)
        self.tbl_hex.setHorizontalHeaderLabels([f"+{i:02X}" for i in range(n)])
        for i in range(n):
            item = QTableWidgetItem(f"{self._raw[i]:02X}")
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.tbl_hex.setItem(0, i, item)
            self.tbl_hex.setColumnWidth(i, 42)
        self.tbl_hex.blockSignals(False)

    def _on_hex_edited(self, item: QTableWidgetItem) -> None:
        col = item.column()
        if col >= len(self._raw):
            return
        try:
            val = int(item.text().strip(), 16) & 0xFF
            self._raw[col] = val
            self._rebuild_controls()
        except ValueError:
            self._refresh_hex()

    def _on_read(self) -> None:
        if not self._schema:
            return
        data = self._read_cb(self._schema.base_address, self._schema.length)
        if data is not None:
            self._raw = bytearray(data[: self._schema.length])
            self._rebuild_controls()
            self._refresh_hex()

    def _on_write(self) -> None:
        if not self._schema:
            return
        self._write_cb(bytes(self._raw))


class FlmInspectorWidget(QWidget):
    """Displays parsed CMSIS .FLM details and SRAM allocation bar with overflow guard."""

    def __init__(self, load_cb: Callable[[], None], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._load_cb = load_cb
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        top = QHBoxLayout()
        self.lbl_path = QLabel("未加载自定义 .FLM 文件（可导入任意 ARM CMSIS-Pack Flash 算法）。")
        top.addWidget(self.lbl_path, 1)
        btn = QPushButton("导入 .FLM 算法...")
        btn.setObjectName("primaryBtn")
        btn.clicked.connect(self._load_cb)
        top.addWidget(btn)
        root.addLayout(top)

        self.grp_ram = QGroupBox("SRAM 内存分配布局 (含溢出保护检测)")
        rv = QVBoxLayout(self.grp_ram)
        self.ram_bar = MemoryBarWidget()
        rv.addWidget(self.ram_bar)
        self.lbl_ram = QLabel("尚未规划。")
        self.lbl_ram.setWordWrap(True)
        rv.addWidget(self.lbl_ram)
        root.addWidget(self.grp_ram)

        mid = QHBoxLayout()
        grp_meta = QGroupBox("FlashDevice 元数据")
        mv = QVBoxLayout(grp_meta)
        self.tbl_meta = QTableWidget(0, 2)
        self.tbl_meta.setHorizontalHeaderLabels(["属性", "数值"])
        self.tbl_meta.horizontalHeader().setStretchLastSection(True)
        self.tbl_meta.verticalHeader().setVisible(False)
        mv.addWidget(self.tbl_meta)
        mid.addWidget(grp_meta, 1)

        grp_sym = QGroupBox("导出符号表 (Symbols)")
        sv = QVBoxLayout(grp_sym)
        self.tbl_sym = QTableWidget(0, 2)
        self.tbl_sym.setHorizontalHeaderLabels(["符号名", "偏移地址"])
        self.tbl_sym.horizontalHeader().setStretchLastSection(True)
        self.tbl_sym.verticalHeader().setVisible(False)
        sv.addWidget(self.tbl_sym)
        mid.addWidget(grp_sym, 1)
        root.addLayout(mid, 1)

        grp_sec = QGroupBox("扇区布局 (Sectors)")
        secv = QVBoxLayout(grp_sec)
        self.tbl_sec = QTableWidget(0, 3)
        self.tbl_sec.setHorizontalHeaderLabels(["索引", "起始偏移", "扇区大小"])
        self.tbl_sec.horizontalHeader().setStretchLastSection(True)
        self.tbl_sec.verticalHeader().setVisible(False)
        self.tbl_sec.setMaximumHeight(130)
        secv.addWidget(self.tbl_sec)
        root.addWidget(grp_sec)

    def show_flm(self, flm: Optional[FlmAlgorithm], chip: ChipSpec) -> None:
        if flm is None:
            self.lbl_path.setText("未加载自定义 .FLM 文件。")
            self.ram_bar.set_segments([])
            self.lbl_ram.setText(f"当前芯片 RAM: 0x{chip.ram_base:08X} ({chip.ram_size} B)")
            self.tbl_meta.setRowCount(0)
            self.tbl_sym.setRowCount(0)
            self.tbl_sec.setRowCount(0)
            return

        d = flm.device
        self.lbl_path.setText(f"当前算法: {flm.path}")
        plan: RamPlan = flm.plan_ram(chip.ram_base, chip.ram_size)
        segs = [
            ("PrgCode", plan.code_size, "#2563EB"),
            ("PrgData", max(plan.data_size, 1), "#7C3AED"),
            (f"Buf×{plan.buffer_count}", plan.buffer_count * plan.buffer_size, "#059669"),
            ("Stack", plan.stack_size, "#D97706"),
        ]
        if plan.ramfree > 0:
            segs.append(("Free", plan.ramfree, "#94A3B8"))
        self.ram_bar.set_segments(segs)
        status_color = "#16A34A" if plan.is_valid else "#DC2626"
        warn = f"<br><b style='color:#DC2626'>{plan.warning}</b>" if plan.warning else ""
        self.lbl_ram.setText(
            f"RAM: 0x{plan.rambase:08X} ({plan.ramsize} B) | Code: {plan.code_size} B | "
            f"Data: {plan.data_size} B | Buffer: {plan.buffer_count}×{plan.buffer_size} B @ "
            f"0x{plan.program_buffer:08X} | Stack: {plan.stack_size} B (SP=0x{plan.stack_pointer:08X}) | "
            f"<b style='color:{status_color}'>ramfree = {plan.ramfree} B</b>{warn}"
        )

        meta_rows = [
            ("DevName", d.dev_name),
            ("Vers", f"{(d.vers >> 8)}.{d.vers & 0xFF}"),
            ("DevType", d.dev_type_name),
            ("DevAddr", f"0x{d.dev_addr:08X}"),
            ("DevSize", f"0x{d.dev_size:08X} ({d.dev_size // 1024} KB)"),
            ("PageSize", f"{d.page_size} B"),
            ("EmptyVal", f"0x{d.empty_val:02X}"),
            ("TimeOutProg", f"{d.time_out_prog} ms"),
            ("TimeOutErase", f"{d.time_out_erase} ms"),
            ("PrgCode Size", f"{len(flm.prg_code)} B"),
            ("PrgData Size", f"{len(flm.prg_data)} B"),
        ]
        self.tbl_meta.setRowCount(len(meta_rows))
        for i, (k, v) in enumerate(meta_rows):
            self.tbl_meta.setItem(i, 0, QTableWidgetItem(k))
            self.tbl_meta.setItem(i, 1, QTableWidgetItem(v))

        key_order = ["Init", "UnInit", "EraseChip", "EraseSector", "BlankCheck", "ProgramPage", "Verify"]
        sym_items = sorted(
            flm.symbols.items(),
            key=lambda kv: (0 if kv[0] in key_order else 1, kv[1]),
        )
        self.tbl_sym.setRowCount(len(sym_items))
        mono = QFont("Consolas", 9)
        for i, (name, addr) in enumerate(sym_items):
            n_item = QTableWidgetItem(name)
            a_item = QTableWidgetItem(f"0x{addr:08X}")
            a_item.setFont(mono)
            if name in key_order:
                n_item.setForeground(QColor("#2563EB"))
            self.tbl_sym.setItem(i, 0, n_item)
            self.tbl_sym.setItem(i, 1, a_item)

        self.tbl_sec.setRowCount(len(d.sectors))
        for i, sec in enumerate(d.sectors):
            self.tbl_sec.setItem(i, 0, QTableWidgetItem(str(i)))
            self.tbl_sec.setItem(i, 1, QTableWidgetItem(f"0x{sec.address:08X}"))
            self.tbl_sec.setItem(i, 2, QTableWidgetItem(f"{sec.size} B"))


class FirmwareMergerWidget(QWidget):
    """Multi-segment firmware merger with overlap check and HEX/BIN export."""

    def __init__(self, on_merged: Callable[[str], None], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._on_merged = on_merged
        self._entries: List[Tuple[str, int, bytes]] = []
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        bar = QHBoxLayout()
        btn_add = QPushButton("添加固件...")
        btn_add.clicked.connect(self._add_file)
        bar.addWidget(btn_add)
        btn_del = QPushButton("移除选中")
        btn_del.clicked.connect(self._remove_selected)
        bar.addWidget(btn_del)
        btn_clr = QPushButton("清空")
        btn_clr.clicked.connect(self._clear)
        bar.addWidget(btn_clr)
        bar.addSpacing(12)
        bar.addWidget(QLabel("空白填充字节:"))
        self.edt_fill = QLineEdit("0xFF")
        self.edt_fill.setFixedWidth(60)
        bar.addWidget(self.edt_fill)
        bar.addStretch(1)
        btn_export = QPushButton("合并并导出 (.hex / .bin)")
        btn_export.setObjectName("primaryBtn")
        btn_export.clicked.connect(self._export)
        bar.addWidget(btn_export)
        root.addLayout(bar)

        self.tbl = QTableWidget(0, 4)
        self.tbl.setHorizontalHeaderLabels(["文件", "起始地址", "大小 (Bytes)", "结束地址"])
        self.tbl.horizontalHeader().setStretchLastSection(True)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setColumnWidth(0, 260)
        self.tbl.setColumnWidth(1, 130)
        self.tbl.setColumnWidth(2, 120)
        self.tbl.itemChanged.connect(self._on_addr_edited)
        root.addWidget(self.tbl, 1)

        self.addr_bar = MemoryBarWidget()
        root.addWidget(self.addr_bar)

        self.lbl_status = QLabel("添加 Bootloader / App / Config 等多个固件文件进行合并。")
        self.lbl_status.setWordWrap(True)
        root.addWidget(self.lbl_status)

    def _add_file(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self, "选择待合并固件", "", "Firmware (*.hex *.bin *.elf *.axf);;All Files (*)"
        )
        for p in paths:
            try:
                img = load_firmware(p, bin_base=0x08000000)
                base, flat = img.to_flat_bytes()
                self._entries.append((Path(p).name, base, flat))
            except Exception as exc:
                QMessageBox.warning(self, "加载失败", f"{p}\n{exc}")
        self._refresh()

    def _remove_selected(self) -> None:
        row = self.tbl.currentRow()
        if 0 <= row < len(self._entries):
            self._entries.pop(row)
            self._refresh()

    def _clear(self) -> None:
        self._entries.clear()
        self._refresh()

    def _on_addr_edited(self, item: QTableWidgetItem) -> None:
        if item.column() != 1:
            return
        row = item.row()
        if not (0 <= row < len(self._entries)):
            return
        try:
            txt = item.text().strip()
            new_addr = int(txt, 16) if txt.lower().startswith("0x") else int(txt, 16)
            name, _, data = self._entries[row]
            self._entries[row] = (name, new_addr, data)
            self._refresh()
        except ValueError:
            self._refresh()

    def _refresh(self) -> None:
        self._entries.sort(key=lambda e: e[1])
        self.tbl.blockSignals(True)
        self.tbl.setRowCount(len(self._entries))
        colors = ["#2563EB", "#059669", "#D97706", "#7C3AED", "#DB2777", "#0891B2"]
        bar_segs = []
        for i, (name, addr, data) in enumerate(self._entries):
            n_it = QTableWidgetItem(name)
            n_it.setFlags(n_it.flags() & ~Qt.ItemFlag.ItemIsEditable)
            a_it = QTableWidgetItem(f"0x{addr:08X}")
            s_it = QTableWidgetItem(f"{len(data)}")
            s_it.setFlags(s_it.flags() & ~Qt.ItemFlag.ItemIsEditable)
            e_it = QTableWidgetItem(f"0x{addr + len(data):08X}")
            e_it.setFlags(e_it.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.tbl.setItem(i, 0, n_it)
            self.tbl.setItem(i, 1, a_it)
            self.tbl.setItem(i, 2, s_it)
            self.tbl.setItem(i, 3, e_it)
            bar_segs.append((name[:12], len(data), colors[i % len(colors)]))
        self.tbl.blockSignals(False)
        self.addr_bar.set_segments(bar_segs)

        overlaps = find_overlaps(self._entries)
        if overlaps:
            self.lbl_status.setText("⚠ 检测到地址重叠:\n" + "\n".join(overlaps))
            self.lbl_status.setStyleSheet("color: #DC2626; font-weight: 600;")
        elif self._entries:
            base = self._entries[0][1]
            end = max(a + len(d) for _, a, d in self._entries)
            self.lbl_status.setText(
                f"就绪: 共 {len(self._entries)} 个镜像 | 地址跨度 0x{base:08X}..0x{end:08X} ({(end-base)/1024:.2f} KB)，无重叠。"
            )
            self.lbl_status.setStyleSheet("")
        else:
            self.lbl_status.setText("添加 Bootloader / App / Config 等多个固件文件进行合并。")
            self.lbl_status.setStyleSheet("")

    def _export(self) -> None:
        if not self._entries:
            QMessageBox.information(self, "提示", "请先添加至少一个固件文件。")
            return
        overlaps = find_overlaps(self._entries)
        if overlaps:
            ans = QMessageBox.warning(
                self,
                "地址重叠",
                "检测到以下地址重叠，继续合并将用后一段覆盖前一段:\n\n" + "\n".join(overlaps),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return
        out_path, _ = QFileDialog.getSaveFileName(
            self, "导出合并固件", "merged.hex", "Intel HEX (*.hex);;Raw Binary (*.bin)"
        )
        if not out_path:
            return
        try:
            fill_txt = self.edt_fill.text().strip()
            fill = int(fill_txt, 16) if fill_txt.lower().startswith("0x") else int(fill_txt)
            img = merge_firmwares(self._entries, fill=fill & 0xFF)
            save_firmware(img, out_path, fill=fill & 0xFF)
            QMessageBox.information(self, "合并成功", f"已导出至:\n{out_path}")
            self._on_merged(out_path)
        except Exception as exc:
            QMessageBox.critical(self, "导出失败", str(exc))
