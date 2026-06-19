"""
theme.py
Dark, futuristic visual theme for EyeSentinel: a Qt stylesheet (QSS)
applied app-wide, plus a matching matplotlib dark style for the stats
graph. Centralized here so the look stays consistent across every
window/dialog.
"""

# Palette
BG_DARKEST = "#0a0e16"
BG_PANEL = "#11161f"
BG_PANEL_ALT = "#161c28"
BORDER = "#232b3a"
TEXT_PRIMARY = "#e8f2ff"
TEXT_MUTED = "#8a98ad"
ACCENT_CYAN = "#38e0ff"
ACCENT_CYAN_DIM = "#1c5a66"
ACCENT_PURPLE = "#8c5aff"
ACCENT_GREEN = "#2ce6a0"
ACCENT_RED = "#ff5470"
ACCENT_GRAY = "#5b6678"

QSS = f"""
QMainWindow, QDialog {{
    background-color: {BG_DARKEST};
}}

QWidget {{
    color: {TEXT_PRIMARY};
    background-color: transparent;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 13px;
}}

/* ---------------- Tabs ---------------- */
QTabWidget::pane {{
    border: 1px solid {BORDER};
    border-radius: 8px;
    background-color: {BG_PANEL};
    top: -1px;
}}

QTabBar::tab {{
    background-color: {BG_DARKEST};
    color: {TEXT_MUTED};
    padding: 10px 22px;
    border: 1px solid {BORDER};
    border-bottom: none;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    margin-right: 2px;
}}

QTabBar::tab:selected {{
    background-color: {BG_PANEL};
    color: {ACCENT_CYAN};
    border-bottom: 2px solid {ACCENT_CYAN};
    font-weight: 600;
}}

QTabBar::tab:hover:!selected {{
    color: {TEXT_PRIMARY};
}}

/* ---------------- Buttons ---------------- */
QPushButton {{
    background-color: {BG_PANEL_ALT};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 9px 16px;
    font-weight: 600;
}}

QPushButton:hover {{
    border: 1px solid {ACCENT_CYAN};
    color: {ACCENT_CYAN};
}}

QPushButton:pressed {{
    background-color: {ACCENT_CYAN_DIM};
}}

QPushButton:disabled {{
    color: {TEXT_MUTED};
    border-color: {BORDER};
}}

/* ---------------- Inputs ---------------- */
QSpinBox, QLineEdit, QTextEdit {{
    background-color: {BG_PANEL_ALT};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER};
    border-radius: 5px;
    padding: 5px 8px;
    selection-background-color: {ACCENT_CYAN_DIM};
}}

QSpinBox:focus, QLineEdit:focus, QTextEdit:focus {{
    border: 1px solid {ACCENT_CYAN};
}}

QSpinBox::up-button, QSpinBox::down-button {{
    background-color: {BG_PANEL};
    border: none;
    width: 16px;
}}

/* ---------------- Checkboxes ---------------- */
QCheckBox {{
    spacing: 8px;
    color: {TEXT_PRIMARY};
}}

QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border: 1px solid {BORDER};
    border-radius: 3px;
    background-color: {BG_PANEL_ALT};
}}

QCheckBox::indicator:checked {{
    background-color: {ACCENT_CYAN};
    border: 1px solid {ACCENT_CYAN};
}}

QCheckBox::indicator:hover {{
    border: 1px solid {ACCENT_CYAN};
}}

/* ---------------- Labels ---------------- */
QLabel {{
    color: {TEXT_PRIMARY};
}}

/* ---------------- Group/Form spacing ---------------- */
QFormLayout {{
    spacing: 10px;
}}

/* ---------------- Scrollbars ---------------- */
QScrollBar:vertical {{
    background: {BG_DARKEST};
    width: 10px;
    margin: 0;
}}
QScrollBar::handle:vertical {{
    background: {BORDER};
    border-radius: 5px;
    min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{
    background: {ACCENT_CYAN_DIM};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}

/* ---------------- Tooltips ---------------- */
QToolTip {{
    background-color: {BG_PANEL_ALT};
    color: {TEXT_PRIMARY};
    border: 1px solid {ACCENT_CYAN};
    padding: 4px 8px;
    border-radius: 4px;
}}

/* ---------------- Message boxes ---------------- */
QMessageBox {{
    background-color: {BG_PANEL};
}}
"""


STATUS_LABEL_RUNNING = f"font-size: 18px; font-weight: 700; color: {ACCENT_GREEN};"
STATUS_LABEL_STOPPED = f"font-size: 18px; font-weight: 700; color: {ACCENT_RED};"

TITLE_LABEL_STYLE = f"font-size: 22px; font-weight: 800; color: {ACCENT_CYAN}; letter-spacing: 1px;"
SUBTITLE_LABEL_STYLE = f"font-size: 12px; color: {TEXT_MUTED}; letter-spacing: 2px;"

CALIB_LABEL_STYLE = f"font-weight: 600; color: {ACCENT_PURPLE}; padding: 6px; background-color: {BG_PANEL_ALT}; border-radius: 6px; border: 1px solid {BORDER};"

PREVIEW_LABEL_STYLE = f"background-color: {BG_DARKEST}; color: {TEXT_MUTED}; border: 1px solid {ACCENT_CYAN_DIM}; border-radius: 8px;"


def style_matplotlib_figure(figure):
    """
    Applies the dark/neon theme to a matplotlib Figure in-place so the
    stats graph matches the rest of the app instead of a default
    white-background chart.
    """
    figure.patch.set_facecolor(BG_PANEL)
    for ax in figure.get_axes():
        ax.set_facecolor(BG_PANEL)
        ax.tick_params(colors=TEXT_MUTED, labelsize=8)
        ax.xaxis.label.set_color(TEXT_MUTED)
        ax.yaxis.label.set_color(TEXT_MUTED)
        ax.title.set_color(TEXT_PRIMARY)
        for spine in ax.spines.values():
            spine.set_color(BORDER)
        ax.grid(True, color=BORDER, linewidth=0.6, alpha=0.5)
        legend = ax.get_legend()
        if legend:
            legend.get_frame().set_facecolor(BG_PANEL_ALT)
            legend.get_frame().set_edgecolor(BORDER)
            for text in legend.get_texts():
                text.set_color(TEXT_PRIMARY)
