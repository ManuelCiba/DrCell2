"""Theming for DrCell2.

Four themes are shipped with this skeleton:

* ``drcell-light``  (default) — DrCell1's highlight colours
  (light blue ``#81E5F7`` for normal buttons, teal ``#32FEED`` for
  "big"/run buttons, taken from ``Neuro/Neuro.m`` lines 72-74) on a
  clean light surface.
* ``drcell-dark``   — same accents on a dark surface.
* ``ubuntu-light`` / ``ubuntu-dark`` — Ubuntu/Yaru-inspired palettes
  (orange ``#E95420`` + aubergine ``#772953``). We only reuse colour
  values and general proportions, not any Yaru theme assets.

The ``ThemeManager`` builds a Qt style sheet (QSS) for the whole app and
matching ``matplotlib`` rcParams so that embedded plots recolour with the
theme.  Adding a new theme = adding one ``Theme`` dataclass entry.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Theme:
    name: str                    # internal id
    label: str                   # shown in the UI
    dark: bool
    window: str                  # main background
    surface: str                 # panels, tab pages, toolbars
    surface_alt: str             # hovered/raised surfaces
    border: str
    text: str
    text_muted: str
    accent: str                  # primary action colour (DrCell1 "blue" button)
    accent_text: str             # text on accent surfaces
    accent2: str                 # run/big action colour (DrCell1 "green" button)
    accent2_text: str
    selection: str               # text/list selection background
    plot_bg: str                 # matplotlib axes background
    plot_fg: str                 # matplotlib text/ticks
    plot_grid: str               # gridline colour
    plot_accent: str             # main data colour
    plot_accent2: str
    extras: dict = field(default_factory=dict)

    def mpl_rcparams(self) -> dict:
        """matplotlib rcParams matching this theme."""
        return {
            "figure.facecolor": self.window,
            "axes.facecolor": self.plot_bg,
            "axes.edgecolor": self.text_muted,
            "axes.labelcolor": self.plot_fg,
            "text.color": self.plot_fg,
            "xtick.color": self.plot_fg,
            "ytick.color": self.plot_fg,
            "grid.color": self.plot_grid,
            "font.size": 8,
        }


# ---------------------------------------------------------------------------
# Palette definitions
# ---------------------------------------------------------------------------

# DrCell1 button colours (Neuro/Neuro.m:72-74):
#   GUI_Color_Buttons = ([89 189 207]+40)/255  -> rgb(129,229,247) = #81E5F7
#   GUI_Color_BigButton = ([0 204 187]+50)/255 -> rgb(50,254,237)  = #32FEED
DRCELL_BLUE = "#81E5F7"
DRCELL_TEAL = "#32FEED"
UBUNTU_ORANGE = "#E95420"
UBUNTU_AUBERGINE = "#772953"

THEMES: dict[str, Theme] = {
    "drcell-light": Theme(
        name="drcell-light",
        label="DrCell Classic (Light)",
        dark=False,
        window="#eef1f4",
        surface="#ffffff",
        surface_alt="#f3f7fa",
        border="#c9d1d9",
        text="#1a1c1e",
        text_muted="#5b646d",
        accent=DRCELL_BLUE,
        accent_text="#06303c",
        accent2=DRCELL_TEAL,
        accent2_text="#053833",
        selection="#bde9f6",
        plot_bg="#ffffff",
        plot_fg="#1a1c1e",
        plot_grid="#d8dee4",
        plot_accent="#118ab2",
        plot_accent2="#0c8599",
    ),
    "drcell-dark": Theme(
        name="drcell-dark",
        label="DrCell Classic (Dark)",
        dark=True,
        window="#232629",
        surface="#2d3136",
        surface_alt="#3a3f45",
        border="#43494f",
        text="#f2f4f5",
        text_muted="#b3bac0",
        accent=DRCELL_BLUE,
        accent_text="#062530",
        accent2=DRCELL_TEAL,
        accent2_text="#053028",
        selection="#39515e",
        plot_bg="#2a2e32",
        plot_fg="#e8ebee",
        plot_grid="#41474d",
        plot_accent="#81E5F7",
        plot_accent2="#32FEED",
    ),
    "ubuntu-light": Theme(
        name="ubuntu-light",
        label="Ubuntu (Light)",
        dark=False,
        window="#f7f7f7",
        surface="#ffffff",
        surface_alt="#f2f1f0",
        border="#d0ccc9",
        text="#181715",
        text_muted="#66625d",
        accent=UBUNTU_ORANGE,
        accent_text="#ffffff",
        accent2=UBUNTU_AUBERGINE,
        accent2_text="#ffffff",
        selection="#f8ddd3",
        plot_bg="#ffffff",
        plot_fg="#181715",
        plot_grid="#dedbd8",
        plot_accent="#E95420",
        plot_accent2="#772953",
    ),
    "ubuntu-dark": Theme(
        name="ubuntu-dark",
        label="Ubuntu (Dark)",
        dark=True,
        window="#242424",
        surface="#2d2d2d",
        surface_alt="#3a3a3a",
        border="#454545",
        text="#f7f7f7",
        text_muted="#b8b8b8",
        accent=UBUNTU_ORANGE,
        accent_text="#ffffff",
        accent2="#a06bd6",
        accent2_text="#ffffff",
        selection="#5a3521",
        plot_bg="#2b2b2b",
        plot_fg="#f2f2f2",
        plot_grid="#444444",
        plot_accent="#E95420",
        plot_accent2="#a06bd6",
    ),
}

DEFAULT_THEME = "drcell-light"


# ---------------------------------------------------------------------------
# QSS generation
# ---------------------------------------------------------------------------

_QSS = """
* {{
    font-family: "Ubuntu", "Noto Sans", "DejaVu Sans", sans-serif;
    font-size: 12px;
}}
QMainWindow, QDialog {{
    background: {window};
}}
QMenuBar {{
    background: {surface};
    color: {text};
    border-bottom: 1px solid {border};
}}
QMenuBar::item:selected {{ background: {surface_alt}; }}
QMenu {{
    background: {surface};
    color: {text};
    border: 1px solid {border};
}}
QMenu::item:selected {{ background: {accent}; color: {accent_text}; }}
QTabWidget::pane {{
    border: 1px solid {border};
    border-radius: 6px;
    background: {surface};
    top: -1px;
}}
QTabBar::tab {{
    background: {surface};
    color: {text_muted};
    padding: 6px 14px;
    margin-right: 2px;
    border: 1px solid {border};
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    min-width: 80px;
}}
QTabBar::tab:selected {{
    background: {surface};
    color: {text};
    font-weight: 600;
    border-top: 3px solid {accent};
}}
QTabBar::tab:hover {{ background: {surface_alt}; }}
QToolBar {{
    background: {surface};
    border: none;
    border-bottom: 1px solid {border};
    spacing: 6px;
    padding: 4px;
}}
QGroupBox {{
    background: {surface};
    border: 1px solid {border};
    border-radius: 6px;
    margin-top: 10px;
    padding: 8px 6px 6px 6px;
    font-weight: 600;
    color: {text_muted};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 4px;
}}
QLabel {{ color: {text}; background: transparent; }}
QLabel#SectionLabel {{
    color: {text_muted};
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 1px;
}}
QLabel#StatusFile {{ color: {text_muted}; }}
QPushButton, QToolButton {{
    background: {accent};
    color: {accent_text};
    border: none;
    border-radius: 6px;
    padding: 6px 12px;
    font-weight: 600;
}}
QPushButton:hover, QToolButton:hover {{ background: {accent2}; color: {accent2_text}; }}
QPushButton:pressed, QToolButton:pressed {{ background: {accent2}; }}
QPushButton:disabled, QToolButton:disabled {{
    background: {surface_alt};
    color: {text_muted};
    border: 1px solid {border};
}}
QPushButton#RunButton, QToolButton#RunButton {{
    background: {accent2};
    color: {accent2_text};
    font-weight: 700;
}}
QPushButton#RunButton:hover {{ background: {accent}; color: {accent_text}; }}
QToolButton#ActionButton {{
    background: {surface};
    color: {text};
    border: 1px solid {border};
    text-align: left;
    padding: 8px 10px;
}}
QToolButton#ActionButton:hover {{
    background: {accent};
    color: {accent_text};
    border-color: {accent};
}}
QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {{
    background: {window};
    color: {text};
    border: 1px solid {border};
    border-radius: 4px;
    padding: 3px 6px;
    selection-background-color: {selection};
}}
QComboBox:focus, QLineEdit:focus {{ border: 1px solid {accent}; }}
QComboBox::drop-down {{ border: none; width: 18px; }}
QComboBox QAbstractItemView {{
    background: {surface};
    color: {text};
    selection-background-color: {selection};
}}
QCheckBox, QRadioButton {{ color: {text}; spacing: 6px; }}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 15px; height: 15px;
    border: 1px solid {border};
    border-radius: 4px;
    background: {window};
}}
QCheckBox::indicator:checked, QRadioButton::indicator:checked {{
    background: {accent};
    border-color: {accent};
}}
QSlider::groove:horizontal {{
    height: 4px;
    background: {border};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    width: 14px; height: 14px;
    margin: -6px 0;
    border-radius: 7px;
    background: {accent};
}}
QScrollBar:vertical {{
    background: {window}; width: 10px; margin: 0;
}}
QScrollBar::handle:vertical {{
    background: {border}; border-radius: 5px; min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{ background: {accent}; }}
QScrollBar:horizontal {{
    background: {window}; height: 10px; margin: 0;
}}
QScrollBar::handle:horizontal {{
    background: {border}; border-radius: 5px; min-width: 30px;
}}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QStatusBar {{
    background: {surface};
    color: {text_muted};
    border-top: 1px solid {border};
}}
QStatusBar::item {{ border: none; }}
QToolTip {{
    background: {surface};
    color: {text};
    border: 1px solid {accent};
    padding: 4px;
}}
QSplitter::handle {{ background: {border}; }}
QScrollArea {{ border: none; background: {window}; }}
QWidget#TabPage {{ background: {surface}; border-radius: 6px; }}
QProgressBar {{
    border: 1px solid {border};
    border-radius: 4px;
    text-align: center;
    color: {text};
    background: {window};
}}
QProgressBar::chunk {{ background: {accent2}; border-radius: 3px; }}
"""


def build_qss(theme: Theme) -> str:
    """Return a full-application Qt stylesheet for *theme*."""
    return _QSS.format(
        window=theme.window,
        surface=theme.surface,
        surface_alt=theme.surface_alt,
        border=theme.border,
        text=theme.text,
        text_muted=theme.text_muted,
        accent=theme.accent,
        accent_text=theme.accent_text,
        accent2=theme.accent2,
        accent2_text=theme.accent2_text,
        selection=theme.selection,
    )


class ThemeManager:
    """Applies themes to the QApplication and notifies views to re-render."""

    def __init__(self, app, on_change=None):
        self.app = app
        self.on_change = on_change  # callback(theme) e.g. re-render plots
        self.current: Theme = THEMES[DEFAULT_THEME]

    def apply(self, name: str) -> Theme:
        theme = THEMES.get(name, THEMES[DEFAULT_THEME])
        self.current = theme
        self.app.setStyleSheet(build_qss(theme))
        import matplotlib as mpl

        mpl.rcParams.update(theme.mpl_rcparams())
        if self.on_change:
            self.on_change(theme)
        return theme

    @staticmethod
    def names() -> list[tuple[str, str]]:
        return [(t.name, t.label) for t in THEMES.values()]
