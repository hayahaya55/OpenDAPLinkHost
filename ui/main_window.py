# -*- coding: utf-8 -*-
"""Main Window for OpenDAPLinkHost (DAPLink / CMSIS-DAP Utility)."""

from __future__ import annotations

import logging
import shutil
import threading
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Callable, List, Optional

from PySide6.QtCore import QObject, QThread, Qt, Signal, Slot
from PySide6.QtGui import QAction, QColor, QDragEnterEvent, QDropEvent, QFont, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QCompleter,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStatusBar,
    QTabWidget,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from core.chips import ChipDatabase, ChipSpec, filter_flm_files
from core.config import (
    APP_DIR,
    APP_NAME,
    APP_VERSION,
    FLM_DIR,
    LOG_DIR,
    SPEED_PRESETS,
    USER_FLM_DIR,
    AppConfig,
    tr,
)
from core.dap_hid import ProbeInfo, enumerate_all_probes
from core.firmware import FirmwareImage, load_firmware, save_firmware
from core.flm_parser import FlmAlgorithm, parse_flm
from core.target_ops import ConnectOptions, TargetController
from ui.dialogs import AboutDialog, SettingsDialog
from ui.hex_view import HexViewWidget
from ui.theme import DARK_QSS, LIGHT_QSS, make_icon, make_palette
from ui.widgets import FirmwareMergerWidget, FlmInspectorWidget, OptionBytesWidget


class TaskWorker(QObject):
    """Runs blocking hardware/simulation operations off the UI thread."""

    finished = Signal(bool, object, str)  # (ok, result, error_msg)
    progress = Signal(int, str)
    log_msg = Signal(str, str)

    def __init__(self, fn: Callable) -> None:
        super().__init__()
        self._fn = fn
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    def is_cancelled(self) -> bool:
        return self._cancel.is_set()

    def run(self) -> None:
        try:
            res = self._fn(
                lambda pct, msg: self.progress.emit(pct, msg),
                self.is_cancelled,
            )
            self.finished.emit(True, res, "")
        except Exception as exc:
            self.finished.emit(False, None, str(exc))


class MainWindow(QMainWindow):
    _sig_log = Signal(str, str)

    def __init__(self, cfg: AppConfig) -> None:
        super().__init__()
        self.cfg = cfg
        self.lang = str(cfg.get("language", "chinese"))
        self.dark = bool(cfg.get("darkTheme", False))
        self.chip_db = ChipDatabase()
        self.chip_db.save_template_if_missing()

        self._setup_file_logger()
        self.controller = TargetController(log=self._threadsafe_log)
        self.probes: List[ProbeInfo] = []
        self.current_chip: ChipSpec = self.chip_db.chips[0]
        self.current_fw: Optional[FirmwareImage] = None
        self.current_flm: Optional[FlmAlgorithm] = None
        self._custom_flm_path: str = ""
        self._flm_is_custom: bool = False
        self._restoring: bool = False
        self._readback_base = 0x08000000
        self._readback_bytes = b""

        self._thread: Optional[QThread] = None
        self._worker: Optional[TaskWorker] = None
        self._pending_on_ok: Optional[Callable[[object], None]] = None
        self._log_buffer: List[tuple[str, str, str]] = []  # (ts, level, msg)
        self._first_show: bool = True

        self._sig_log.connect(self._append_log_ui)
        self.setAcceptDrops(True)

        self._build_actions()
        self._build_menus_and_toolbar()
        self._build_central_ui()
        self._build_statusbar()
        self._apply_theme()
        self._apply_language()
        self._restore_state()
        self._refresh_probes()

        self._fit_window_to_screen(int(cfg.get("windowWidth", 1380)), int(cfg.get("windowHeight", 860)))
        self._log("INFO", f"{APP_NAME} v{APP_VERSION} 启动完成。")
        self._log("INFO", "提示: 未插硬件时可选择 [SIM] Virtual DAPLink 进行全流程演示与测试。")

    def _setup_file_logger(self) -> None:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        self._logger = logging.getLogger("OpenDAPLinkHost")
        self._logger.setLevel(logging.DEBUG)
        if not self._logger.handlers:
            handler = RotatingFileHandler(
                LOG_DIR / "run.log", maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
            )
            handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
            self._logger.addHandler(handler)

    def _threadsafe_log(self, level: str, msg: str) -> None:
        self._sig_log.emit(level, msg)

    def _log(self, level: str, msg: str) -> None:
        self._append_log_ui(level, msg)

    def _append_log_ui(self, level: str, msg: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        self._log_buffer.append((ts, level, msg))
        if len(self._log_buffer) > 5000:
            self._log_buffer = self._log_buffer[-4000:]
        lvl_map = {"DEBUG": logging.DEBUG, "INFO": logging.INFO, "WARN": logging.WARNING, "ERROR": logging.ERROR}
        self._logger.log(lvl_map.get(level, logging.INFO), msg)
        self._render_log_line(ts, level, msg)

    def _render_log_line(self, ts: str, level: str, msg: str) -> None:
        if not hasattr(self, "txt_log"):
            return
        min_lvl = self.cmb_log_lvl.currentText()
        order = {"DEBUG": 0, "INFO": 1, "WARN": 2, "ERROR": 3}
        if order.get(level, 1) < order.get(min_lvl, 0):
            return
        kw = self.edt_log_filter.text().strip().lower()
        if kw and kw not in msg.lower() and kw not in level.lower():
            return
        colors_light = {"DEBUG": "#64748B", "INFO": "#0F172A", "WARN": "#B45309", "ERROR": "#DC2626"}
        colors_dark = {"DEBUG": "#94A3B8", "INFO": "#E2E8F0", "WARN": "#FBBF24", "ERROR": "#F87171"}
        color = (colors_dark if self.dark else colors_light).get(level, "#64748B")
        safe = msg.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        self.txt_log.appendHtml(f'<span style="color:{color}">[{ts}] [{level:5s}] {safe}</span>')
        self.txt_log.moveCursor(QTextCursor.MoveOperation.End)

    def _rerender_logs(self) -> None:
        self.txt_log.clear()
        for ts, level, msg in self._log_buffer:
            self._render_log_line(ts, level, msg)

    # ------------------------------------------------------------------
    # Actions, Menus & Toolbar
    # ------------------------------------------------------------------
    def _build_actions(self) -> None:
        self.act_open_fw = QAction(self)
        self.act_open_fw.triggered.connect(self._browse_firmware)

        self.act_save_read = QAction(self)
        self.act_save_read.triggered.connect(self._save_readback)

        self.act_load_flm = QAction(self)
        self.act_load_flm.triggered.connect(self._browse_flm)

        self.act_refresh = QAction(self)
        self.act_refresh.triggered.connect(self._refresh_probes)

        self.act_connect = QAction(self)
        self.act_connect.triggered.connect(self._toggle_connect)

        self.act_download = QAction(self)
        self.act_download.triggered.connect(self._do_download)

        self.act_erase = QAction(self)
        self.act_erase.triggered.connect(self._do_erase)

        self.act_blank = QAction(self)
        self.act_blank.triggered.connect(self._do_blank_check)

        self.act_read = QAction(self)
        self.act_read.triggered.connect(self._do_read_flash)

        self.act_verify = QAction(self)
        self.act_verify.triggered.connect(self._do_verify)

        self.act_reset_run = QAction(self)
        self.act_reset_run.triggered.connect(self._do_reset_run)

        self.act_stop = QAction(self)
        self.act_stop.setEnabled(False)
        self.act_stop.triggered.connect(self._cancel_task)

        self.act_merge = QAction(self)
        self.act_merge.triggered.connect(lambda: self.tabs.setCurrentWidget(self.merge_widget))

        self.act_ob = QAction(self)
        self.act_ob.triggered.connect(lambda: self.tabs.setCurrentWidget(self.ob_widget))

        self.act_settings = QAction(self)
        self.act_settings.triggered.connect(self._open_settings)

        self.act_dark = QAction(self)
        self.act_dark.setCheckable(True)
        self.act_dark.setChecked(self.dark)
        self.act_dark.triggered.connect(self._toggle_theme)

        self.act_toolbar = QAction(self)
        self.act_toolbar.setCheckable(True)
        self.act_toolbar.setChecked(bool(self.cfg.get("toolBar", True)))
        self.act_toolbar.triggered.connect(lambda checked: self.toolbar.setVisible(checked))

        self.act_lang_zh = QAction("中文", self)
        self.act_lang_zh.triggered.connect(lambda: self._set_lang("chinese"))
        self.act_lang_en = QAction("English", self)
        self.act_lang_en.triggered.connect(lambda: self._set_lang("english"))

        self.act_about = QAction(self)
        self.act_about.triggered.connect(lambda: AboutDialog(self).exec())

    def _update_icons(self) -> None:
        c = "#60A5FA" if self.dark else "#2563EB"
        g = "#34D399" if self.dark else "#059669"
        r = "#F87171" if self.dark else "#DC2626"
        a = "#FBBF24" if self.dark else "#D97706"
        self.act_open_fw.setIcon(make_icon("open", c))
        self.act_save_read.setIcon(make_icon("save", c))
        self.act_load_flm.setIcon(make_icon("flm", a))
        self.act_refresh.setIcon(make_icon("refresh", c))
        self.act_connect.setIcon(
            make_icon("disconnect" if self.controller.status.connected else "connect", r if self.controller.status.connected else g)
        )
        self.act_download.setIcon(make_icon("download", g))
        self.act_erase.setIcon(make_icon("erase", a))
        self.act_blank.setIcon(make_icon("blank", c))
        self.act_read.setIcon(make_icon("read", c))
        self.act_verify.setIcon(make_icon("verify", g))
        self.act_reset_run.setIcon(make_icon("run", g))
        self.act_stop.setIcon(make_icon("stop", r))
        self.act_merge.setIcon(make_icon("merge", c))
        self.act_ob.setIcon(make_icon("ob", c))
        self.act_settings.setIcon(make_icon("settings", c))
        self.act_dark.setIcon(make_icon("sun" if self.dark else "moon", a))

    def _build_menus_and_toolbar(self) -> None:
        mb = self.menuBar()
        self.m_file = mb.addMenu("")
        self.m_file.addAction(self.act_open_fw)
        self.m_file.addAction(self.act_save_read)
        self.m_file.addSeparator()
        self.m_file.addAction(self.act_load_flm)

        self.m_dev = mb.addMenu("")
        self.m_dev.addAction(self.act_refresh)
        self.m_dev.addAction(self.act_connect)
        self.m_dev.addSeparator()
        self.m_dev.addAction(self.act_download)
        self.m_dev.addAction(self.act_erase)
        self.m_dev.addAction(self.act_blank)
        self.m_dev.addAction(self.act_read)
        self.m_dev.addAction(self.act_verify)
        self.m_dev.addAction(self.act_reset_run)
        self.m_dev.addAction(self.act_stop)

        self.m_tools = mb.addMenu("")
        self.m_tools.addAction(self.act_merge)
        self.m_tools.addAction(self.act_ob)
        self.m_tools.addSeparator()
        self.m_tools.addAction(self.act_settings)

        self.m_view = mb.addMenu("")
        self.m_view.addAction(self.act_dark)
        self.m_view.addAction(self.act_toolbar)
        self.m_view.addSeparator()
        self.m_view.addAction(self.act_lang_zh)
        self.m_view.addAction(self.act_lang_en)

        self.m_help = mb.addMenu("")
        self.m_help.addAction(self.act_about)

        self.toolbar = QToolBar("MainToolbar", self)
        self.toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.toolbar.setMovable(True)
        for act in (
            self.act_open_fw,
            self.act_load_flm,
            None,
            self.act_refresh,
            self.act_connect,
            None,
            self.act_download,
            self.act_erase,
            self.act_blank,
            self.act_read,
            self.act_verify,
            self.act_reset_run,
            self.act_stop,
            None,
            self.act_merge,
            self.act_ob,
            self.act_settings,
            self.act_dark,
        ):
            if act is None:
                self.toolbar.addSeparator()
            else:
                self.toolbar.addAction(act)
        self.addToolBar(self.toolbar)
        self.toolbar.setVisible(bool(self.cfg.get("toolBar", True)))

    # ------------------------------------------------------------------
    # Central 3-Column Layout (Left Chip / Center Tabs / Right Config)
    # ------------------------------------------------------------------
    def _build_central_ui(self) -> None:
        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self._build_left_panel())
        splitter.addWidget(self._build_center_tabs())
        splitter.addWidget(self._build_right_panel())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setStretchFactor(2, 0)
        splitter.setSizes([270, 740, 340])
        self.setCentralWidget(splitter)

    def _build_left_panel(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setMinimumWidth(265)
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(6, 6, 4, 6)
        lay.setSpacing(6)

        # Favorites
        self.grp_fav = QGroupBox("")
        fv = QVBoxLayout(self.grp_fav)
        self.lst_fav = QListWidget()
        self.lst_fav.setMaximumHeight(165)
        self.lst_fav.itemDoubleClicked.connect(self._on_fav_dblclick)
        fv.addWidget(self.lst_fav)
        fbar = QHBoxLayout()
        self.btn_add_fav = QPushButton("")
        self.btn_add_fav.clicked.connect(self._add_favorite)
        self.btn_del_fav = QPushButton("")
        self.btn_del_fav.clicked.connect(self._remove_favorite)
        fbar.addWidget(self.btn_add_fav)
        fbar.addWidget(self.btn_del_fav)
        fv.addLayout(fbar)
        lay.addWidget(self.grp_fav)

        # Target Selection
        self.grp_chip = QGroupBox("")
        cf = QFormLayout(self.grp_chip)
        self.edt_chip_search = QLineEdit()
        self.edt_chip_search.setPlaceholderText(f"搜索 {len(self.chip_db.chips)} 颗型号 (如 F407 / PY32)...")
        self.edt_chip_search.setClearButtonEnabled(True)
        self._chip_by_model_label = {}
        search_items = []
        for c in self.chip_db.chips:
            label = f"{c.model}  ({c.manufacturer.split()[0]})"
            search_items.append(label)
            self._chip_by_model_label[label] = c
        completer = QCompleter(search_items, self.edt_chip_search)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        completer.setMaxVisibleItems(14)
        completer.activated.connect(self._on_search_activated)
        self.edt_chip_search.setCompleter(completer)
        self.edt_chip_search.returnPressed.connect(self._quick_search_chip)
        cf.addRow("快速查找", self.edt_chip_search)

        self.cmb_mfg = QComboBox()
        self.cmb_mfg.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_mfg.setMinimumContentsLength(10)
        self.cmb_mfg.currentTextChanged.connect(self._on_mfg_changed)
        self.lbl_mfg = QLabel()
        cf.addRow(self.lbl_mfg, self.cmb_mfg)

        self.cmb_series = QComboBox()
        self.cmb_series.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_series.setMinimumContentsLength(10)
        self.cmb_series.currentTextChanged.connect(self._on_series_changed)
        self.lbl_series = QLabel()
        cf.addRow(self.lbl_series, self.cmb_series)

        self.cmb_model = QComboBox()
        self.cmb_model.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_model.setMinimumContentsLength(10)
        self.cmb_model.currentTextChanged.connect(self._on_model_changed)
        self.lbl_model = QLabel()
        cf.addRow(self.lbl_model, self.cmb_model)

        self.cmb_algo = QComboBox()
        self.cmb_algo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_algo.setMinimumContentsLength(10)
        self.cmb_algo.currentIndexChanged.connect(self._on_algo_changed)
        self.lbl_algo = QLabel()
        cf.addRow(self.lbl_algo, self.cmb_algo)

        self.btn_load_flm = QPushButton("")
        self.btn_load_flm.clicked.connect(self._browse_flm)
        cf.addRow("", self.btn_load_flm)
        lay.addWidget(self.grp_chip)

        # Chip Info Card
        self.grp_chip_info = QGroupBox("")
        iv = QVBoxLayout(self.grp_chip_info)
        self.lbl_chip_info = QLabel()
        self.lbl_chip_info.setWordWrap(True)
        self.lbl_chip_info.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        iv.addWidget(self.lbl_chip_info)
        lay.addWidget(self.grp_chip_info)
        lay.addStretch(1)

        scroll.setWidget(w)
        return scroll

    def _build_center_tabs(self) -> QWidget:
        self.tabs = QTabWidget()
        self.hex_view = HexViewWidget()
        self.ob_widget = OptionBytesWidget(self._ob_read, self._ob_write)
        self.flm_widget = FlmInspectorWidget(self._browse_flm)
        self.merge_widget = FirmwareMergerWidget(self._on_merged_file)

        # Log Tab
        log_page = QWidget()
        lv = QVBoxLayout(log_page)
        lv.setContentsMargins(6, 6, 6, 6)
        lbar = QHBoxLayout()
        lbar.addWidget(QLabel("级别:"))
        self.cmb_log_lvl = QComboBox()
        self.cmb_log_lvl.addItems(["DEBUG", "INFO", "WARN", "ERROR"])
        self.cmb_log_lvl.setCurrentText("INFO")
        self.cmb_log_lvl.currentTextChanged.connect(self._rerender_logs)
        lbar.addWidget(self.cmb_log_lvl)
        self.edt_log_filter = QLineEdit()
        self.edt_log_filter.setPlaceholderText("过滤关键字...")
        self.edt_log_filter.textChanged.connect(self._rerender_logs)
        lbar.addWidget(self.edt_log_filter, 1)
        btn_clr = QPushButton("清空")
        btn_clr.clicked.connect(lambda: (self._log_buffer.clear(), self.txt_log.clear()))
        lbar.addWidget(btn_clr)
        btn_exp = QPushButton("导出日志")
        btn_exp.clicked.connect(self._export_logs)
        lbar.addWidget(btn_exp)
        lv.addLayout(lbar)

        self.txt_log = QPlainTextEdit()
        self.txt_log.setReadOnly(True)
        mono = QFont("Consolas", 9)
        mono.setStyleHint(QFont.StyleHint.Monospace)
        self.txt_log.setFont(mono)
        lv.addWidget(self.txt_log, 1)

        self.tabs.addTab(self.hex_view, "")
        self.tabs.addTab(self.ob_widget, "")
        self.tabs.addTab(self.flm_widget, "")
        self.tabs.addTab(self.merge_widget, "")
        self.tabs.addTab(log_page, "")
        self.tabs.setCurrentIndex(4)  # Start on Run Log or Hex View? Show Hex View by default!
        self.tabs.setCurrentIndex(0)
        return self.tabs

    def _build_right_panel(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setMinimumWidth(330)
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 6, 6, 6)
        lay.setSpacing(6)

        # Probe & Connection
        self.grp_probe = QGroupBox("")
        pf = QFormLayout(self.grp_probe)
        prow = QHBoxLayout()
        self.cmb_probe = QComboBox()
        self.cmb_probe.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_probe.setMinimumContentsLength(10)
        prow.addWidget(self.cmb_probe, 1)
        self.btn_refresh = QPushButton("")
        self.btn_refresh.setFixedWidth(60)
        self.btn_refresh.clicked.connect(self._refresh_probes)
        prow.addWidget(self.btn_refresh)
        self.lbl_probe = QLabel()
        pf.addRow(self.lbl_probe, prow)

        self.cmb_swj = QComboBox()
        self.cmb_swj.addItems(["JTAG", "SWD"])
        self.lbl_swj = QLabel()
        pf.addRow(self.lbl_swj, self.cmb_swj)

        self.cmb_speed = QComboBox()
        for label, _hz in SPEED_PRESETS:
            self.cmb_speed.addItem(label)
        self.lbl_speed = QLabel()
        pf.addRow(self.lbl_speed, self.cmb_speed)

        self.cmb_conn = QComboBox()
        self.cmb_conn.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_conn.setMinimumContentsLength(10)
        self.lbl_conn = QLabel()
        pf.addRow(self.lbl_conn, self.cmb_conn)

        self.cmb_reset = QComboBox()
        self.cmb_reset.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_reset.setMinimumContentsLength(10)
        self.lbl_reset = QLabel()
        pf.addRow(self.lbl_reset, self.cmb_reset)

        self.lbl_probe_info = QLabel("状态: 未连接")
        self.lbl_probe_info.setWordWrap(True)
        pf.addRow(self.lbl_probe_info)

        self.btn_connect = QPushButton("")
        self.btn_connect.setObjectName("successBtn")
        self.btn_connect.clicked.connect(self._toggle_connect)
        pf.addRow(self.btn_connect)
        lay.addWidget(self.grp_probe)

        # Firmware file
        self.grp_fw = QGroupBox("")
        fwv = QVBoxLayout(self.grp_fw)
        self.lbl_drop = QLabel("拖入 .hex / .bin / .elf 固件至此，或点击浏览")
        self.lbl_drop.setObjectName("dropZone")
        self.lbl_drop.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_drop.setWordWrap(True)
        fwv.addWidget(self.lbl_drop)
        frow = QHBoxLayout()
        self.edt_fw_path = QLineEdit()
        self.edt_fw_path.setReadOnly(True)
        frow.addWidget(self.edt_fw_path, 1)
        self.btn_browse_fw = QPushButton("")
        self.btn_browse_fw.clicked.connect(self._browse_firmware)
        frow.addWidget(self.btn_browse_fw)
        fwv.addLayout(frow)
        baddr_row = QHBoxLayout()
        self.lbl_bin_addr = QLabel()
        baddr_row.addWidget(self.lbl_bin_addr)
        self.edt_bin_addr = QLineEdit(str(self.cfg.get("binBaseAddress", "0x08000000")))
        baddr_row.addWidget(self.edt_bin_addr)
        fwv.addLayout(baddr_row)
        self.lbl_fw_info = QLabel("未加载固件。")
        self.lbl_fw_info.setWordWrap(True)
        self.lbl_fw_info.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        fwv.addWidget(self.lbl_fw_info)
        lay.addWidget(self.grp_fw)

        # Options
        self.grp_opts = QGroupBox("")
        of = QVBoxLayout(self.grp_opts)
        erow = QHBoxLayout()
        self.lbl_erase = QLabel()
        erow.addWidget(self.lbl_erase)
        self.cmb_erase = QComboBox()
        erow.addWidget(self.cmb_erase, 1)
        of.addLayout(erow)
        self.chk_program = QCheckBox()
        self.chk_verify = QCheckBox()
        self.chk_secure = QCheckBox()
        self.chk_unsecure = QCheckBox()
        self.chk_reset_run = QCheckBox()
        for c in (self.chk_program, self.chk_verify, self.chk_secure, self.chk_unsecure, self.chk_reset_run):
            of.addWidget(c)
        lay.addWidget(self.grp_opts)

        # Action Grid
        self.grp_actions = QGroupBox("")
        ag = QGridLayout(self.grp_actions)
        self.btn_download = QPushButton()
        self.btn_download.setObjectName("primaryBtn")
        self.btn_download.setMinimumHeight(36)
        self.btn_download.clicked.connect(self._do_download)
        ag.addWidget(self.btn_download, 0, 0, 1, 2)

        self.btn_erase = QPushButton()
        self.btn_erase.clicked.connect(self._do_erase)
        self.btn_blank = QPushButton()
        self.btn_blank.clicked.connect(self._do_blank_check)
        self.btn_read = QPushButton()
        self.btn_read.clicked.connect(self._do_read_flash)
        self.btn_verify = QPushButton()
        self.btn_verify.clicked.connect(self._do_verify)
        self.btn_run = QPushButton()
        self.btn_run.clicked.connect(self._do_reset_run)
        self.btn_stop = QPushButton()
        self.btn_stop.setObjectName("dangerBtn")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self._cancel_task)

        ag.addWidget(self.btn_erase, 1, 0)
        ag.addWidget(self.btn_blank, 1, 1)
        ag.addWidget(self.btn_read, 2, 0)
        ag.addWidget(self.btn_verify, 2, 1)
        ag.addWidget(self.btn_run, 3, 0)
        ag.addWidget(self.btn_stop, 3, 1)
        lay.addWidget(self.grp_actions)
        lay.addStretch(1)

        scroll.setWidget(w)
        return scroll

    def _build_statusbar(self) -> None:
        sb = QStatusBar(self)
        self.lbl_conn_badge = QLabel()
        self.lbl_conn_badge.setObjectName("badgeOff")
        sb.addWidget(self.lbl_conn_badge)
        self.lbl_mode_badge = QLabel()
        sb.addWidget(self.lbl_mode_badge)
        self.lbl_status_msg = QLabel()
        sb.addWidget(self.lbl_status_msg, 1)
        self.progress = QProgressBar()
        self.progress.setFixedWidth(260)
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        sb.addPermanentWidget(self.progress)
        self.setStatusBar(sb)

    # ------------------------------------------------------------------
    # Theme & Language
    # ------------------------------------------------------------------
    def _apply_theme(self) -> None:
        qss = DARK_QSS if self.dark else LIGHT_QSS
        app = QApplication.instance()
        if app is not None:
            app.setPalette(make_palette(self.dark))
            app.setStyleSheet(qss)
        else:
            self.setStyleSheet(qss)
        self.hex_view.set_theme(self.dark)
        self._update_icons()
        self._rerender_logs()

    def _toggle_theme(self, checked: bool) -> None:
        self.dark = checked
        self.cfg.set("darkTheme", self.dark)
        self.cfg.save()
        self._apply_theme()

    def _set_lang(self, lang: str) -> None:
        self.lang = lang
        self.cfg.set("language", lang)
        self.cfg.save()
        self._apply_language()

    def _apply_language(self) -> None:
        t = lambda k: tr(self.lang, k)  # noqa: E731
        self.setWindowTitle(t("window_title"))
        self.m_file.setTitle(t("menu_file"))
        self.m_dev.setTitle(t("menu_device"))
        self.m_tools.setTitle(t("menu_tools"))
        self.m_view.setTitle(t("menu_view"))
        self.m_help.setTitle(t("menu_help"))

        self.act_open_fw.setText(t("act_open_fw"))
        self.act_save_read.setText(t("act_save_read"))
        self.act_load_flm.setText(t("act_load_flm"))
        self.act_refresh.setText(t("act_refresh"))
        self.act_connect.setText(t("act_disconnect") if self.controller.status.connected else t("act_connect"))
        self.act_download.setText(t("act_download"))
        self.act_erase.setText(t("act_erase"))
        self.act_blank.setText(t("act_blank"))
        self.act_read.setText(t("act_read"))
        self.act_verify.setText(t("act_verify"))
        self.act_reset_run.setText(t("act_reset_run"))
        self.act_stop.setText(t("act_stop"))
        self.act_merge.setText(t("act_merge_fw"))
        self.act_ob.setText(t("act_option_bytes"))
        self.act_settings.setText(t("act_settings"))
        self.act_dark.setText(t("act_dark_theme"))
        self.act_toolbar.setText(t("act_toolbar"))
        self.act_about.setText(t("act_about"))

        self.grp_fav.setTitle(t("grp_favorites"))
        self.grp_chip.setTitle(t("grp_chip_sel"))
        self.grp_chip_info.setTitle(t("grp_chip_info"))
        self.grp_probe.setTitle(t("grp_probe"))
        self.grp_fw.setTitle(t("grp_firmware"))
        self.grp_opts.setTitle(t("grp_options"))
        self.grp_actions.setTitle(t("grp_actions"))

        self.lbl_mfg.setText(t("lbl_mfg"))
        self.lbl_series.setText(t("lbl_series"))
        self.lbl_model.setText(t("lbl_model"))
        self.lbl_algo.setText(t("lbl_algo"))
        self.lbl_probe.setText(t("lbl_probe"))
        self.lbl_swj.setText(t("lbl_swj"))
        self.lbl_speed.setText(t("lbl_speed"))
        self.lbl_conn.setText(t("lbl_conn"))
        self.lbl_reset.setText(t("lbl_reset"))
        self.lbl_erase.setText(t("lbl_erase"))
        self.lbl_bin_addr.setText(t("lbl_bin_addr"))

        self.btn_add_fav.setText(t("btn_add_fav"))
        self.btn_del_fav.setText(t("btn_del_fav"))
        self.btn_browse_fw.setText(t("btn_browse"))
        self.btn_refresh.setText(t("btn_refresh"))
        self.btn_load_flm.setText(t("btn_open_flm"))

        self.chk_program.setText(t("chk_program"))
        self.chk_verify.setText(t("chk_verify"))
        self.chk_secure.setText(t("chk_secure"))
        self.chk_unsecure.setText(t("chk_unsecure"))
        self.chk_reset_run.setText(t("chk_reset_run"))

        cur_erase = self.cmb_erase.currentIndex()
        self.cmb_erase.blockSignals(True)
        self.cmb_erase.clear()
        self.cmb_erase.addItems([t("erase_none"), t("erase_chip"), t("erase_sector")])
        self.cmb_erase.setCurrentIndex(max(cur_erase, 0))
        self.cmb_erase.blockSignals(False)

        cur_conn = self.cmb_conn.currentIndex()
        self.cmb_conn.blockSignals(True)
        self.cmb_conn.clear()
        self.cmb_conn.addItems([t("conn_normal"), t("conn_under_reset"), t("conn_por"), t("conn_pre_reset")])
        self.cmb_conn.setCurrentIndex(max(cur_conn, 0))
        self.cmb_conn.blockSignals(False)

        cur_rst = self.cmb_reset.currentIndex()
        self.cmb_reset.blockSignals(True)
        self.cmb_reset.clear()
        self.cmb_reset.addItems([t("rst_auto"), t("rst_sys"), t("rst_vect"), t("rst_hw")])
        self.cmb_reset.setCurrentIndex(max(cur_rst, 0))
        self.cmb_reset.blockSignals(False)

        self.btn_connect.setText(t("act_disconnect") if self.controller.status.connected else t("act_connect"))
        self.btn_download.setText(t("act_download"))
        self.btn_erase.setText(t("act_erase"))
        self.btn_blank.setText(t("act_blank"))
        self.btn_read.setText(t("act_read"))
        self.btn_verify.setText(t("act_verify"))
        self.btn_run.setText(t("act_reset_run"))
        self.btn_stop.setText(t("act_stop"))

        self.tabs.setTabText(0, t("tab_hex"))
        self.tabs.setTabText(1, t("tab_ob"))
        self.tabs.setTabText(2, t("tab_flm"))
        self.tabs.setTabText(3, t("tab_merge"))
        self.tabs.setTabText(4, t("tab_log"))
        self._update_conn_badge()
        self.lbl_status_msg.setText(t("ready"))

    # ------------------------------------------------------------------
    # Restore / Save State & Chip Selection
    # ------------------------------------------------------------------
    def _resolve_custom_flm_path(self, raw_path: str) -> Optional[Path]:
        if not raw_path:
            return None
        p = Path(raw_path)
        candidates = [p] if p.is_absolute() else [APP_DIR / p, USER_FLM_DIR / p.name]
        for cand in candidates:
            if cand.is_file():
                return cand
        return None

    def _restore_state(self) -> None:
        self._restoring = True
        try:
            self.lst_fav.clear()
            for fav in self.cfg.get("commonlyChips", []):
                self.lst_fav.addItem(fav)

            self.cmb_mfg.blockSignals(True)
            self.cmb_mfg.clear()
            self.cmb_mfg.addItems(self.chip_db.manufacturers())
            want_mfg = str(self.cfg.get("chipManufacturer", ""))
            if want_mfg:
                idx = self.cmb_mfg.findText(want_mfg)
                if idx >= 0:
                    self.cmb_mfg.setCurrentIndex(idx)
            self.cmb_mfg.blockSignals(False)
            self._on_mfg_changed(self.cmb_mfg.currentText(), restore=True)

            self.cmb_swj.setCurrentIndex(min(max(int(self.cfg.get("swjType", 1)), 0), 1))
            self.cmb_speed.setCurrentIndex(min(max(int(self.cfg.get("progSpeed", 3)), 0), len(SPEED_PRESETS) - 1))
            self.cmb_conn.setCurrentIndex(min(max(int(self.cfg.get("connType", 1)), 0), 3))
            self.cmb_reset.setCurrentIndex(min(max(int(self.cfg.get("resetType", 0)), 0), 3))
            self.cmb_erase.setCurrentIndex(min(max(int(self.cfg.get("eraseType", 1)), 0), 2))
            self.chk_program.setChecked(bool(self.cfg.get("isProgram", True)))
            self.chk_verify.setChecked(bool(self.cfg.get("isVerify", True)))
            self.chk_secure.setChecked(bool(self.cfg.get("isSecure", False)))
            self.chk_unsecure.setChecked(bool(self.cfg.get("isUnsecure", False)))
            self.chk_reset_run.setChecked(bool(self.cfg.get("isResetAndRun", True)))

            raw_flm = str(self.cfg.get("customFlmPath", ""))
            resolved = self._resolve_custom_flm_path(raw_flm)
            if resolved is not None:
                self._load_flm_file(str(resolved), switch_tab=False, is_custom=True, persist_copy=False)
            elif self.current_chip.flm_files:
                self._populate_algo_combo(self.current_chip, custom_label=None)
                algo_idx = min(max(int(self.cfg.get("algoId", 0)), 0), max(self.cmb_algo.count() - 1, 0))
                self.cmb_algo.blockSignals(True)
                self.cmb_algo.setCurrentIndex(algo_idx)
                self.cmb_algo.blockSignals(False)
                self._on_algo_changed(algo_idx)
        finally:
            self._restoring = False

    def _fit_window_to_screen(self, want_w: int, want_h: int) -> None:
        screen = self.screen() or QApplication.primaryScreen()
        if screen is None:
            self.resize(want_w, want_h)
            return
        avail = screen.availableGeometry()
        # Reserve space for native window frame (title bar & borders) so nothing clips off-screen
        frame_extra_w = max(self.frameGeometry().width() - self.geometry().width(), 16)
        frame_extra_h = max(self.frameGeometry().height() - self.geometry().height(), 40)
        max_w = max(avail.width() - frame_extra_w, 640)
        max_h = max(avail.height() - frame_extra_h, 480)
        w = min(max(want_w, 960), max_w)
        h = min(max(want_h, 600), max_h)
        self.resize(w, h)
        x = avail.x() + max((avail.width() - (w + frame_extra_w)) // 2, 0)
        y = avail.y() + max((avail.height() - (h + frame_extra_h)) // 2, 0)
        self.move(x, y)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._first_show:
            return
        self._first_show = False
        screen = self.screen() or QApplication.primaryScreen()
        if screen is None:
            return
        avail = screen.availableGeometry()
        fg = self.frameGeometry()
        extra_w = max(fg.width() - self.width(), 0)
        extra_h = max(fg.height() - self.height(), 0)
        new_w = min(self.width(), max(avail.width() - extra_w, 640))
        new_h = min(self.height(), max(avail.height() - extra_h, 480))
        if new_w != self.width() or new_h != self.height():
            self.resize(new_w, new_h)
            fg = self.frameGeometry()
        x = fg.x()
        y = fg.y()
        if fg.right() > avail.right():
            x = avail.right() - fg.width() + 1
        if fg.bottom() > avail.bottom():
            y = avail.bottom() - fg.height() + 1
        if x < avail.x():
            x = avail.x()
        if y < avail.y():
            y = avail.y()
        if x != fg.x() or y != fg.y():
            self.move(x, y)

    def closeEvent(self, event) -> None:  # noqa: N802
        self.cfg.set("chipManufacturer", self.cmb_mfg.currentText())
        self.cfg.set("chipSeries", self.cmb_series.currentText())
        self.cfg.set("chipModel", self.cmb_model.currentText())
        self.cfg.set("algoId", max(self.cmb_algo.currentIndex(), 0))
        self.cfg.set("customFlmPath", self._custom_flm_path if self._flm_is_custom else "")
        self.cfg.set("swjType", self.cmb_swj.currentIndex())
        self.cfg.set("progSpeed", self.cmb_speed.currentIndex())
        self.cfg.set("connType", self.cmb_conn.currentIndex())
        self.cfg.set("resetType", self.cmb_reset.currentIndex())
        self.cfg.set("eraseType", self.cmb_erase.currentIndex())
        self.cfg.set("isProgram", self.chk_program.isChecked())
        self.cfg.set("isVerify", self.chk_verify.isChecked())
        self.cfg.set("isSecure", self.chk_secure.isChecked())
        self.cfg.set("isUnsecure", self.chk_unsecure.isChecked())
        self.cfg.set("isResetAndRun", self.chk_reset_run.isChecked())
        self.cfg.set("binBaseAddress", self.edt_bin_addr.text().strip())
        self.cfg.set("toolBar", self.toolbar.isVisible())
        self.cfg.set("windowWidth", self.width())
        self.cfg.set("windowHeight", self.height())
        favs = [self.lst_fav.item(i).text() for i in range(self.lst_fav.count())]
        self.cfg.set("commonlyChips", favs)
        self.cfg.save()
        if self._worker is not None:
            self._worker.cancel()
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait(2000)
            self._thread = None
            self._worker = None
            self._pending_on_ok = None
        self.controller.disconnect()
        super().closeEvent(event)

    def _on_mfg_changed(self, mfg: str, restore: bool = False) -> None:
        self.cmb_series.blockSignals(True)
        self.cmb_series.clear()
        self.cmb_series.addItems(self.chip_db.series(mfg))
        if restore:
            idx = self.cmb_series.findText(str(self.cfg.get("chipSeries", "")))
            if idx >= 0:
                self.cmb_series.setCurrentIndex(idx)
        self.cmb_series.blockSignals(False)
        self._on_series_changed(self.cmb_series.currentText(), restore=restore)

    def _on_series_changed(self, series: str, restore: bool = False) -> None:
        mfg = self.cmb_mfg.currentText()
        self.cmb_model.blockSignals(True)
        self.cmb_model.clear()
        self.cmb_model.addItems(self.chip_db.models(mfg, series))
        if restore:
            idx = self.cmb_model.findText(str(self.cfg.get("chipModel", "")))
            if idx >= 0:
                self.cmb_model.setCurrentIndex(idx)
        self.cmb_model.blockSignals(False)
        self._on_model_changed(self.cmb_model.currentText())

    def _populate_algo_combo(self, spec: ChipSpec, custom_label: Optional[str] = None) -> None:
        show_all = bool(self.cfg.get("showAllAlgos", False))
        existing_all = [rel for rel in spec.flm_files if (FLM_DIR / rel).is_file()]
        visible_flms = filter_flm_files(existing_all, show_all=show_all)
        hidden_cnt = max(len(existing_all) - len(visible_flms), 0)

        self.cmb_algo.blockSignals(True)
        self.cmb_algo.clear()
        for rel in visible_flms:
            full = FLM_DIR / rel
            self.cmb_algo.addItem(f"[内置] {Path(rel).name}", ("builtin", str(full)))
        if self.cmb_algo.count() == 0:
            self.cmb_algo.addItem("无内置 FLM (需手动导入)", ("none", ""))
        if custom_label:
            self.cmb_algo.addItem(f"[导入] {custom_label}", ("custom", self._custom_flm_path))
            self.cmb_algo.setCurrentIndex(self.cmb_algo.count() - 1)
        if hidden_cnt > 0:
            self.cmb_algo.setToolTip(
                f"默认仅显示主 Flash 算法，已隐藏 {hidden_cnt} 个辅助算法；"
                "如需使用请在「工具 → 时序与连接高级设置」中勾选显示。"
            )
        else:
            self.cmb_algo.setToolTip("当前显示该芯片全部可用 FLM 算法。")
        self.cmb_algo.blockSignals(False)

    def _on_model_changed(self, model: str) -> None:
        spec = self.chip_db.find(self.cmb_mfg.currentText(), self.cmb_series.currentText(), model)
        if not spec:
            return
        self.current_chip = spec
        if spec.ob_schema:
            self.ob_widget.select_schema_by_name(spec.ob_schema)
        self.edt_bin_addr.setText(f"0x{spec.flash_base:08X}")
        self._populate_algo_combo(spec, custom_label=None)

        if self._restoring:
            self._update_chip_info()
            self.flm_widget.show_flm(self.current_flm, spec)
            return

        # Switching chip model clears custom override and loads bundled FLM for the new chip
        self._flm_is_custom = False
        self._custom_flm_path = ""
        self.cfg.set("customFlmPath", "")
        self._on_algo_changed(0)

    def _on_algo_changed(self, idx: int) -> None:
        data = self.cmb_algo.itemData(idx)
        if not data:
            return
        kind, payload = data
        if kind == "builtin" and payload:
            self._flm_is_custom = False
            self._custom_flm_path = ""
            self.cfg.set("customFlmPath", "")
            self.cfg.set("algoId", max(idx, 0))
            self._load_flm_file(payload, switch_tab=False, is_custom=False, persist_copy=False)
        elif kind == "custom" and payload:
            resolved = self._resolve_custom_flm_path(payload)
            if resolved is not None:
                self._load_flm_file(str(resolved), switch_tab=False, is_custom=True, persist_copy=False)
        else:
            self.current_flm = None
            self._flm_is_custom = False
            self._custom_flm_path = ""
            self.flm_widget.show_flm(None, self.current_chip)
            self._update_chip_info()

    def _update_chip_info(self) -> None:
        c = self.current_chip
        flm_line = "未内置该型号 FLM，请点击「导入 .FLM」（模拟模式可用）"
        if self.current_flm:
            plan = self.current_flm.plan_ram(c.ram_base, c.ram_size)
            ok_txt = f"ramfree={plan.ramfree} B" if plan.is_valid else f"⚠ 溢出 {plan.ramfree} B"
            tag = "[导入]" if self._flm_is_custom else "[内置]"
            flm_line = f"{tag} {Path(self.current_flm.path).name} ({ok_txt})"
        self.lbl_chip_info.setText(
            f"<b>{c.model}</b> ({c.core})<br>"
            f"Flash: 0x{c.flash_base:08X} | {c.flash_size // 1024} KB<br>"
            f"Page: {c.page_size} B | Sector: {c.sector_size} B<br>"
            f"SRAM: 0x{c.ram_base:08X} | {c.ram_size // 1024} KB<br>"
            f"Empty: 0x{c.empty_val:02X}<br>"
            f"FLM: {flm_line}"
        )

    def _on_search_activated(self, text: str) -> None:
        spec = self._chip_by_model_label.get(text)
        if spec:
            self._select_chip_spec(spec)
            self.edt_chip_search.setText(spec.model)

    def _quick_search_chip(self) -> None:
        q = self.edt_chip_search.text().strip()
        if not q:
            return
        spec = self._chip_by_model_label.get(q)
        if spec:
            self._select_chip_spec(spec)
            return
        hits = self.chip_db.search(q)
        if not hits:
            self._log("WARN", f"未找到匹配型号: {q}")
            return
        self._select_chip_spec(hits[0][1])

    def _select_chip_spec(self, spec: ChipSpec) -> None:
        self.cmb_mfg.setCurrentText(spec.manufacturer)
        self.cmb_series.setCurrentText(spec.series)
        self.cmb_model.setCurrentText(spec.model)

    def _add_favorite(self) -> None:
        key = self.current_chip.full_key
        existing = {self.lst_fav.item(i).text() for i in range(self.lst_fav.count())}
        if key not in existing:
            self.lst_fav.addItem(key)

    def _remove_favorite(self) -> None:
        row = self.lst_fav.currentRow()
        if row >= 0:
            self.lst_fav.takeItem(row)

    def _on_fav_dblclick(self, item) -> None:
        spec = self.chip_db.find_by_key(item.text())
        if spec:
            self._select_chip_spec(spec)

    # ------------------------------------------------------------------
    # Firmware & FLM Drag-Drop / Loading
    # ------------------------------------------------------------------
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        urls = event.mimeData().urls()
        if not urls:
            return
        path = urls[0].toLocalFile()
        ext = Path(path).suffix.lower()
        if ext == ".flm":
            self._load_flm_file(path)
        elif ext in (".hex", ".ihx", ".ihex", ".bin", ".elf", ".axf", ".out"):
            self._load_firmware_file(path)
        else:
            self._log("WARN", f"不支持的文件类型: {path}")

    def _browse_firmware(self) -> None:
        start = str(self.cfg.get("lastOpenPath", ""))
        path, _ = QFileDialog.getOpenFileName(
            self, "打开固件文件", start, "Firmware (*.hex *.bin *.elf *.axf *.out);;All Files (*)"
        )
        if path:
            self.cfg.set("lastOpenPath", str(Path(path).parent))
            self._load_firmware_file(path)

    def _load_firmware_file(self, path: str) -> None:
        try:
            btxt = self.edt_bin_addr.text().strip()
            bin_base = int(btxt, 16) if btxt.lower().startswith("0x") else int(btxt, 16)
            img = load_firmware(path, bin_base=bin_base)
            self.current_fw = img
            self.edt_fw_path.setText(path)
            hashes = img.hashes()
            self.lbl_fw_info.setText(
                f"格式: <b>{img.fmt}</b> | 段数: {len(img.segments)} | 大小: {img.total_bytes} B "
                f"({img.total_bytes / 1024:.2f} KB)<br>"
                f"范围: 0x{img.base_address:08X}..0x{img.end_address:08X}<br>"
                f"CRC32: <code>{hashes['crc32']}</code><br>"
                f"MD5: <code>{hashes['md5'][:16]}…</code>"
            )
            base, flat = img.to_flat_bytes()
            self.hex_view.set_firmware(base, flat)
            self.tabs.setCurrentWidget(self.hex_view)
            self._log("INFO", f"已加载固件: {Path(path).name} ({img.fmt}, {img.total_bytes} B, CRC32={hashes['crc32']})")
        except Exception as exc:
            QMessageBox.critical(self, "固件加载失败", str(exc))
            self._log("ERROR", f"固件加载失败: {exc}")

    def _on_merged_file(self, path: str) -> None:
        self._load_firmware_file(path)

    def _browse_flm(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "加载 CMSIS-Pack FLM 算法", "", "CMSIS Flash Algorithm (*.FLM *.flm);;All Files (*)"
        )
        if path:
            self._load_flm_file(path)

    def _load_flm_file(
        self,
        path: str,
        switch_tab: bool = True,
        is_custom: bool = True,
        persist_copy: bool = True,
    ) -> None:
        try:
            src = Path(path)
            target_path = src
            stored_rel = ""
            if is_custom:
                if persist_copy:
                    try:
                        USER_FLM_DIR.mkdir(parents=True, exist_ok=True)
                        dst = USER_FLM_DIR / src.name
                        if src.resolve() != dst.resolve():
                            shutil.copy2(src, dst)
                        target_path = dst
                        stored_rel = dst.relative_to(APP_DIR).as_posix()
                    except OSError:
                        stored_rel = str(src)
                else:
                    try:
                        stored_rel = src.resolve().relative_to(APP_DIR.resolve()).as_posix()
                    except ValueError:
                        stored_rel = str(src)

            flm = parse_flm(target_path)
            self.current_flm = flm
            self._flm_is_custom = is_custom
            if is_custom:
                self._custom_flm_path = stored_rel
                self.cfg.set("customFlmPath", stored_rel)
                self._populate_algo_combo(self.current_chip, custom_label=target_path.name)
            else:
                self._custom_flm_path = ""

            self.flm_widget.show_flm(flm, self.current_chip)
            self._update_chip_info()
            if switch_tab:
                self.tabs.setCurrentWidget(self.flm_widget)
            plan = flm.plan_ram(self.current_chip.ram_base, self.current_chip.ram_size)
            tag = "导入" if is_custom else "内置"
            self._log(
                "INFO" if plan.is_valid else "WARN",
                f"已加载[{tag}] FLM: {target_path.name} / {flm.device.dev_name} "
                f"(code={len(flm.prg_code)}B, page={flm.device.page_size}B, ramfree={plan.ramfree}B)",
            )
            if plan.warning:
                self._log("WARN", plan.warning)
        except Exception as exc:
            if switch_tab:
                QMessageBox.critical(self, "FLM 解析失败", str(exc))
            self._log("ERROR", f"FLM 解析失败: {exc}")

    def _save_readback(self) -> None:
        if not self._readback_bytes:
            QMessageBox.information(self, "提示", "暂无芯片回读数据，请先执行「回读芯片」。")
            return
        start = str(self.cfg.get("lastSavePath", ""))
        path, _ = QFileDialog.getSaveFileName(
            self, "保存回读数据", start, "Raw Binary (*.bin);;Intel HEX (*.hex)"
        )
        if not path:
            return
        self.cfg.set("lastSavePath", str(Path(path).parent))
        from core.firmware import FirmwareSegment

        img = FirmwareImage(path, "BIN", [FirmwareSegment(self._readback_base, self._readback_bytes, "readback")])
        save_firmware(img, path)
        self._log("INFO", f"已保存回读数据至: {path}")

    # ------------------------------------------------------------------
    # Probe & Background Worker Execution
    # ------------------------------------------------------------------
    def _refresh_probes(self) -> None:
        self.probes = enumerate_all_probes()
        self.cmb_probe.clear()
        for p in self.probes:
            self.cmb_probe.addItem(p.name, p.id)
        last_id = str(self.cfg.get("lastDevice", ""))
        if last_id:
            idx = self.cmb_probe.findData(last_id)
            if idx >= 0:
                self.cmb_probe.setCurrentIndex(idx)
        hw_count = sum(1 for p in self.probes if not p.is_sim)
        self._log("INFO", f"设备扫描完成: 发现 {hw_count} 个硬件调试器，1 个离线模拟调试器。")

    def _selected_probe(self) -> Optional[ProbeInfo]:
        idx = self.cmb_probe.currentIndex()
        if 0 <= idx < len(self.probes):
            return self.probes[idx]
        return None

    def _conn_opts(self) -> ConnectOptions:
        speed_idx = min(max(self.cmb_speed.currentIndex(), 0), len(SPEED_PRESETS) - 1)
        return ConnectOptions(
            speed_hz=SPEED_PRESETS[speed_idx][1],
            swj_type=self.cmb_swj.currentIndex(),
            conn_type=self.cmb_conn.currentIndex(),
            reset_type=self.cmb_reset.currentIndex(),
            retries=int(self.cfg.get("connectRetry", 5)),
            por_up_delay_ms=int(self.cfg.get("powerOnResetUpDelay", 50)),
            por_down_delay_ms=int(self.cfg.get("powerOnResetDownDelay", 500)),
            off_up_delay_ms=int(self.cfg.get("powerOffResetUpDelay", 100)),
            off_down_delay_ms=int(self.cfg.get("powerOffResetDownDelay", 500)),
        )

    def _set_busy(self, busy: bool) -> None:
        self.act_stop.setEnabled(busy)
        self.btn_stop.setEnabled(busy)
        for w in (
            self.btn_connect, self.btn_download, self.btn_erase,
            self.btn_blank, self.btn_read, self.btn_verify, self.btn_run,
            self.act_connect, self.act_download, self.act_erase,
            self.act_blank, self.act_read, self.act_verify, self.act_reset_run,
        ):
            w.setEnabled(not busy)

    def _run_task(self, fn: Callable, on_ok: Callable[[object], None]) -> None:
        if self._thread is not None:
            return
        self._set_busy(True)
        self.progress.setValue(0)
        self._pending_on_ok = on_ok
        thread = QThread(self)
        worker = TaskWorker(fn)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.progress.connect(self._on_progress, Qt.ConnectionType.QueuedConnection)
        worker.finished.connect(self._on_task_finished, Qt.ConnectionType.QueuedConnection)
        self._thread = thread
        self._worker = worker
        thread.start()

    @Slot(int, str)
    def _on_progress(self, pct: int, msg: str) -> None:
        self.progress.setValue(pct)
        self.lbl_status_msg.setText(msg)

    @Slot(bool, object, str)
    def _on_task_finished(self, ok: bool, res: object, err: str) -> None:
        thread = self._thread
        worker = self._worker
        on_ok = self._pending_on_ok
        self._thread = None
        self._worker = None
        self._pending_on_ok = None

        if thread is not None:
            thread.quit()
            thread.wait(2000)
        if worker is not None:
            worker.deleteLater()
        if thread is not None:
            thread.deleteLater()

        self._set_busy(False)
        if ok:
            if on_ok is not None:
                on_ok(res)
        else:
            self._log("ERROR", err)
            self.lbl_status_msg.setText(f"错误: {err}")
            QMessageBox.warning(self, "操作失败", err)
        self._update_conn_badge()

    def _require_connected(self) -> bool:
        if self.controller.status.connected:
            return True
        msg = "尚未连接目标设备，请先点击「连接」。"
        self._log("WARN", msg)
        self.lbl_status_msg.setText(msg)
        QMessageBox.information(self, "提示", msg)
        return False

    def _cancel_task(self) -> None:
        if self._worker:
            self._worker.cancel()
            self._log("WARN", "正在请求取消当前操作...")

    def _update_conn_badge(self) -> None:
        st = self.controller.status
        t = lambda k: tr(self.lang, k)  # noqa: E731
        if st.connected:
            self.lbl_conn_badge.setText(f"● {t('connected')}")
            self.lbl_conn_badge.setObjectName("badgeHw")
            self.lbl_mode_badge.setText(t("sim_badge") if st.is_sim else t("hw_badge"))
            self.lbl_mode_badge.setObjectName("badgeSim" if st.is_sim else "badgeHw")
            self.btn_connect.setText(t("act_disconnect"))
            self.btn_connect.setObjectName("dangerBtn")
            self.act_connect.setText(t("act_disconnect"))
            self.lbl_probe_info.setText(
                f"<b>{st.product}</b> | FW {st.fw_version}<br>"
                f"SN: {st.serial}<br>"
                f"DPIDR: 0x{st.dpidr:08X} | {st.core_name}"
            )
        else:
            self.lbl_conn_badge.setText(f"○ {t('disconnected')}")
            self.lbl_conn_badge.setObjectName("badgeOff")
            self.lbl_mode_badge.setText("")
            self.lbl_mode_badge.setObjectName("")
            self.btn_connect.setText(t("act_connect"))
            self.btn_connect.setObjectName("successBtn")
            self.act_connect.setText(t("act_connect"))
            self.lbl_probe_info.setText("状态: 未连接")
        for lbl in (self.lbl_conn_badge, self.lbl_mode_badge, self.btn_connect):
            lbl.style().unpolish(lbl)
            lbl.style().polish(lbl)
        self._update_icons()

    def _toggle_connect(self) -> None:
        if self.controller.status.connected:
            self.controller.disconnect()
            self._update_conn_badge()
            return
        probe = self._selected_probe()
        if not probe:
            QMessageBox.information(self, "提示", "请先选择一个调试器设备。")
            return
        self.cfg.set("lastDevice", probe.id)
        opts = self._conn_opts()
        chip = self.current_chip
        self._run_task(
            lambda prog, cancel: (prog(40, "连接目标芯片..."), self.controller.connect(probe, chip, opts))[1],
            lambda st: (self.progress.setValue(100), self.lbl_status_msg.setText("已连接")),
        )

    def _do_download(self) -> None:
        if not self._require_connected():
            return
        if not self.current_fw:
            QMessageBox.information(self, "提示", "请先加载固件文件。")
            return
        chip = self.current_chip
        fw = self.current_fw
        flm = self.current_flm
        erase_mode = self.cmb_erase.currentIndex()
        do_prog = self.chk_program.isChecked()
        do_ver = self.chk_verify.isChecked()
        do_run = self.chk_reset_run.isChecked()
        hw_rst = self.cmb_reset.currentIndex() == 3
        self._run_task(
            lambda prog, cancel: self.controller.program_and_verify(
                chip, fw, flm, erase_mode, do_prog, do_ver, do_run, hw_rst, prog, cancel
            ),
            lambda _: None,
        )

    def _do_erase(self) -> None:
        if not self._require_connected():
            return
        chip = self.current_chip
        flm = self.current_flm
        self._run_task(
            lambda prog, cancel: self.controller.erase_chip(chip, flm, prog, cancel),
            lambda _: None,
        )

    def _do_blank_check(self) -> None:
        if not self._require_connected():
            return
        chip = self.current_chip
        self._run_task(
            lambda prog, cancel: self.controller.blank_check(chip, prog, cancel),
            lambda res: QMessageBox.information(
                self,
                "查空结果",
                "全片空白 ✅" if res[0] else f"发现非空字节 @ 0x{res[1]:08X}",
            ),
        )

    def _do_read_flash(self) -> None:
        if not self._require_connected():
            return
        chip = self.current_chip
        self._readback_base = chip.flash_base
        self._run_task(
            lambda prog, cancel: self.controller.read_flash(chip, chip.flash_base, chip.flash_size, prog, cancel),
            self._on_readback_done,
        )

    def _on_readback_done(self, data: bytes) -> None:
        self._readback_bytes = data
        self.hex_view.set_readback(self._readback_base, data)
        self.tabs.setCurrentWidget(self.hex_view)

    def _do_verify(self) -> None:
        if not self._require_connected():
            return
        if not self.current_fw:
            QMessageBox.information(self, "提示", "请先加载固件文件。")
            return
        chip = self.current_chip
        fw = self.current_fw
        flm = self.current_flm
        self._run_task(
            lambda prog, cancel: self.controller.program_and_verify(
                chip, fw, flm, 0, False, True, False, False, prog, cancel
            ),
            lambda _: QMessageBox.information(self, "校验成功", "芯片数据与固件 100% 一致 ✅"),
        )

    def _do_reset_run(self) -> None:
        try:
            self.controller.reset_and_run(hw_rst=self.cmb_reset.currentIndex() == 3)
        except Exception as exc:
            self._log("ERROR", str(exc))
            QMessageBox.warning(self, "操作失败", str(exc))

    def _ob_read(self, base: int, length: int) -> Optional[bytes]:
        try:
            return self.controller.read_option_bytes(base, length)
        except Exception as exc:
            QMessageBox.warning(self, "读取失败", str(exc))
            return None

    def _ob_write(self, data: bytes) -> None:
        if self.controller.status.connected and self.controller.status.is_sim:
            self.controller.write_option_bytes_sim(data)
            QMessageBox.information(self, "写入完成", "[SIM] 选项字节已更新至模拟缓冲区。")
        else:
            QMessageBox.information(
                self,
                "安全提示",
                "硬件 Option Bytes 写入涉及读保护不可逆风险，请使用芯片专用 FLM / 厂商工具核对后执行；"
                "当前仅在 [SIM] 模拟模式下支持直接写入。",
            )

    def _open_settings(self) -> None:
        prev_show_all = bool(self.cfg.get("showAllAlgos", False))
        if SettingsDialog(self.cfg, self).exec() != SettingsDialog.DialogCode.Accepted:
            return
        new_show_all = bool(self.cfg.get("showAllAlgos", False))
        if new_show_all != prev_show_all:
            prev_flm_path = self.current_flm.path if self.current_flm else ""
            custom_label = Path(self._custom_flm_path).name if self._flm_is_custom and self._custom_flm_path else None
            self._populate_algo_combo(self.current_chip, custom_label=custom_label)
            target_idx = 0
            if self._flm_is_custom and custom_label:
                target_idx = self.cmb_algo.count() - 1
            elif prev_flm_path:
                for i in range(self.cmb_algo.count()):
                    data = self.cmb_algo.itemData(i)
                    if data and data[0] == "builtin" and data[1] == prev_flm_path:
                        target_idx = i
                        break
            self.cmb_algo.blockSignals(True)
            self.cmb_algo.setCurrentIndex(target_idx)
            self.cmb_algo.blockSignals(False)
            self._on_algo_changed(target_idx)
            mode_txt = "已显示全部辅助算法" if new_show_all else "已隐藏辅助算法，仅显示主 Flash"
            self._log("INFO", f"算法显示策略已更新：{mode_txt}")

    def _export_logs(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "导出日志", "runlog_export.txt", "Text Files (*.txt *.log)")
        if not path:
            return
        lines = [f"[{ts}] [{lvl}] {msg}" for ts, lvl, msg in self._log_buffer]
        Path(path).write_text("\n".join(lines), encoding="utf-8")
        self._log("INFO", f"日志已导出至: {path}")
