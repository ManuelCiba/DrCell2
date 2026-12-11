"""DrCell2 main window.

Layout (matches the design in docs/gui-design.md)::

    +--------------------------------------------------------------+
    | menu bar                                                      |
    +--------------------------------------------------------------+
    | [ Tabs: Data | Preprocessing | Spike Detection | ... ]       |  <- tabs hold
    |  (tab page = grid of action buttons)                         |     buttons,
    +------------------+-------------------------------------------+     buttons open
    | sidebar          |  always-visible recording view            |     pop-ups
    |  - mode          |   (signal all / signal rows / raster /    |
    |  - view mode     |    feature map, switchable)                |
    |  - y-scale       |                                           |
    |  - overlays      |                                           |
    |  - theme         |                                           |
    +------------------+-------------------------------------------+
    | status bar: file | fs | channels | duration | mode           |
    +--------------------------------------------------------------+

The GUI is deliberately built from small, replaceable parts
(ThemeManager / action registry / view classes) so that new
features plug in without touching the main window.
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile

# --- sandbox/headless robustness: writable caches before Qt/matplotlib ----
_CACHE = os.path.join(os.path.expanduser("~"), ".cache", "drcell2")
try:
    os.makedirs(_CACHE, exist_ok=True)
    _writable_home = os.access(_CACHE, os.W_OK)
except OSError:
    _writable_home = False
if not _writable_home or os.environ.get("HOME", "/") == "/":
    _CACHE = os.path.join(tempfile.gettempdir(), "drcell2-cache")
    os.makedirs(_CACHE, exist_ok=True)
os.environ.setdefault("XDG_CACHE_HOME", _CACHE)
os.environ.setdefault("MPLCONFIGDIR", os.path.join(_CACHE, "mpl"))

import matplotlib  # noqa: E402

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QAction, QKeySequence  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QRadioButton,
    QScrollArea,
    QStackedWidget,
    QStatusBar,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import actions, views  # noqa: E402
from .theme import DEFAULT_THEME, THEMES, ThemeManager  # noqa: E402


class MainWindow(QMainWindow):
    def __init__(self, demo: bool = False):
        super().__init__()
        self.setWindowTitle("DrCell2 — MEA analysis workbench (skeleton)")
        self.resize(1280, 800)
        self.mode = "neuron"
        self.demo = demo
        self._status_message = ""

        # ---- data --------------------------------------------------------
        self.recording = views.DemoRecording() if demo else None

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        # ---- tabs (buttons only) ----------------------------------------
        self.tabs = QTabWidget()
        for tab_name in actions.TABS:
            page = self._build_tab_page(tab_name)
            self.tabs.addTab(page, tab_name)
        root.addWidget(self.tabs, 0)

        # ---- body: sidebar + view ----------------------------------------
        body = QHBoxLayout()
        body.setSpacing(6)
        body.addWidget(self._build_sidebar(), 0)
        body.addWidget(self._build_view_area(), 1)
        root.addLayout(body, 1)

        # ---- status bar ---------------------------------------------------
        sb = QStatusBar()
        self.statusLeft = QLabel("no file loaded")
        self.statusLeft.setObjectName("StatusFile")
        sb.addWidget(self.statusLeft)
        self.statusRight = QLabel("")
        sb.addPermanentWidget(self.statusRight)
        self.setStatusBar(sb)
        self._refresh_status()

        self._build_menu()
        self.theme_mgr = ThemeManager(QApplication.instance(),
                                      on_change=self._apply_theme_to_views)
        self.theme_mgr.apply(DEFAULT_THEME)

    # ------------------------------------------------------------------ tabs
    def _build_tab_page(self, tab_name: str) -> QWidget:
        page = QScrollArea()
        page.setWidgetResizable(True)
        page.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        inner.setObjectName("TabPage")
        page.setWidget(inner)
        lay = QGridLayout(inner)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(8)
        col, row = 0, 0
        last_section = None
        for spec in actions.actions_for(tab_name, self.mode):
            if spec.section != last_section and last_section is not None:
                col += 1
                row = 0
            last_section = spec.section
            btn = QToolButton()
            btn.setObjectName("RunButton" if spec.big else "ActionButton")
            btn.setText(spec.title if not spec.big else f"▶  {spec.title}")
            btn.setToolTip(spec.description)
            btn.setMinimumSize(220, 44)
            btn.setSizePolicy(btn.sizePolicy().horizontalPolicy(),
                              btn.sizePolicy().verticalPolicy())
            btn.clicked.connect(lambda _=False, s=spec: self._open_action(s))
            lay.addWidget(btn, row, col)
            row += 1
            if row >= 5:
                row = 0
                col += 1
        lay.setRowStretch(20, 1)
        lay.setColumnStretch(20, 1)
        return page

    def _open_action(self, spec):
        dlg = spec.dialog(self)
        dlg.exec()
        msg = getattr(dlg, "status_message", None)
        if msg:
            self._status_message = msg
            self._refresh_status()

    # --------------------------------------------------------------- sidebar
    def _build_sidebar(self) -> QWidget:
        side = QWidget()
        side.setFixedWidth(230)
        lay = QVBoxLayout(side)
        lay.setContentsMargins(0, 0, 0, 0)

        # mode
        g_mode = QGroupBox("Mode")
        m = QVBoxLayout(g_mode)
        self.rb_neuron = QRadioButton("Neuron")
        self.rb_cardio = QRadioButton("Cardio")
        self.rb_neuron.setChecked(True)
        group = QButtonGroup(self)
        group.addButton(self.rb_neuron)
        group.addButton(self.rb_cardio)
        self.rb_neuron.toggled.connect(self._switch_mode)
        m.addWidget(self.rb_neuron)
        m.addWidget(self.rb_cardio)
        lay.addWidget(g_mode)

        # view
        g_view = QGroupBox("Recording view")
        v = QVBoxLayout(g_view)
        self.view_combo = QComboBox()
        self.view_combo.addItems([c.title for c in views.VIEW_CLASSES])
        self.view_combo.currentIndexChanged.connect(
            lambda i: self.stacked.setCurrentIndex(i))
        v.addWidget(self.view_combo)
        lbl_scale = QLabel("y-axis scale")
        self.scale_combo = QComboBox()
        self.scale_combo.addItems(["50 µV", "100 µV", "200 µV", "500 µV",
                                   "1000 µV"])
        self.scale_combo.setCurrentIndex(2)
        v.addWidget(lbl_scale)
        v.addWidget(self.scale_combo)
        lay.addWidget(g_view)

        # overlays
        g_over = QGroupBox("Raster overlays")
        o = QVBoxLayout(g_over)
        self.overlay_boxes = {}
        for key, label in (("bursts", "Bursts"),
                           ("network_bursts", "Network bursts"),
                           ("spike_contrast", "Spike-contrast"),
                           ("tspe", "TSPE graph")):
            cb = QCheckBox(label)
            cb.setChecked(key in ("bursts", "network_bursts", "spike_contrast"))
            self.overlay_boxes[key] = cb
            o.addWidget(cb)
        lay.addWidget(g_over)

        # theme
        g_theme = QGroupBox("Theme")
        t = QVBoxLayout(g_theme)
        self.theme_combo = QComboBox()
        for name, label in ThemeManager.names():
            self.theme_combo.addItem(label, name)
        self.theme_combo.setCurrentIndex(
            [n for n, _ in ThemeManager.names()].index(DEFAULT_THEME))
        self.theme_combo.currentIndexChanged.connect(self._switch_theme)
        t.addWidget(self.theme_combo)
        lay.addWidget(g_theme)

        lay.addStretch(1)
        return side

    # ------------------------------------------------------------ view area
    def _build_view_area(self) -> QWidget:
        self.stacked = QStackedWidget()
        self.view_instances = []
        for cls in views.VIEW_CLASSES:
            inst = cls(self.recording)
            self.view_instances.append(inst)
            self.stacked.addWidget(inst)
        # redraw a view when it becomes visible (hidden views render at
        # their initial zero size in a QStackedWidget)
        self.stacked.currentChanged.connect(
            lambda i: self.view_instances[i].refresh())
        # wire overlay checkboxes to the raster view
        for key, cb in self.overlay_boxes.items():
            cb.stateChanged.connect(lambda _=0: self._update_overlays())
        return self.stacked

    def _update_overlays(self):
        raster = self.view_instances[views.VIEW_CLASSES.index(views.RasterView)]
        raster.set_overlays({k: cb.isChecked()
                             for k, cb in self.overlay_boxes.items()})

    # ----------------------------------------------------------------- misc
    def _build_menu(self):
        mb = self.menuBar()
        m_file = mb.addMenu("&File")
        act_import = QAction("&Import recording…", self)
        act_import.setShortcut(QKeySequence("Ctrl+O"))
        act_import.triggered.connect(
            lambda: self._open_action(actions.all_actions()[0]))
        act_quit = QAction("&Quit", self)
        act_quit.setShortcut(QKeySequence("Ctrl+Q"))
        act_quit.triggered.connect(self.close)
        m_file.addAction(act_import)
        m_file.addSeparator()
        m_file.addAction(act_quit)

        m_view = mb.addMenu("&View")
        act_light = QAction("Light theme", self)
        act_light.setShortcut(QKeySequence("Ctrl+L"))
        act_light.triggered.connect(lambda: self._set_theme("drcell-light"))
        act_dark = QAction("Dark theme", self)
        act_dark.setShortcut(QKeySequence("Ctrl+D"))
        act_dark.triggered.connect(lambda: self._set_theme("drcell-dark"))
        m_view.addAction(act_light)
        m_view.addAction(act_dark)

        m_help = mb.addMenu("&Help")
        act_about = QAction("&About DrCell2", self)
        act_about.triggered.connect(
            lambda: self._open_action(
                next(a for a in actions.all_actions() if a.id == "tools.about")))
        m_help.addAction(act_about)

    def _switch_mode(self):
        self.mode = "neuron" if self.rb_neuron.isChecked() else "cardio"
        # rebuild tab pages so mode-specific buttons appear/disappear
        while self.tabs.count():
            self.tabs.removeTab(0)
        for tab_name in actions.TABS:
            self.tabs.addTab(self._build_tab_page(tab_name), tab_name)
        self._refresh_status()

    def _switch_theme(self, index: int):
        name = self.theme_combo.itemData(index)
        self._set_theme(name)

    def _set_theme(self, name: str):
        idx = [i for i in range(self.theme_combo.count())
               if self.theme_combo.itemData(i) == name]
        if idx and idx[0] != self.theme_combo.currentIndex():
            self.theme_combo.setCurrentIndex(idx[0])
            return  # the signal will re-enter with the index
        self.theme_mgr.apply(name)
        self._refresh_status()

    def _apply_theme_to_views(self, theme):
        for v in self.view_instances:
            v.set_theme(theme)

    def _refresh_status(self):
        theme = self.theme_mgr.current if hasattr(self, "theme_mgr") else None
        if self.recording:
            rec = self.recording
            info = (f"demo recording — {rec.n_channels} electrodes, "
                    f"{rec.fs/1000:.0f} kHz, {rec.duration:.0f} s")
        else:
            info = "no file loaded"
        if self._status_message:
            info = f"{self._status_message}   |   {info}"
        self.statusLeft.setText(info)
        self.statusRight.setText(
            f"mode: {self.mode}   |   theme: {getattr(theme, 'label', '?')}")

    # demo helper -----------------------------------------------------------
    def screenshot(self, path: str):
        self.grab().save(path)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def capture_gallery(win, out_dir: str) -> list[str]:
    """Save one screenshot per (view, theme) — the demo gallery."""
    import os

    os.makedirs(out_dir, exist_ok=True)
    shots = []
    combos = [
        (0, "drcell-light", "view1_signal_all_drcell-light"),
        (1, "drcell-light", "view2_signal_rows_drcell-light"),
        (2, "drcell-dark", "view3_raster_overlays_drcell-dark"),
        (3, "ubuntu-dark", "view4_feature-map_ubuntu-dark"),
        (2, "ubuntu-light", "view5_raster_overlays_ubuntu-light"),
    ]
    for view_idx, theme_name, stem in combos:
        win.view_combo.setCurrentIndex(view_idx)
        win._set_theme(theme_name)
        path = os.path.join(out_dir, f"{stem}.png")
        win.grab().save(path)
        shots.append(path)
        print(f"saved screenshot: {path}")
    return shots


def main(demo: bool = False, screenshot: str | None = None,
         theme: str | None = None, offscreen: bool = False,
         gallery: str | None = None) -> int:
    """Create the DrCell2 window.

    ``main(demo=True)`` loads a synthetic recording so every view has
    something to show.  ``screenshot`` grabs the window to a PNG (used by
    the headless CI/demo run).  ``theme`` picks the start-up theme.
    ``gallery`` writes a set of demo screenshots (one per view/theme
    combination) and exits.
    """
    if offscreen:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = QApplication(sys.argv[:1])
    app.setApplicationName("DrCell2")
    app.setStyle("Fusion")
    win = MainWindow(demo=demo)
    if theme:
        win._set_theme(theme)
    win.show()
    app.processEvents()
    if gallery:
        capture_gallery(win, gallery)
        return 0
    if screenshot:
        win.screenshot(screenshot)
        print(f"saved screenshot: {screenshot}")
    if os.environ.get("DRCELL2_EXIT_AFTER_SCREENSHOT") and screenshot:
        return 0
    return app.exec()


def cli_main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="drcell2.gui",
                                     description="DrCell2 GUI skeleton")
    parser.add_argument("--demo", action="store_true",
                        help="load a synthetic recording")
    parser.add_argument("--screenshot", metavar="PNG",
                        help="save a screenshot of the window and exit")
    parser.add_argument("--gallery", metavar="DIR",
                        help="save demo screenshots of all views/themes and exit")
    parser.add_argument("--theme", default=None,
                        choices=list(THEMES), help="start-up theme")
    parser.add_argument("--offscreen", action="store_true",
                        help="force Qt offscreen platform (headless)")
    args = parser.parse_args(argv)
    return main(demo=args.demo, screenshot=args.screenshot,
                theme=args.theme, offscreen=args.offscreen,
                gallery=args.gallery)


if __name__ == "__main__":
    raise SystemExit(cli_main())
