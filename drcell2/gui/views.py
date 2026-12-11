"""Central, always-visible recording views.

DrCell1 kept two electrode view modes below the tab row (plus one for
HD-MEA data); DrCell2 keeps all of them and adds the analysis views that
are overlaid on the raster:

* ``SignalAllView``  — "All electrodes for 1 s"  (DrCell1 ``radio_allinone``)
* ``SignalRowsView`` — "N electrodes, full recording, vertically scrollable"
                       (DrCell1 ``radio_fouralltime``/HD mode generalised;
                       page = 4 visible rows by default — an explicit,
                       testable ``rows_visible``/``row_height_px`` setting —
                       scroll through all electrodes)
* ``RasterView``     — spike raster with burst / network-burst /
                       spike-contrast / TSPE-graph overlays
* ``FeatureMapView`` — 2-D electrode-layout colormap of a selected feature

All views render *synthetic demo data* in this skeleton.  ``set_data()`` /
``set_recording()`` define the interface that real (ported) analysis
results will plug into.
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

import matplotlib

matplotlib.use("QtAgg")
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

# Electrode geometry of the classic 60-electrode MCS MEA (8x8, corners off).
ELECTRODE_GRID = [
    (r, c) for r in range(8) for c in range(8)
    if not (r in (0, 7) and c in (0, 7))
]
N_CHANNELS = len(ELECTRODE_GRID)  # 60


# ---------------------------------------------------------------------------
# Synthetic demo recording
# ---------------------------------------------------------------------------

class DemoRecording:
    """Small synthetic MEA recording (raw traces + spikes + bursts).

    Sizes are deliberately tiny (30 s, 10 kHz, 60 channels) so the
    skeleton renders instantly even on weak hardware.
    """

    def __init__(self, n_channels: int = N_CHANNELS, fs: int = 10_000,
                 duration_s: float = 30.0, seed: int = 7):
        self.fs = fs
        self.n_channels = n_channels
        self.duration = duration_s
        rng = np.random.default_rng(seed)

        t = np.arange(int(duration_s * fs)) / fs
        self.t = t

        # --- spikes: sparse baseline + per-channel bursts + network bursts --
        base_rate = rng.uniform(0.5, 3.0, n_channels)          # Hz
        self.bursts = []          # list[(ch, start, end)]
        self.spikes = []          # list[np.ndarray times per channel]
        nb_times = np.sort(rng.uniform(2, duration_s - 2, 6))   # network bursts
        self.network_bursts = [(s, s + 0.6 + 0.3 * rng.random())
                               for s in nb_times]
        for ch in range(n_channels):
            # sparse baseline firing
            times = list(rng.uniform(0, duration_s,
                                     rng.poisson(base_rate[ch] * duration_s)))
            # elevated firing inside network bursts
            for s0, s1 in self.network_bursts:
                n_extra = rng.poisson(rng.uniform(6, 12) * (s1 - s0))
                times.extend(rng.uniform(s0, s1, n_extra))
            # explicit per-channel bursts (intraburst ~100 Hz) for half the
            # electrodes -> visible amber burst markers in the raster view
            if ch % 2 == 0:
                for s0 in rng.uniform(0, duration_s - 1.0,
                                      rng.integers(2, 5)):
                    n_in = int(rng.integers(5, 15))
                    train = s0 + rng.exponential(0.012, n_in).cumsum()
                    train = train[train < duration_s]
                    times.extend(train)
                    if len(train) >= 3:
                        self.bursts.append((ch, s0, float(train[-1])))
            times = np.array(sorted(times))
            self.spikes.append(times)

        # --- raw traces: noise + spike wavelets -----------------------------
        n_samples = len(t)
        raw = rng.standard_normal((n_channels, n_samples)) * 6.0  # µV
        raw += (rng.standard_normal((n_samples, 1)) * 0.9).T      # drift
        spike_len = int(0.002 * fs)
        wave = -np.exp(-np.linspace(0, 4, spike_len) ** 2) * 90.0
        for ch, times in enumerate(self.spikes):
            idx = (times * fs).astype(int)
            idx = idx[idx < n_samples - spike_len]
            for i in idx:
                raw[ch, i:i + spike_len] += wave * rng.uniform(0.6, 1.4)
        self.raw = raw

        # --- per-electrode "features" for the feature map -------------------
        self.features = {
            "Firing rate [Hz]": np.array(
                [len(s) / duration_s for s in self.spikes]),
            "Burst rate [1/min]": np.bincount(
                [b[0] for b in self.bursts],
                minlength=n_channels) * (60.0 / duration_s),
            "Spike amplitude [µV]": np.array(
                [np.percentile(np.abs(r), 99.5) for r in raw]),
            "Spike-contrast (placeholder)": rng.uniform(0.05, 0.35,
                                                        n_channels),
        }


# ---------------------------------------------------------------------------
# Base plumbing
# ---------------------------------------------------------------------------

class BaseView(QWidget):
    """A matplotlib-canvas view; subclasses draw in :meth:`_draw`."""

    title = "view"

    def __init__(self, recording: DemoRecording | None = None):
        super().__init__()
        self.recording = recording
        self.fig = Figure(constrained_layout=True)
        self.canvas = FigureCanvas(self.fig)
        self._theme = None
        self._dirty = True          # deferred first draw (hidden views)
        self._shown = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self._make_controls())
        lay.addWidget(self._make_canvas_host(), 1)
        self.refresh()

    # -- override points ---------------------------------------------------
    def _make_canvas_host(self) -> QWidget:
        """Widget that hosts the canvas (scrollable views override this)."""
        return self.canvas

    def _make_controls(self) -> QWidget:
        return QWidget()

    def refresh(self):
        """(Re)draw the figure for the current recording/theme.

        Hidden views (QStackedWidget shows one page at a time) defer
        drawing until they are shown — drawing at zero size would emit
        constrained_layout warnings.
        """
        if not self._shown and not self.isVisible():
            self._dirty = True
            return
        self._dirty = False
        self.fig.clear()
        if self._theme is not None:
            self.fig.patch.set_facecolor(self._theme.plot_bg)
        if self.recording is not None:
            self._draw()
        else:
            ax = self.fig.add_subplot(111)
            ax.text(0.5, 0.5, "no data loaded", ha="center", va="center")
        self.canvas.draw_idle()

    def showEvent(self, event):
        super().showEvent(event)
        self._shown = True
        if self._dirty:
            self._dirty = False
            self.refresh()

    def _draw(self):
        raise NotImplementedError

    def set_recording(self, recording):
        self.recording = recording
        self.refresh()

    def set_theme(self, theme):
        self._theme = theme
        self.refresh()


# ---------------------------------------------------------------------------
# Signal views (DrCell1's electrode view modes)
# ---------------------------------------------------------------------------

class SignalAllView(BaseView):
    """DrCell1 view 1: every electrode, a short (~1 s) time window."""

    title = "Signal — all electrodes (1 s)"

    def _make_controls(self):
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(4, 2, 4, 2)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        if self.recording:
            self.slider.setRange(0, max(int(self.recording.duration) - 1, 0))
        self.slider.setValue(0)
        self.slider.valueChanged.connect(lambda _: self.refresh())
        lay.addWidget(self.slider)
        return box

    def _draw(self):
        rec = self.recording
        win = 1.0  # seconds
        t0 = self.slider.value()
        i0, i1 = int(t0 * rec.fs), int((t0 + win) * rec.fs)
        for k, (r, c) in enumerate(ELECTRODE_GRID):
            ax = self.fig.add_subplot(8, 8, r * 8 + c + 1)
            ax.plot(rec.t[i0:i1], rec.raw[k, i0:i1], lw=0.3, color="#118ab2")
            ax.set_xticks([])
            ax.set_yticks([])
            for spine in ax.spines.values():
                spine.set_visible(False)
        self.fig.suptitle(f"all electrodes — {t0:d} s … {t0 + win:.0f} s",
                           fontsize=9)


class SignalRowsView(BaseView):
    """DrCell1 view 2 (generalised): electrodes as rows over the whole
    recording, vertically scrollable.

    DrCell1's ``radio_fouralltime`` showed 4 electrode rows and scrolled
    through the whole recording.  DrCell2 turns that page size into an
    explicit, documented and testable setting instead of an accident of
    the window height:

    * ``row_height_px`` — pixel height of one electrode row (default 80),
    * ``rows_visible``  — electrode rows visible at once (default 4,
      DrCell1's value; adjustable via a spinbox in the control row).

    The canvas always covers *all* electrodes (scroll/wheel through the
    entire recording); the viewport is fixed to exactly ``page_rows()``
    rows, so DrCell1's "4 electrodes visible, scrollable over all"
    behaviour is guaranteed at any window size.
    """

    title = "Signal — electrode rows (full recording)"

    #: DrCell1 ``radio_fouralltime``: 4 electrode rows visible per page.
    DEFAULT_ROWS_VISIBLE = 4
    #: Pixel height of one electrode row (readable trace + row label).
    DEFAULT_ROW_HEIGHT_PX = 80

    def __init__(self, recording: DemoRecording | None = None,
                 row_height_px: int = DEFAULT_ROW_HEIGHT_PX,
                 rows_visible: int = DEFAULT_ROWS_VISIBLE):
        self.row_height_px = int(row_height_px)
        self.rows_visible = int(rows_visible)
        super().__init__(recording)

    # -- explicit, testable page geometry ---------------------------------
    def page_rows(self) -> int:
        """Rows visible at once (``rows_visible``, clamped to N channels)."""
        if self.recording is not None:
            return min(self.rows_visible, self.recording.n_channels)
        return self.rows_visible

    def page_height(self) -> int:
        """Height of the visible page in px (``page_rows()`` rows)."""
        return self.row_height_px * self.page_rows()

    def set_rows_visible(self, rows: int):
        """Change how many electrode rows are visible at once (1..N)."""
        self.rows_visible = int(rows)
        self._apply_page_geometry()

    def _make_controls(self) -> QWidget:
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(4, 2, 4, 2)
        self.rows_spin = QSpinBox()
        n = self.recording.n_channels if self.recording is not None else 60
        self.rows_spin.setRange(1, max(int(n), 1))
        self.rows_spin.setValue(self.rows_visible)
        self.rows_spin.setPrefix("visible electrode rows: ")
        self.rows_spin.setToolTip(
            "DrCell1's radio_fouralltime showed 4 rows; this setting makes "
            "the page size explicit. The list itself always covers ALL "
            "electrodes and scrolls.")
        self.rows_spin.valueChanged.connect(self.set_rows_visible)
        lay.addWidget(self.rows_spin)
        return box

    def _make_canvas_host(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self._scroll = scroll
        if self.recording is not None:
            # all electrodes at row_height_px -> tall canvas, scrolled by Qt
            self.canvas.setMinimumHeight(self.row_height_px
                                         * self.recording.n_channels)
        scroll.setWidget(self.canvas)
        self._apply_page_geometry()
        return scroll

    def _apply_page_geometry(self):
        """Fix the viewport to exactly ``page_rows()`` rows (DrCell1: 4)."""
        scroll = getattr(self, "_scroll", None)
        if scroll is not None:
            scroll.setFixedHeight(self.page_height())

    def set_recording(self, recording):
        super().set_recording(recording)
        if recording is not None:
            self.canvas.setMinimumHeight(self.row_height_px
                                         * recording.n_channels)
            self.rows_spin.setRange(1, max(int(recording.n_channels), 1))
        self._apply_page_geometry()

    def _draw(self):
        rec = self.recording
        n_show = rec.n_channels
        for k in range(n_show):
            ax = self.fig.add_subplot(n_show, 1, k + 1)
            ax.plot(rec.t[::10], rec.raw[k, ::10], lw=0.25, color="#118ab2")
            ax.set_xlim(0, rec.duration)
            ax.set_xticks([])
            ax.set_yticks([])
            ax.set_ylabel(str(k + 1), rotation=0, fontsize=6,
                          ha="right", va="center")
            for spine in ax.spines.values():
                spine.set_visible(False)
        self.fig.get_axes()[-1].set_xticks(np.arange(0, rec.duration + 1, 5))
        self.fig.supxlabel("time [s]", fontsize=8)


class RasterView(BaseView):
    """Raster plot with burst / network-burst / spike-contrast / TSPE overlays."""

    title = "Raster + analysis overlays"

    def __init__(self, recording=None):
        self.overlays = {"bursts": True, "network_bursts": True,
                         "spike_contrast": True, "tspe": False}
        self._tspe = None
        super().__init__(recording)

    def set_overlays(self, overlays: dict):
        self.overlays.update(overlays)
        self.refresh()

    def _draw(self):
        rec = self.recording
        gs = self.fig.add_gridspec(3, 1, height_ratios=[3, 1.1, 1.1])
        ax = self.fig.add_subplot(gs[0])
        offsets = np.arange(rec.n_channels) + 1
        ax.eventplot(rec.spikes, colors="#118ab2", lineoffsets=offsets,
                     linelengths=0.85, linewidths=0.4)

        if self.overlays.get("bursts"):
            for ch, s0, s1 in rec.bursts:
                ax.plot([s0, s1], [ch + 1.45, ch + 1.45], lw=1.6,
                        color="#f4a300", solid_capstyle="butt")
        if self.overlays.get("network_bursts"):
            for s0, s1 in rec.network_bursts:
                ax.axvspan(s0, s1, color="#9b59b6", alpha=0.22, lw=0)
        ax.set_ylim(0, rec.n_channels + 1)
        ax.set_xlim(0, rec.duration)
        ax.set_ylabel("electrode")
        ax.grid(True, axis="x", alpha=0.4)

        # --- spike-contrast (placeholder: population-rate variability) ---
        if self.overlays.get("spike_contrast"):
            axc = self.fig.add_subplot(gs[1], sharex=ax)
            bins = np.arange(0, rec.duration, 0.05)
            counts = np.zeros(len(bins) - 1)
            for s in rec.spikes:
                counts += np.histogram(s, bins)[0]
            curve = counts / (counts.max() + 1e-9)
            axc.fill_between(bins[:-1], curve, color="#0c8599", alpha=0.8,
                             lw=0)
            axc.set_ylabel("S-C\n(placeholder)")
            axc.grid(True, alpha=0.4)

        # --- TSPE connectivity (placeholder matrix) ------------------------
        if self.overlays.get("tspe"):
            axt = self.fig.add_subplot(gs[2])
            if self._tspe is None:
                rng = np.random.default_rng(3)
                m = rng.random((12, 12)) * (rng.random((12, 12)) < 0.25)
                np.fill_diagonal(m, 0)
                self._tspe = m
            axt.imshow(self._tspe, cmap="viridis", aspect="auto",
                       interpolation="nearest")
            axt.set_ylabel("TSPE\n(placeholder)")
        self.fig.supxlabel("time [s]", fontsize=8)


class FeatureMapView(BaseView):
    """2-D colormap of a per-electrode feature on the MEA layout."""

    title = "Feature map (electrode-wise statistics)"

    def _make_controls(self):
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(4, 2, 4, 2)
        self.combo = QComboBox()
        if self.recording:
            self.combo.addItems(list(self.recording.features))
        self.combo.currentTextChanged.connect(lambda _: self.refresh())
        lay.addWidget(self.combo)
        return box

    def _draw(self):
        rec = self.recording
        name = self.combo.currentText() if hasattr(self, "combo") else ""
        if name not in rec.features:
            name = list(rec.features)[0]
        grid = np.full((8, 8), np.nan)
        for k, (r, c) in enumerate(ELECTRODE_GRID):
            grid[r, c] = rec.features[name][k]
        ax = self.fig.add_subplot(111)
        im = ax.imshow(grid, cmap="YlGnBu")
        self.fig.colorbar(im, ax=ax, shrink=0.85, label=name)
        ax.set_xticks(range(8))
        ax.set_yticks(range(8))
        ax.set_title("electrode-wise statistics", fontsize=9)


VIEW_CLASSES = [SignalAllView, SignalRowsView, RasterView, FeatureMapView]
