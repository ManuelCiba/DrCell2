"""DrCell2 main window.

Layout (matches the design in docs/gui-design.md)::

    +--------------------------------------------------------------+
    | menu bar                                                      |
    +--------------------------------------------------------------+
    | [ Tabs: Data | Preprocessing | Spike Detection | ... ]       |  <- tabs hold
    |  (tab page = grid of action buttons; plottable actions       |     buttons,
    |   get a "plot" checkbox that sends the result to the          |     buttons open
    |   currently active recording view)                            |     pop-ups
    +------------------+-------------------------------------------+
    | sidebar          |  always-visible recording view            |
    |  - mode          |   (plot-style dropdown: raw signals /      |
    |  - plot style    |    raster / pairwise synchrony /          |
    |  - y-scale       |    spike-contrast / graph / feature map)   |
    |  - overlays      |                                           |
    |  - theme         |                                           |
    +------------------+-------------------------------------------+
    | status bar: file | fs | channels | duration | mode           |
    +--------------------------------------------------------------+

The GUI is deliberately built from small, replaceable parts
(ThemeManager / action registry / plot-style registry / detection-
variant registry / view classes) so that new features plug in without
touching the main window.

Round-2 notes:

* the default theme is ``drcell-dark`` (persisted across sessions via
  ``gui/settings.py``);
* the recording view is driven by the **plot-style registry**
  (``gui/plotstyles.py``); the sidebar's overlay panel lists one
  checkbox per computed feature result whose kind matches the active
  style (additive for raster/raw signals, exclusive for matrix/graph
  styles);
* feature results computed with the "plot" checkbox ticked land in the
  currently active view (``add_result``); if the active style cannot
  show the result, a status-bar hint names the styles that can.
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

import matplotlib  # noqa: E402,F401  (imported for the MPLCONFIGDIR side effect above)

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

from . import actions, detection, plotstyles, views  # noqa: E402,F401
# ``detection`` is imported for its side effect: it registers the burst /
# network-burst variant buttons in the action registry.
from .plotstyles import FeatureResult  # noqa: E402
from .theme import (  # noqa: E402
    THEMES,
    ThemeManager,
    load_theme_setting,
    save_theme_setting,
)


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

        # ---- computed feature results (round 2) --------------------------
        self.results: dict[str, FeatureResult] = {}
        self.plot_flags: dict[str, bool] = {}       # spec.id -> plot checkbox
        self.style_overlays: dict[str, set] = {}   # style.id -> enabled ids

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        # ---- tabs (buttons + optional plot checkbox) ----------------------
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
        # round 2: drcell-dark is the default; the last selection persists
        self.theme_mgr.apply(load_theme_setting())

        # overlay panel + views pick up the (demo) results
        if self.demo and self.recording is not None:
            self._seed_demo_results()
        self._rebuild_overlay_panel()
        self._push_state_to_views()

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
            if spec.plottable:
                # round 2: "plot into the currently active recording view"
                cell = QWidget()
                cell_lay = QHBoxLayout(cell)
                cell_lay.setContentsMargins(0, 0, 0, 0)
                cell_lay.setSpacing(4)
                cell_lay.addWidget(btn, 1)
                flag = QCheckBox("plot")
                flag.setObjectName("PlotFlag")
                flag.setChecked(self.plot_flags.get(spec.id, False))
                flag.setToolTip(
                    "Plot the result into the currently active recording "
                    "view (switch the view style in the sidebar first if "
                    "needed).")
                flag.stateChanged.connect(
                    lambda state, sid=spec.id: self.plot_flags.__setitem__(
                        sid, bool(state)))
                cell_lay.addWidget(flag, 0)
                lay.addWidget(cell, row, col)
            else:
                lay.addWidget(btn, row, col)
            row += 1
            if row >= 5:
                row = 0
                col += 1
        lay.setRowStretch(20, 1)
        lay.setColumnStretch(20, 1)
        return page

    def _open_action(self, spec):
        context = {"window": self,
                   "plot_into_view": self.plot_flags.get(spec.id, False)}
        dlg = spec.dialog(self, context=context)
        dlg.exec()
        msg = getattr(dlg, "status_message", None)
        if msg:
            self._status_message = msg
            self._refresh_status()

    # --------------------------------------------------------------- sidebar
    def _build_sidebar(self) -> QWidget:
        side = QWidget()
        side.setFixedWidth(250)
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

        # view (plot-style registry)
        g_view = QGroupBox("Recording view")
        v = QVBoxLayout(g_view)
        self.view_combo = QComboBox()
        for style in plotstyles.all_styles():
            self.view_combo.addItem(style.label, style.id)
        self.view_combo.setToolTip(
            "Plot style of the recording view (extensible registry — see "
            "gui/plotstyles.py).")
        self.view_combo.currentIndexChanged.connect(
            lambda i: self._switch_style(i))
        v.addWidget(self.view_combo)
        lbl_scale = QLabel("y-axis scale")
        self.scale_combo = QComboBox()
        self.scale_combo.addItems(["50 µV", "100 µV", "200 µV", "500 µV",
                                   "1000 µV"])
        self.scale_combo.setCurrentIndex(2)
        v.addWidget(lbl_scale)
        v.addWidget(self.scale_combo)
        lay.addWidget(g_view)

        # overlays (dynamic: one checkbox per available result of a kind
        # the current style can show)
        self.g_overlays = QGroupBox("Overlays")
        self.overlay_lay = QVBoxLayout(self.g_overlays)
        self.overlay_boxes: dict[str, QCheckBox] = {}
        lay.addWidget(self.g_overlays)

        # theme
        g_theme = QGroupBox("Theme")
        t = QVBoxLayout(g_theme)
        self.theme_combo = QComboBox()
        for name, label in ThemeManager.names():
            self.theme_combo.addItem(label, name)
        current = self.theme_mgr.current.name if hasattr(
            self, "theme_mgr") else load_theme_setting()
        self.theme_combo.setCurrentIndex(
            [n for n, _ in ThemeManager.names()].index(current))
        self.theme_combo.currentIndexChanged.connect(self._switch_theme)
        t.addWidget(self.theme_combo)
        lay.addWidget(g_theme)

        lay.addStretch(1)
        return side

    # ------------------------------------------------------------ view area
    def _build_view_area(self) -> QWidget:
        self.stacked = QStackedWidget()
        self.view_instances = []
        for style in plotstyles.all_styles():
            inst = style.factory(self.recording)
            self.view_instances.append(inst)
            self.stacked.addWidget(inst)
        # redraw a view when it becomes visible (hidden views render at
        # their initial zero size in a QStackedWidget)
        self.stacked.currentChanged.connect(
            lambda i: self.view_instances[i].refresh())
        return self.stacked

    def current_style(self) -> plotstyles.PlotStyle:
        return plotstyles.all_styles()[self.view_combo.currentIndex()]

    def _switch_style(self, index: int):
        self.stacked.setCurrentIndex(index)
        self._rebuild_overlay_panel()
        self._push_state_to_views()

    # ------------------------------------------------------- recording
    def set_recording(self, recording):
        """Load a (real) recording into all views (round 2.1).

        Clears the demo/previous feature results (they belonged to the
        previous recording), pushes the new recording into every view,
        rebuilds the overlay panel and the status bar.
        """
        self.recording = recording
        self.results.clear()
        self.style_overlays.clear()
        for view in self.view_instances:
            view.set_recording(recording)
        self._rebuild_overlay_panel()
        self._push_state_to_views()
        self._refresh_status()

    def refresh_views(self):
        """Redraw all views (e.g. after in-place preprocessing)."""
        for view in self.view_instances:
            view.refresh()

    # ------------------------------------------------------- result store
    def _seed_demo_results(self):
        """Demo overlays from the synthetic recording (clearly labelled)."""
        rec = self.recording
        self.results["demo_spikes"] = FeatureResult(
            id="demo_spikes", label="Spikes (demo data)", kind="spikes",
            data=rec.spikes, source="synthetic demo recording")
        self.results["demo_bursts"] = FeatureResult(
            id="demo_bursts", label="Bursts (demo data)", kind="burst",
            data=rec.bursts, source="synthetic demo recording")
        self.results["demo_network_bursts"] = FeatureResult(
            id="demo_network_bursts", label="Network bursts (demo data)",
            kind="network_burst", data=rec.network_bursts,
            source="synthetic demo recording")
        for style in plotstyles.all_styles():
            if "spikes" in style.overlay_kinds:
                self.style_overlays.setdefault(
                    style.id, set()).add("demo_spikes")
            if "burst" in style.overlay_kinds:
                self.style_overlays.setdefault(
                    style.id, set()).update(
                        {"demo_bursts", "demo_network_bursts"})

    def add_result(self, result: FeatureResult, plot_into_view: bool = False):
        """Store a computed feature result; optionally show it.

        Called by the Feature calculation run callbacks.  With
        ``plot_into_view`` the result is enabled as overlay in the
        currently active recording view; if that style cannot show the
        result kind, a status-bar hint names the styles that can (no
        automatic style switch — Manuel asked for "plotted into the
        currently active recording view").
        """
        self.results[result.id] = result
        if plot_into_view:
            style = self.current_style()
            if result.kind in style.overlay_kinds:
                enabled = self.style_overlays.setdefault(style.id, set())
                if style.exclusive:
                    for rid in list(enabled):
                        if rid in self.results and \
                                self.results[rid].kind == result.kind:
                            enabled.discard(rid)
                enabled.add(result.id)
            else:
                compatible = [s.label for s in plotstyles.all_styles()
                              if result.kind in s.overlay_kinds]
                self._status_message = (
                    f"{result.label}: current view "
                    f"({style.label}) cannot show this result kind — "
                    f"switch to {', '.join(compatible) or '(none)'}")
        self._push_state_to_views()
        self._rebuild_overlay_panel()
        self._refresh_status()

    # ---------------------------------------------------------- overlays
    def _rebuild_overlay_panel(self):
        """One checkbox per available result the current style can show."""
        # clear the old checkboxes
        for cb in list(self.overlay_boxes.values()):
            self.overlay_lay.removeWidget(cb)
            cb.deleteLater()
        self.overlay_boxes.clear()

        style = self.current_style()
        enabled = self.style_overlays.get(style.id, set())
        if not style.overlay_kinds:
            note = QLabel("(this style has no overlays)")
            note.setObjectName("SectionLabel")
            self.overlay_lay.addWidget(note)
            self.overlay_lay.addStretch(1)
            return
        matching = [res for res in self.results.values()
                    if res.kind in style.overlay_kinds]
        if not matching:
            note = QLabel("(no results yet — run a feature calculation)")
            note.setObjectName("SectionLabel")
            self.overlay_lay.addWidget(note)
            self.overlay_lay.addStretch(1)
            return
        for res in matching:
            cb = QCheckBox(res.label)
            cb.setChecked(res.id in enabled)
            cb.setToolTip(f"result id: {res.id} — source: {res.source}")
            cb.stateChanged.connect(
                lambda _state, rid=res.id: self._on_overlay_toggled(rid))
            self.overlay_boxes[res.id] = cb
            self.overlay_lay.addWidget(cb)
        self.overlay_lay.addStretch(1)

    def _on_overlay_toggled(self, result_id: str):
        style = self.current_style()
        enabled = self.style_overlays.setdefault(style.id, set())
        cb = self.overlay_boxes.get(result_id)
        if cb is None:
            return
        if cb.isChecked():
            if style.exclusive:
                # single-result style: checking one unchecks the others
                for rid in list(enabled):
                    other = self.results.get(rid)
                    if other is not None and other.kind == \
                            self.results[result_id].kind:
                        enabled.discard(rid)
            enabled.add(result_id)
        else:
            enabled.discard(result_id)
        self._push_state_to_views()
        if style.exclusive:
            self._rebuild_overlay_panel()

    def _push_state_to_views(self):
        enabled = self.style_overlays.get(self.current_style().id, set())
        for view in self.view_instances:
            view.set_results(self.results)
            view.set_overlays(enabled)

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
        act_light = QAction("DrCell light theme", self)
        act_light.setShortcut(QKeySequence("Ctrl+L"))
        act_light.triggered.connect(lambda: self._set_theme("drcell-light"))
        act_dark = QAction("DrCell dark theme (default)", self)
        act_dark.setShortcut(QKeySequence("Ctrl+D"))
        act_dark.triggered.connect(lambda: self._set_theme("drcell-dark"))
        m_view.addAction(act_light)
        m_view.addAction(act_dark)
        m_view.addSeparator()
        for name, label in ThemeManager.names():
            act = QAction(label, self)
            act.triggered.connect(lambda _=False, n=name: self._set_theme(n))
            m_view.addAction(act)

        m_help = mb.addMenu("&Help")
        act_about = QAction("&About DrCell2", self)
        act_about.triggered.connect(
            lambda: self._open_action(actions.action_by_id("tools.about")))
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
        save_theme_setting(name)   # round 2: remember the choice
        self._refresh_status()

    def _apply_theme_to_views(self, theme):
        for v in self.view_instances:
            v.set_theme(theme)

    def _refresh_status(self):
        theme = self.theme_mgr.current if hasattr(self, "theme_mgr") else None
        if self.recording:
            rec = self.recording
            kind = getattr(rec, "kind", "demo")
            if kind == "demo":
                info = (f"demo recording — {rec.n_channels} electrodes, "
                        f"{rec.fs/1000:.0f} kHz, {rec.duration:.0f} s")
            else:
                window = ""
                if rec.t0 > 0 or \
                        abs(rec.duration - rec.full_duration) > 0.5:
                    window = (f", window {rec.t0:.0f}–"
                              f"{rec.t0 + rec.duration:.0f} s of "
                              f"{rec.full_duration:.0f} s")
                filt = f", {rec.filter_applied}" if rec.filter_applied else ""
                info = (f"{rec.name} ({kind.upper()}) — "
                        f"{rec.n_channels} electrodes, "
                        f"{rec.fs/1000:.1f} kHz, {rec.duration:.0f} s"
                        f"{window}{filt}")
        else:
            info = "no file loaded"
        if self._status_message:
            info = f"{self._status_message}   |   {info}"
        self.statusLeft.setText(info)
        self.statusRight.setText(
            f"mode: {self.mode}   |   theme: {getattr(theme, 'label', '?')}   "
            f"|   results: {len(self.results)}")

    # demo helper -----------------------------------------------------------
    def screenshot(self, path: str):
        self.grab().save(path)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def capture_gallery(win, out_dir: str) -> list[str]:
    """Save one screenshot per (view, theme) — the demo gallery.

    The raster screenshots first run both default burst variants
    (ISI 100 ms / 1000 ms) with the "plot" flag, so the pictures show
    the round-2 overlay architecture: two detection variants of the
    same algorithm side by side in the raster.
    """
    import os

    os.makedirs(out_dir, exist_ok=True)
    shots = []

    # run the two default burst variants into the raster view
    win.view_combo.setCurrentIndex(
        [s.id for s in plotstyles.all_styles()].index("raster"))
    for variant_id in ("bursts_100ms", "bursts_1000ms"):
        spec = actions.action_by_id(variant_id)
        values = {ps.key: ps.default for ps in spec.params}
        spec.run(values, context={"window": win, "plot_into_view": True})

    combos = [
        (2, "drcell-dark", "view1_raster_burst-variants_drcell-dark"),
        (0, "drcell-dark", "view2_signal_all_drcell-dark"),
        (1, "drcell-light", "view3_signal_rows_drcell-light"),
        (3, "mauve-dark", "view4_pairwise-synchrony_mauve-dark"),
        (4, "mauve-light", "view5_spike-contrast_mauve-light"),
        (5, "drcell-dark", "view6_graph_tspe_drcell-dark"),
        (6, "mauve-dark", "view7_feature-map_mauve-dark"),
    ]
    for view_idx, theme_name, stem in combos:
        win.view_combo.setCurrentIndex(view_idx)
        win._set_theme(theme_name)
        path = os.path.join(out_dir, f"{stem}.png")
        win.grab().save(path)
        shots.append(path)
        print(f"saved screenshot: {path}")

    # the Feature calculation tab itself (buttons + plot checkboxes)
    fc_index = actions.TABS.index("Feature calculation")
    win.tabs.setCurrentIndex(fc_index)
    win.view_combo.setCurrentIndex(
        [s.id for s in plotstyles.all_styles()].index("raster"))
    win._set_theme("drcell-dark")
    path = os.path.join(out_dir, "view8_feature-calculation-tab_drcell-dark.png")
    win.grab().save(path)
    shots.append(path)
    print(f"saved screenshot: {path}")
    return shots


def main(demo: bool = False, screenshot: str | None = None,
         theme: str | None = None, offscreen: bool = False,
         gallery: str | None = None, load: str | None = None,
         load_start: float = 0.0, load_end: float = 0.0,
         load_channels: str = "") -> int:
    """Create the DrCell2 window.

    ``main(demo=True)`` loads a synthetic recording so every view has
    something to show.  ``load`` (round 2.1) imports a real DrCell
    ``_RAW.mat`` / ``_TS.mat`` file instead — with an optional time
    window (``load_start``/``load_end``, for the gigabyte RAW files)
    and channel subset (``load_channels``, e.g. ``"1-16"``).
    ``screenshot`` grabs the window to a PNG (used by the headless
    CI/demo run).  ``theme`` picks the start-up theme (default: the
    persisted choice or ``drcell-dark``).  ``gallery`` writes a set of
    demo screenshots (one per view/theme combination) and exits.
    """
    if offscreen:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = QApplication(sys.argv[:1])
    app.setApplicationName("DrCell2")
    app.setStyle("Fusion")
    win = MainWindow(demo=demo)
    if load:
        from drcell2.analysis import drcell1_io

        channels = None
        text = (load_channels or "").strip()
        if text:
            channels = []
            for part in text.split(","):
                part = part.strip()
                if "-" in part:
                    lo, hi = part.split("-", 1)
                    channels.extend(range(int(lo) - 1, int(hi)))
                elif part:
                    channels.append(int(part) - 1)
        time_range = (load_start, load_end) if load_end > load_start \
            else None
        try:
            rec = drcell1_io.read_drcell_mat(load, time_range=time_range,
                                             channels=channels)
            win.set_recording(rec)
            win._status_message = f"loaded {rec.name}"
        except Exception as exc:                      # noqa: BLE001
            win._status_message = f"load failed: {exc}"
        win._refresh_status()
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
    parser.add_argument("--load", metavar="MAT",
                        help="load a real DrCell _RAW.mat/_TS.mat file")
    parser.add_argument("--load-start", type=float, default=0.0,
                        metavar="S",
                        help="time-window start for --load (RAW files)")
    parser.add_argument("--load-end", type=float, default=0.0,
                        metavar="S",
                        help="time-window end for --load (0 = whole file)")
    parser.add_argument("--load-channels", default="", metavar="SPEC",
                        help="channel subset for --load, 1-based "
                             "(e.g. '1-16, 20'; empty = all)")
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
                gallery=args.gallery, load=args.load,
                load_start=args.load_start, load_end=args.load_end,
                load_channels=args.load_channels)


if __name__ == "__main__":
    raise SystemExit(cli_main())
