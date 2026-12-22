# -*- coding: utf-8 -*-
"""Modern Light & Dark QSS themes and crisp inline SVG icons."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer


def make_palette(dark: bool) -> QPalette:
    """Builds an explicit QPalette so native/Fusion popups and item views match the theme."""
    pal = QPalette()
    if dark:
        window = QColor("#0F172A")
        base = QColor("#0F172A")
        alt_base = QColor("#1E293B")
        button = QColor("#334155")
        text = QColor("#E2E8F0")
        bright = QColor("#F8FAFC")
        disabled = QColor("#64748B")
        highlight = QColor("#2563EB")
        placeholder = QColor("#94A3B8")
        link = QColor("#60A5FA")
    else:
        window = QColor("#F4F6F9")
        base = QColor("#FFFFFF")
        alt_base = QColor("#F8FAFC")
        button = QColor("#FFFFFF")
        text = QColor("#1E293B")
        bright = QColor("#0F172A")
        disabled = QColor("#94A3B8")
        highlight = QColor("#2563EB")
        placeholder = QColor("#64748B")
        link = QColor("#1D4ED8")

    pal.setColor(QPalette.ColorRole.Window, window)
    pal.setColor(QPalette.ColorRole.WindowText, text)
    pal.setColor(QPalette.ColorRole.Base, base)
    pal.setColor(QPalette.ColorRole.AlternateBase, alt_base)
    pal.setColor(QPalette.ColorRole.ToolTipBase, alt_base)
    pal.setColor(QPalette.ColorRole.ToolTipText, text)
    pal.setColor(QPalette.ColorRole.Text, text)
    pal.setColor(QPalette.ColorRole.Button, button)
    pal.setColor(QPalette.ColorRole.ButtonText, text)
    pal.setColor(QPalette.ColorRole.BrightText, bright)
    pal.setColor(QPalette.ColorRole.Link, link)
    pal.setColor(QPalette.ColorRole.Highlight, highlight)
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    pal.setColor(QPalette.ColorRole.PlaceholderText, placeholder)
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, disabled)
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, disabled)
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, disabled)
    return pal

_ICON_PATHS = {
    "open": '<path d="M3 7v10a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-6l-2-2H5a2 2 0 0 0-2 2z"/>',
    "save": '<path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/><polyline points="17 21 17 13 7 13 7 21"/><polyline points="7 3 7 8 15 8"/>',
    "flm": '<rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/><line x1="9" y1="1" x2="9" y2="4"/><line x1="15" y1="1" x2="15" y2="4"/><line x1="9" y1="20" x2="9" y2="23"/><line x1="15" y1="20" x2="15" y2="23"/><line x1="20" y1="9" x2="23" y2="9"/><line x1="20" y1="15" x2="23" y2="15"/><line x1="1" y1="9" x2="4" y2="9"/><line x1="1" y1="15" x2="4" y2="15"/>',
    "refresh": '<polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/>',
    "connect": '<path d="M18.36 6.64a9 9 0 1 1-12.73 0"/><line x1="12" y1="2" x2="12" y2="12"/>',
    "disconnect": '<circle cx="12" cy="12" r="9"/><line x1="9" y1="9" x2="15" y2="15"/><line x1="15" y1="9" x2="9" y2="15"/>',
    "download": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>',
    "erase": '<path d="M20 20H7L3 16c-.8-.8-.8-2 0-2.8L13.4 2.8c.8-.8 2-.8 2.8 0L21 7.6c.8.8.8 2 0 2.8L11 20"/>',
    "blank": '<rect x="4" y="4" width="16" height="16" rx="2" stroke-dasharray="3 2"/><polyline points="9 12 11 14 15 10"/>',
    "read": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/>',
    "verify": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><polyline points="9 12 11 14 15 10"/>',
    "run": '<polygon points="5 3 19 12 5 21 5 3"/>',
    "stop": '<rect x="5" y="5" width="14" height="14" rx="2"/>',
    "merge": '<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="12" r="3"/><path d="M9 6h2a4 4 0 0 1 4 4v0"/><path d="M9 18h2a4 4 0 0 0 4-4v0"/>',
    "ob": '<line x1="4" y1="21" x2="4" y2="14"/><line x1="4" y1="10" x2="4" y2="3"/><line x1="12" y1="21" x2="12" y2="12"/><line x1="12" y1="8" x2="12" y2="3"/><line x1="20" y1="21" x2="20" y2="16"/><line x1="20" y1="12" x2="20" y2="3"/><line x1="1" y1="14" x2="7" y2="14"/><line x1="9" y1="8" x2="15" y2="8"/><line x1="17" y1="16" x2="23" y2="16"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.6.85 1 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
    "moon": '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>',
    "sun": '<circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/>',
}


def make_icon(name: str, color: str = "#2563EB", size: int = 24) -> QIcon:
    body = _ICON_PATHS.get(name, _ICON_PATHS["settings"])
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        f'viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="2" '
        f'stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    )
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pm = QPixmap(QSize(size * 2, size * 2))
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    renderer.render(painter)
    painter.end()
    return QIcon(pm)


LIGHT_QSS = """
QMainWindow, QDialog {
    background-color: #F4F6F9;
    color: #1E293B;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 9pt;
}
QScrollArea, QScrollArea > QWidget > QWidget {
    background-color: transparent;
    border: none;
}
QMenuBar {
    background-color: #FFFFFF;
    border-bottom: 1px solid #E2E8F0;
    padding: 2px 4px;
}
QMenuBar::item:selected {
    background-color: #E2E8F0;
    border-radius: 4px;
}
QMenu {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    padding: 4px;
}
QMenu::item {
    padding: 6px 20px;
    border-radius: 4px;
}
QMenu::item:selected {
    background-color: #EFF6FF;
    color: #1D4ED8;
}
QToolBar {
    background-color: #FFFFFF;
    border-bottom: 1px solid #E2E8F0;
    spacing: 4px;
    padding: 4px 6px;
}
QToolButton {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 5px 8px;
    color: #1E293B;
}
QToolButton:hover {
    background-color: #EFF6FF;
    border-color: #BFDBFE;
}
QToolButton:pressed {
    background-color: #DBEAFE;
}
QToolButton:disabled {
    color: #94A3B8;
}
QGroupBox {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    margin-top: 12px;
    padding: 10px 8px 8px 8px;
    font-weight: 600;
    color: #0F172A;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 10px;
    padding: 0 5px;
    color: #2563EB;
}
QLineEdit, QComboBox, QSpinBox, QTextEdit, QPlainTextEdit, QListWidget, QTableWidget {
    background-color: #FFFFFF;
    color: #1E293B;
    border: 1px solid #CBD5E1;
    border-radius: 5px;
    padding: 4px 6px;
    selection-background-color: #2563EB;
    selection-color: #FFFFFF;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {
    border-color: #2563EB;
}
QComboBox QAbstractItemView {
    background-color: #FFFFFF;
    color: #1E293B;
    border: 1px solid #CBD5E1;
    outline: 0;
    padding: 2px;
    selection-background-color: #2563EB;
    selection-color: #FFFFFF;
}
QComboBox QAbstractItemView::item {
    color: #1E293B;
    background-color: #FFFFFF;
    padding: 5px 8px;
    min-height: 22px;
}
QComboBox QAbstractItemView::item:hover,
QComboBox QAbstractItemView::item:selected {
    background-color: #2563EB;
    color: #FFFFFF;
}
QToolTip {
    background-color: #FFFFFF;
    color: #1E293B;
    border: 1px solid #CBD5E1;
    padding: 4px 6px;
}
QPushButton {
    background-color: #FFFFFF;
    color: #1E293B;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 5px 12px;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #F1F5F9;
    border-color: #94A3B8;
}
QPushButton:pressed {
    background-color: #E2E8F0;
}
QPushButton:disabled {
    color: #94A3B8;
    background-color: #F8FAFC;
}
QPushButton#primaryBtn {
    background-color: #2563EB;
    color: #FFFFFF;
    border: 1px solid #1D4ED8;
    font-weight: 600;
}
QPushButton#primaryBtn:hover {
    background-color: #1D4ED8;
}
QPushButton#primaryBtn:disabled {
    background-color: #93C5FD;
    border-color: #93C5FD;
}
QPushButton#dangerBtn {
    background-color: #FEF2F2;
    color: #B91C1C;
    border: 1px solid #FECACA;
}
QPushButton#dangerBtn:hover {
    background-color: #FEE2E2;
}
QPushButton#successBtn {
    background-color: #059669;
    color: #FFFFFF;
    border: 1px solid #047857;
}
QPushButton#successBtn:hover {
    background-color: #047857;
}
QTabWidget::pane {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
}
QTabBar::tab {
    background-color: #E9EEF5;
    color: #475569;
    border: 1px solid #E2E8F0;
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    padding: 6px 14px;
    margin-right: 2px;
    font-weight: 500;
}
QTabBar::tab:selected {
    background-color: #FFFFFF;
    color: #2563EB;
    font-weight: 600;
}
QHeaderView::section {
    background-color: #F1F5F9;
    color: #334155;
    border: none;
    border-bottom: 1px solid #CBD5E1;
    border-right: 1px solid #E2E8F0;
    padding: 4px 6px;
    font-weight: 600;
}
QProgressBar {
    background-color: #E2E8F0;
    border: none;
    border-radius: 6px;
    text-align: center;
    height: 18px;
    color: #0F172A;
    font-weight: 600;
}
QProgressBar::chunk {
    background-color: #2563EB;
    border-radius: 6px;
}
QStatusBar {
    background-color: #FFFFFF;
    border-top: 1px solid #E2E8F0;
    color: #334155;
}
QSplitter::handle {
    background-color: #E2E8F0;
}
QLabel#dropZone {
    background-color: #F8FAFC;
    border: 1px dashed #94A3B8;
    border-radius: 6px;
    color: #475569;
    padding: 8px;
}
QLabel#badgeSim {
    background-color: #FEF3C7;
    color: #92400E;
    border: 1px solid #F59E0B;
    border-radius: 10px;
    padding: 1px 8px;
    font-weight: 600;
}
QLabel#badgeHw {
    background-color: #DCFCE7;
    color: #166534;
    border: 1px solid #22C55E;
    border-radius: 10px;
    padding: 1px 8px;
    font-weight: 600;
}
QLabel#badgeOff {
    background-color: #E2E8F0;
    color: #475569;
    border: 1px solid #94A3B8;
    border-radius: 10px;
    padding: 1px 8px;
    font-weight: 600;
}
"""

DARK_QSS = """
QMainWindow, QDialog {
    background-color: #0F172A;
    color: #E2E8F0;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 9pt;
}
QScrollArea, QScrollArea > QWidget > QWidget {
    background-color: transparent;
    border: none;
}
QMenuBar {
    background-color: #1E293B;
    border-bottom: 1px solid #334155;
    color: #E2E8F0;
    padding: 2px 4px;
}
QMenuBar::item:selected {
    background-color: #334155;
    border-radius: 4px;
}
QMenu {
    background-color: #1E293B;
    border: 1px solid #475569;
    color: #E2E8F0;
    padding: 4px;
}
QMenu::item {
    padding: 6px 20px;
    border-radius: 4px;
}
QMenu::item:selected {
    background-color: #2563EB;
    color: #FFFFFF;
}
QToolBar {
    background-color: #1E293B;
    border-bottom: 1px solid #334155;
    spacing: 4px;
    padding: 4px 6px;
}
QToolButton {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 5px 8px;
    color: #E2E8F0;
}
QToolButton:hover {
    background-color: #334155;
    border-color: #475569;
}
QToolButton:pressed {
    background-color: #1D4ED8;
}
QToolButton:disabled {
    color: #64748B;
}
QGroupBox {
    background-color: #1E293B;
    border: 1px solid #334155;
    border-radius: 8px;
    margin-top: 12px;
    padding: 10px 8px 8px 8px;
    font-weight: 600;
    color: #F1F5F9;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 10px;
    padding: 0 5px;
    color: #60A5FA;
}
QLabel, QCheckBox, QRadioButton {
    color: #E2E8F0;
}
QLineEdit, QComboBox, QSpinBox, QTextEdit, QPlainTextEdit, QListWidget, QTableWidget {
    background-color: #0F172A;
    color: #E2E8F0;
    border: 1px solid #334155;
    border-radius: 5px;
    padding: 4px 6px;
    selection-background-color: #2563EB;
    selection-color: #FFFFFF;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {
    border-color: #60A5FA;
}
QComboBox QAbstractItemView {
    background-color: #1E293B;
    color: #E2E8F0;
    border: 1px solid #475569;
    outline: 0;
    padding: 2px;
    selection-background-color: #2563EB;
    selection-color: #FFFFFF;
}
QComboBox QAbstractItemView::item {
    color: #E2E8F0;
    background-color: #1E293B;
    padding: 5px 8px;
    min-height: 22px;
}
QComboBox QAbstractItemView::item:hover,
QComboBox QAbstractItemView::item:selected {
    background-color: #2563EB;
    color: #FFFFFF;
}
QListWidget::item {
    color: #E2E8F0;
    padding: 3px 6px;
}
QListWidget::item:hover {
    background-color: #334155;
}
QListWidget::item:selected {
    background-color: #2563EB;
    color: #FFFFFF;
}
QTableWidget {
    gridline-color: #334155;
    alternate-background-color: #1E293B;
}
QTableCornerButton::section {
    background-color: #0F172A;
    border: 1px solid #334155;
}
QToolTip {
    background-color: #1E293B;
    color: #F1F5F9;
    border: 1px solid #475569;
    padding: 4px 6px;
}
QScrollBar:vertical {
    background-color: #0F172A;
    width: 10px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background-color: #475569;
    border-radius: 5px;
    min-height: 24px;
}
QScrollBar::handle:vertical:hover {
    background-color: #64748B;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
QScrollBar:horizontal {
    background-color: #0F172A;
    height: 10px;
    margin: 0;
}
QScrollBar::handle:horizontal {
    background-color: #475569;
    border-radius: 5px;
    min-width: 24px;
}
QScrollBar::handle:horizontal:hover {
    background-color: #64748B;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0;
}
QPushButton {
    background-color: #334155;
    color: #F1F5F9;
    border: 1px solid #475569;
    border-radius: 6px;
    padding: 5px 12px;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #475569;
}
QPushButton:disabled {
    color: #64748B;
    background-color: #1E293B;
}
QPushButton#primaryBtn {
    background-color: #2563EB;
    color: #FFFFFF;
    border: 1px solid #3B82F6;
    font-weight: 600;
}
QPushButton#primaryBtn:hover {
    background-color: #3B82F6;
}
QPushButton#dangerBtn {
    background-color: #450A0A;
    color: #FCA5A5;
    border: 1px solid #991B1B;
}
QPushButton#successBtn {
    background-color: #059669;
    color: #FFFFFF;
    border: 1px solid #10B981;
}
QTabWidget::pane {
    background-color: #1E293B;
    border: 1px solid #334155;
    border-radius: 8px;
}
QTabBar::tab {
    background-color: #0F172A;
    color: #94A3B8;
    border: 1px solid #334155;
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    padding: 6px 14px;
    margin-right: 2px;
}
QTabBar::tab:selected {
    background-color: #1E293B;
    color: #60A5FA;
    font-weight: 600;
}
QHeaderView::section {
    background-color: #0F172A;
    color: #CBD5E1;
    border: none;
    border-bottom: 1px solid #334155;
    border-right: 1px solid #334155;
    padding: 4px 6px;
    font-weight: 600;
}
QProgressBar {
    background-color: #334155;
    border: none;
    border-radius: 6px;
    text-align: center;
    height: 18px;
    color: #F8FAFC;
    font-weight: 600;
}
QProgressBar::chunk {
    background-color: #3B82F6;
    border-radius: 6px;
}
QStatusBar {
    background-color: #1E293B;
    border-top: 1px solid #334155;
    color: #CBD5E1;
}
QSplitter::handle {
    background-color: #334155;
}
QLabel#dropZone {
    background-color: #0F172A;
    border: 1px dashed #475569;
    border-radius: 6px;
    color: #94A3B8;
    padding: 8px;
}
QLabel#badgeSim {
    background-color: #451A03;
    color: #FCD34D;
    border: 1px solid #D97706;
    border-radius: 10px;
    padding: 1px 8px;
    font-weight: 600;
}
QLabel#badgeHw {
    background-color: #052E16;
    color: #86EFAC;
    border: 1px solid #16A34A;
    border-radius: 10px;
    padding: 1px 8px;
    font-weight: 600;
}
QLabel#badgeOff {
    background-color: #334155;
    color: #CBD5E1;
    border: 1px solid #64748B;
    border-radius: 10px;
    padding: 1px 8px;
    font-weight: 600;
}
"""
