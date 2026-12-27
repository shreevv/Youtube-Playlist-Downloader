"""Obsidian Precision theme derived directly from Google Stitch DESIGN.md."""

from __future__ import annotations

COLORS = {
    "primary": "#E11D48",
    "primary_hover": "#F43F5E",
    "primary_pressed": "#BE123C",
    "primary_container": "#3B121D",
    "on_primary_container": "#FDA4AF",
    "surface_lowest": "#090A0D",
    "surface": "#0D0F12",
    "surface_low": "#12151A",
    "surface_container": "#161A20",
    "surface_high": "#1D222A",
    "surface_highest": "#252B35",
    "text": "#F1F5F9",
    "text_secondary": "#94A3B8",
    "text_muted": "#64748B",
    "outline": "#475569",
    "outline_variant": "#262C36",
    "success": "#10B981",
    "success_bg": "rgba(16, 185, 129, 0.14)",
    "info": "#38BDF8",
    "info_bg": "rgba(56, 189, 248, 0.14)",
    "warning": "#F59E0B",
    "warning_bg": "rgba(245, 158, 11, 0.14)",
    "error": "#EF4444",
    "error_bg": "rgba(239, 68, 68, 0.14)",
}

DARK_STYLESHEET = f"""
QWidget {{
    background-color: {COLORS["surface"]};
    color: {COLORS["text"]};
    font-family: "Segoe UI", "Instrument Sans", "Red Hat Text", "Arial", sans-serif;
    font-size: 13px;
}}

QMainWindow, QDialog {{
    background-color: {COLORS["surface"]};
}}

/* ---- Sidebar rail ---- */
QFrame#sidebar {{
    background-color: {COLORS["surface_lowest"]};
    border-right: 1px solid {COLORS["outline_variant"]};
}}

QFrame#topHeader {{
    background-color: {COLORS["surface_low"]};
    border-bottom: 1px solid {COLORS["outline_variant"]};
}}

QFrame#safetyFooter {{
    background-color: {COLORS["surface_low"]};
    border: 1px solid {COLORS["outline_variant"]};
    border-radius: 8px;
}}

QPushButton#navButton {{
    background-color: transparent;
    border: 1px solid transparent;
    border-left: 2px solid transparent;
    border-radius: 6px;
    padding: 8px 10px;
    text-align: left;
    font-size: 13px;
    font-weight: 500;
    color: {COLORS["text_secondary"]};
}}

QPushButton#navButton:hover {{
    background-color: {COLORS["surface_container"]};
    color: {COLORS["text"]};
}}

QPushButton#navButton:checked {{
    background-color: {COLORS["surface_highest"]};
    border-color: {COLORS["outline_variant"]};
    border-left: 2px solid {COLORS["primary"]};
    color: {COLORS["text"]};
    font-weight: 600;
}}

/* ---- Cards & Surfaces (flat tonal + 1px hairline borders) ---- */
QFrame#card, QFrame#queueCard, QFrame#inputCard, QFrame#statCard, QFrame#heroCard {{
    background-color: {COLORS["surface_low"]};
    border: 1px solid {COLORS["outline_variant"]};
    border-radius: 10px;
}}

QFrame#itemCard, QFrame#selectableRow {{
    background-color: {COLORS["surface_container"]};
    border: 1px solid {COLORS["outline_variant"]};
    border-radius: 8px;
}}

QFrame#itemCard:hover, QFrame#selectableRow:hover {{
    background-color: {COLORS["surface_high"]};
    border-color: {COLORS["outline"]};
}}

QFrame#emptyCard {{
    background-color: {COLORS["surface_low"]};
    border: 1px dashed {COLORS["outline_variant"]};
    border-radius: 10px;
}}

QFrame#recoveryBanner {{
    background-color: #1A140A;
    border: 1px solid #B45309;
    border-radius: 8px;
}}

QFrame#recoveryBanner[severity="error"] {{
    background-color: #1F1114;
    border: 1px solid #DC2626;
}}

QFrame#completionBanner {{
    background-color: #0D1D17;
    border: 1px solid #059669;
    border-radius: 8px;
}}

QFrame#errorCard {{
    background-color: #1C1114;
    border: 1px solid #991B1B;
    border-radius: 10px;
}}

QFrame#stickyBar {{
    background-color: {COLORS["surface_low"]};
    border: 1px solid {COLORS["outline_variant"]};
    border-radius: 8px;
}}

QFrame#divider {{
    background-color: {COLORS["outline_variant"]};
    max-height: 1px;
    border: none;
}}

/* ---- Typography ---- */
QLabel {{
    background-color: transparent;
}}

QLabel#pageTitle {{
    font-size: 16px;
    font-weight: 600;
    color: {COLORS["text"]};
}}

QLabel#sectionLabel {{
    font-size: 11px;
    font-weight: 600;
    color: {COLORS["text_muted"]};
    letter-spacing: 0.5px;
}}

QLabel#cardTitle {{
    font-size: 15px;
    font-weight: 600;
    color: {COLORS["text"]};
}}

QLabel#heroTitle {{
    font-size: 18px;
    font-weight: 600;
    color: {COLORS["text"]};
}}

QLabel#statValue {{
    font-family: "Cascadia Mono", "Consolas", "Red Hat Mono", monospace;
    font-size: 20px;
    font-weight: 600;
    color: {COLORS["text"]};
}}

QLabel#mutedText {{
    font-size: 12px;
    color: {COLORS["text_secondary"]};
}}

QLabel#subtleText {{
    font-size: 11px;
    color: {COLORS["text_muted"]};
}}

QLabel#monoText {{
    font-family: "Cascadia Mono", "Consolas", "Red Hat Mono", monospace;
    font-size: 12px;
    color: {COLORS["text_secondary"]};
}}

QLabel#indexBadge {{
    background-color: {COLORS["surface_lowest"]};
    color: {COLORS["text_secondary"]};
    border: 1px solid {COLORS["outline_variant"]};
    border-radius: 4px;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 11px;
    font-weight: 600;
    padding: 2px 6px;
}}

QLabel#chipBadge {{
    background-color: {COLORS["surface_container"]};
    color: {COLORS["text_secondary"]};
    border: 1px solid {COLORS["outline_variant"]};
    border-radius: 10px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 500;
}}

/* ---- Inputs ---- */
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit {{
    background-color: {COLORS["surface_container"]};
    border: 1px solid {COLORS["outline_variant"]};
    border-radius: 6px;
    padding: 7px 10px;
    color: {COLORS["text"]};
    selection-background-color: {COLORS["primary"]};
}}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPlainTextEdit:focus {{
    border-color: {COLORS["primary"]};
}}

QComboBox::drop-down {{
    border: none;
    width: 24px;
}}

QComboBox QAbstractItemView {{
    background-color: {COLORS["surface_container"]};
    border: 1px solid {COLORS["outline"]};
    color: {COLORS["text"]};
    selection-background-color: {COLORS["surface_highest"]};
    outline: none;
}}

QSpinBox::up-button, QSpinBox::down-button {{
    background-color: {COLORS["surface_low"]};
    border: none;
    width: 18px;
}}

/* ---- Buttons ---- */
QPushButton {{
    background-color: {COLORS["surface_container"]};
    color: {COLORS["text"]};
    border: 1px solid {COLORS["outline_variant"]};
    border-radius: 6px;
    padding: 7px 13px;
    font-size: 13px;
    font-weight: 500;
}}

QPushButton:hover {{
    background-color: {COLORS["surface_high"]};
    border-color: {COLORS["outline"]};
}}

QPushButton:pressed {{
    background-color: {COLORS["surface_lowest"]};
}}

QPushButton:disabled {{
    color: {COLORS["text_muted"]};
    border-color: {COLORS["outline_variant"]};
    background-color: {COLORS["surface_low"]};
}}

QPushButton#primaryButton {{
    background-color: {COLORS["primary"]};
    border: 1px solid {COLORS["primary"]};
    color: #FFFFFF;
    font-weight: 600;
    padding: 7px 18px;
}}

QPushButton#primaryButton:hover {{
    background-color: {COLORS["primary_hover"]};
    border-color: {COLORS["primary_hover"]};
}}

QPushButton#primaryButton:pressed {{
    background-color: {COLORS["primary_pressed"]};
}}

QPushButton#primaryButton:disabled {{
    background-color: {COLORS["primary_container"]};
    border-color: {COLORS["primary_container"]};
    color: {COLORS["on_primary_container"]};
}}

QPushButton#amberButton {{
    background-color: #B45309;
    border: 1px solid #D97706;
    color: #FFFBEB;
    font-weight: 600;
}}

QPushButton#amberButton:hover {{
    background-color: #D97706;
}}

QPushButton#filterPill {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 4px 10px;
    font-size: 12px;
    color: {COLORS["text_secondary"]};
}}

QPushButton#filterPill:hover {{
    background-color: {COLORS["surface_container"]};
    color: {COLORS["text"]};
}}

QPushButton#filterPill:checked {{
    background-color: {COLORS["surface_highest"]};
    border-color: {COLORS["outline_variant"]};
    color: {COLORS["text"]};
    font-weight: 600;
}}

QPushButton#ghostButton {{
    background-color: transparent;
    border: 1px solid {COLORS["outline_variant"]};
    padding: 6px 11px;
    font-size: 12px;
    color: {COLORS["text_secondary"]};
}}

QPushButton#ghostButton:hover {{
    background-color: {COLORS["surface_container"]};
    border-color: {COLORS["outline"]};
    color: {COLORS["text"]};
}}

QPushButton#iconButton {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 4px 8px;
    font-size: 12px;
    color: {COLORS["text_secondary"]};
}}

QPushButton#iconButton:hover {{
    background-color: {COLORS["surface_highest"]};
    border-color: {COLORS["outline_variant"]};
    color: {COLORS["text"]};
}}

/* ---- Checkboxes ---- */
QCheckBox {{
    spacing: 8px;
    color: {COLORS["text_secondary"]};
    background-color: transparent;
}}

QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid {COLORS["outline"]};
    background-color: {COLORS["surface_lowest"]};
}}

QCheckBox::indicator:hover {{
    border-color: {COLORS["text_secondary"]};
}}

QCheckBox::indicator:checked {{
    background-color: {COLORS["primary"]};
    border-color: {COLORS["primary"]};
}}

/* ---- Progress bars ---- */
QProgressBar {{
    background-color: {COLORS["surface_lowest"]};
    border: none;
    border-radius: 2px;
    height: 4px;
    text-align: center;
}}

QProgressBar::chunk {{
    background-color: {COLORS["primary"]};
    border-radius: 2px;
}}

QProgressBar[state="completed"]::chunk {{
    background-color: {COLORS["success"]};
}}

QProgressBar[state="merging"]::chunk {{
    background-color: {COLORS["info"]};
}}

QProgressBar[state="retrying"]::chunk, QProgressBar[state="paused"]::chunk {{
    background-color: {COLORS["warning"]};
}}

QProgressBar[state="failed"]::chunk, QProgressBar[state="skipped"]::chunk {{
    background-color: {COLORS["error"]};
}}

/* ---- Scroll & Tabs & Tables ---- */
QScrollArea {{
    border: none;
    background-color: transparent;
}}

QScrollArea > QWidget > QWidget {{
    background-color: transparent;
}}

QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 2px;
}}

QScrollBar::handle:vertical {{
    background: {COLORS["surface_highest"]};
    border-radius: 4px;
    min-height: 28px;
}}

QScrollBar::handle:vertical:hover {{
    background: {COLORS["outline"]};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}

QTabWidget::pane {{
    border: 1px solid {COLORS["outline_variant"]};
    border-radius: 8px;
    background-color: {COLORS["surface_low"]};
    padding: 10px;
}}

QTabBar::tab {{
    background-color: transparent;
    color: {COLORS["text_secondary"]};
    border: 1px solid transparent;
    border-bottom: 2px solid transparent;
    padding: 8px 14px;
    margin-right: 4px;
    font-weight: 500;
}}

QTabBar::tab:hover {{
    color: {COLORS["text"]};
}}

QTabBar::tab:selected {{
    color: {COLORS["text"]};
    border-bottom: 2px solid {COLORS["primary"]};
    font-weight: 600;
}}

QTableWidget {{
    background-color: {COLORS["surface_low"]};
    alternate-background-color: {COLORS["surface_container"]};
    border: 1px solid {COLORS["outline_variant"]};
    border-radius: 8px;
    gridline-color: {COLORS["outline_variant"]};
    selection-background-color: {COLORS["surface_highest"]};
    selection-color: {COLORS["text"]};
}}

QHeaderView::section {{
    background-color: {COLORS["surface_lowest"]};
    color: {COLORS["text_muted"]};
    border: none;
    border-bottom: 1px solid {COLORS["outline_variant"]};
    padding: 8px 10px;
    font-weight: 600;
    font-size: 11px;
}}

QPlainTextEdit#logDrawer {{
    background-color: {COLORS["surface_lowest"]};
    border: 1px solid {COLORS["outline_variant"]};
    border-radius: 6px;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 11px;
    color: #CBD5E1;
}}

QToolTip {{
    background-color: {COLORS["surface_highest"]};
    color: {COLORS["text"]};
    border: 1px solid {COLORS["outline"]};
    padding: 4px 8px;
}}
"""
