"""Central, always-visible recording views.

DrCell1 kept two electrode view modes below the tab row (plus one for
HD-MEA data).  DrCell2 generalises them into the **plot-style
registry** (``gui/plotstyles.py``) — one dropdown in the sidebar, one
entry per style:

* ``SignalAllView``  — raw signals, "all electrodes for 1 s"
                       (DrCell1 ``radio_allinone``)
* ``SignalRowsView`` — raw signals, electrode rows over the whole
                       recording, vertically scrollable
                       (DrCell1 ``radio_fouralltime``/HD mode generalised;
                       page = 4 visible rows by default — an explicit,
                       testable ``rows_visible``/``row_height_px`` setting)
* ``RasterView``     — spike raster with burst / network-burst
                       **result overlays** (one per computed variant,
                       e.g. ISI 100 ms vs 1000 ms)
* ``PairwiseSynchronyView`` — 2-D synchrony matrix, algorithm selectable
                       (Selinger CC, ISI-/SPIKE-distance, …)
* ``SpikeContrastView`` — the two spike-contrast diagrams: binned spike
                       train over time (optimal bin size) + curve over
                       bin size (different x-axis than the raster)
* ``GraphView``      — connectivity graph (TSPE) + complex network
                       measures and delays
* ``FeatureMapView`` — 2-D electrode-layout colormap of a feature

Views draw whatever recording the main window holds: the synthetic
:class:`DemoRecording` (``--demo``) or a real :class:`~drcell2.
analysis.drcell1_io.Recording` loaded from a DrCell ``_RAW.mat`` /
``_TS.mat`` file (round 2.1: real portation — both raw-signal views,
the raster, the synchrony matrices and the spike-contrast diagrams run
on real data; the electrode grid follows the recording's layout).
``set_results()`` / ``set_overlays()`` deliver computed feature
results; TS-only recordings draw the amplitude-stem "signal" that
``read_mat.m`` reconstructs (lazy, :mod:`drcell2.analysis.
drcell1_io`).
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
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

# Electrode geometry of the classic 60-electrode MCS MEA (8x8, corners off).
ELECTRODE_GRID = [
    (r, c) for r in range(8) for c in range(8)
    if not (r in (0, 7) and c in (0, 7))
]
N_CHANNELS = len(ELECTRODE_GRID)  # 60

#: colour per enabled overlay result (index = insertion order in the
#: result store); marker style encodes the result kind.
OVERLAY_PALETTE = ["#f4a300", "#9b59b6", "#e4572e", "#3aaed8",
                   "#59a14f", "#d37295", "#8d55b0", "#b8860b"]


def _layout_of(recording):
    """(layout, grid_shape) of a recording — demo or real."""
    layout = getattr(recording, "layout", None)
    if layout is not None and len(layout) == recording.n_channels:
        shape = getattr(recording, "grid_shape", None)
        if shape is None:
            rows = max(r for r, _c in layout) + 1
            cols = max(c for _r, c in layout) + 1
            shape = (rows, cols)
        return list(layout), tuple(shape)
    layout = list(ELECTRODE_GRID[:recording.n_channels])
    return layout, (8, 8)


def _data_note(recording) -> str:
    """Honest provenance label for plot titles."""
    kind = getattr(recording, "kind", "demo")
    if kind == "demo":
        return "synthetic demo recording"
    if kind == "raw":
        return "real RAW recording"
    if kind == "ts":
        return "real TS recording (amplitude stems)"
    return kind


# ---------------------------------------------------------------------------
# Synthetic demo recording
# ---------------------------------------------------------------------------

class DemoRecording:
    """Small synthetic MEA recording (raw traces + spikes + bursts).

    Sizes are deliberately tiny (30 s, 10 kHz, 60 channels) so the
    skeleton renders instantly even on weak hardware.  The baseline
    firing is sparse on purpose so that the two default burst variants
    (ISI_max = 100 ms vs 1000 ms) visibly differ when run from the
    Feature calculation tab.
    """

    def __init__(self, n_channels: int = N_CHANNELS, fs: int = 10_000,
                 duration_s: float = 30.0, seed: int = 7):
        self.fs = fs
        self.n_channels = n_channels
        self.duration = duration_s
        self.kind = "demo"
        self.path = ""
        self.t0 = 0.0
        self.full_duration = duration_s
        self.filter_applied = ""
        self.layout = list(ELECTRODE_GRID[:n_channels]) \
            if n_channels <= len(ELECTRODE_GRID) \
            else [(k // 8, k % 8) for k in range(n_channels)]
        self.grid_shape = (8, 8)
        rng = np.random.default_rng(seed)

        t = np.arange(int(duration_s * fs)) / fs
        self.t = t

        # --- spikes: sparse baseline + per-channel bursts + network bursts --
        base_rate = rng.uniform(0.2, 1.2, n_channels)          # Hz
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
    """A matplotlib-canvas view; subclasses draw in :meth:`_draw`.

    Views receive two pieces of state from the main window:

    * ``set_results(dict)`` — all computed :class:`~drcell2.gui.
      plotstyles.FeatureResult` objects (id -> result);
    * ``set_overlays(set)`` — ids of results that are enabled as
      overlays in the *currently active* style.  Additive views
      (raster, raw signals) draw all of them; single-result views
      (matrices, graphs) show the last enabled one.
    """

    title = "view"

    def __init__(self, recording: DemoRecording | None = None):
        super().__init__()
        self.recording = recording
        self.results: dict = {}
        self.enabled_overlays: set = set()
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

        Views that are not currently visible (the QStackedWidget shows
        one page at a time; a page can also be temporarily hidden)
        defer drawing until they are shown — drawing at zero size would
        emit constrained_layout warnings.
        """
        if not self.isVisible():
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

    def set_results(self, results: dict):
        self.results = results
        self.refresh()

    def set_overlays(self, enabled_ids):
        self.enabled_overlays = set(enabled_ids)
        self.refresh()

    # -- helpers ------------------------------------------------------------
    def _data_color(self, fallback="#118ab2") -> str:
        if self._theme is not None:
            return self._theme.plot_accent
        return fallback

    def _overlay_color(self, result_id: str) -> str:
        """Stable colour for a result (by insertion order in the store)."""
        ids = list(self.results.keys())
        try:
            idx = ids.index(result_id)
        except ValueError:
            idx = 0
        return OVERLAY_PALETTE[idx % len(OVERLAY_PALETTE)]

    def _enabled_results(self, kinds: tuple) -> list:
        """Enabled results of the given kinds, in store order."""
        return [self.results[rid] for rid in self.enabled_overlays
                if rid in self.results
                and self.results[rid].kind in kinds]

    def _last_enabled_result(self, kind: str):
        for rid in reversed(list(self.enabled_overlays)):
            res = self.results.get(rid)
            if res is not None and res.kind == kind:
                return res
        return None


# ---------------------------------------------------------------------------
# Feature computations on the *current* recording (real ports).
#
# These helpers power both the Feature-calculation run callbacks
# (gui/actions.py) and the views' fallback when no stored result exists.
# They run the ported analysis code (drcell2/analysis) on whatever
# recording is loaded — the synthetic demo or a real _RAW/_TS file.
# Only TSPE stays a labelled placeholder (port pending).
# ---------------------------------------------------------------------------

#: algorithm id -> (label, callable(trains, duration) -> matrix)
def _synchrony_computers():
    from drcell2.analysis import synchrony as _sync

    computers = {
        "selinger_cc": _sync.selinger_cc_matrix,
        "sttc": _sync.sttc_matrix,
    }
    try:
        import pyspike  # noqa: F401

        def _pyspike(measure):
            def compute(trains, duration):
                return _sync.pyspike_matrix(trains, duration, measure)
            return compute

        computers.update({
            "a_isi": _pyspike("isi"),
            "a_spike": _pyspike("spike"),
            "a_spike_sync": _pyspike("spike_sync"),
            "ari_spike": _pyspike("ari_spike"),
        })
    except ImportError:
        pass
    return computers


def demo_synchrony_matrix(recording, alg_id: str):
    """Synchrony matrix of the recording's spikes for one algorithm.

    Selinger CC, STTC and (when PySpike is installed) the ISI-/
    SPIKE-distance and SPIKE-sync matrices are real ports of the
    production implementations (mea-drug-effect-workflow / PySpike).
    Returns ``(matrix, is_real_computation)``; algorithms whose
    dependency is missing fall back to a seeded placeholder matrix
    (clearly labelled by the caller).
    """
    rec = recording
    computers = _synchrony_computers()
    if alg_id in computers:
        try:
            return computers[alg_id](rec.spikes, rec.duration), True
        except Exception:
            pass
    rng = np.random.default_rng(abs(hash(alg_id)) % (2 ** 31))
    a = rng.random((rec.n_channels, rec.n_channels))
    return (a + a.T) / 2, False


def demo_spike_contrast(recording) -> dict:
    """Spike-contrast curve — native port (Ciba et al.; see
    ``drcell2/analysis/spikecontrast.py``)."""
    from drcell2.analysis import spikecontrast

    return spikecontrast.spike_contrast_curve(recording.spikes,
                                              recording.duration)


def demo_tspe_graph(recording) -> dict:
    """Demo TSPE graph + network measures (random placeholder)."""
    rec = recording
    rng = np.random.default_rng(3)
    n = rec.n_channels
    m = rng.random((n, n)) * (rng.random((n, n)) < 0.12)
    np.fill_diagonal(m, 0)
    measures = {
        "mean degree": float((m > 0).sum(axis=1).mean()),
        "mean clustering coeff.": round(float(rng.uniform(0.1, 0.4)), 3),
        "mean path length": round(float(rng.uniform(1.8, 2.6)), 2),
        "mean delay [ms]": round(float(rng.uniform(2, 12)), 1),
        "density": round(float((m > 0).mean()), 3),
    }
    return {"matrix": m, "measures": measures}


# ---------------------------------------------------------------------------
# Raw-signal views (DrCell1's electrode view modes) + result overlays
# ---------------------------------------------------------------------------

class SignalAllView(BaseView):
    """DrCell1 view 1: every electrode, a short (~1 s) time window.

    Overlays: detected spikes (tick marks), bursts and network bursts
    (results of the Feature calculation tab).
    """

    title = "Raw signals — all electrodes (1 s)"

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

    def set_recording(self, recording):
        if recording is not None and hasattr(self, "slider"):
            self.slider.setRange(
                0, max(int(recording.duration) - 1, 0))
        super().set_recording(recording)

    def _draw(self):
        rec = self.recording
        win = 1.0  # seconds
        t0 = self.slider.value()
        i0, i1 = int(t0 * rec.fs), int((t0 + win) * rec.fs)
        color = self._data_color()
        bursts = self._enabled_results(("burst",))
        nbs = self._enabled_results(("network_burst",))
        show_spikes = any(
            self.results[rid].kind == "spikes"
            for rid in self.enabled_overlays if rid in self.results)
        layout, (n_rows, n_cols) = _layout_of(rec)
        legend = []
        for k in range(rec.n_channels):
            r, c = layout[k]
            ax = self.fig.add_subplot(n_rows, n_cols,
                                      r * n_cols + c + 1)
            ax.plot(rec.t[i0:i1], rec.raw[k, i0:i1], lw=0.3, color=color)
            if show_spikes:
                sp = rec.spikes[k]
                sp = sp[(sp >= t0) & (sp < t0 + win)]
                if len(sp):
                    ymax = np.max(rec.raw[k, i0:i1]) if i1 > i0 else 1
                    ax.plot(sp, np.full(len(sp), ymax),
                            marker="|", ls="none", color="#e4572e",
                            markersize=3, markeredgewidth=0.7)
            for res in bursts:
                for ch, s0, s1 in res.data:
                    if ch == k and s1 >= t0 and s0 <= t0 + win:
                        ax.axvspan(max(s0, t0), min(s1, t0 + win),
                                   color=self._overlay_color(res.id),
                                   alpha=0.45, lw=0)
                        legend.append((res, "burst"))
            for res in nbs:
                for s0, s1 in res.data:
                    if s1 >= t0 and s0 <= t0 + win:
                        for x in (max(s0, t0), min(s1, t0 + win)):
                            ax.axvline(x, color=self._overlay_color(res.id),
                                       lw=0.8, alpha=0.9)
                        legend.append((res, "network_burst"))
            ax.set_xticks([])
            ax.set_yticks([])
            for spine in ax.spines.values():
                spine.set_visible(False)
        self.fig.suptitle(f"all electrodes — {t0:d} s … {t0 + win:.0f} s",
                           fontsize=9)
        seen, handles = set(), []
        for res, _kind in legend:
            if res.id not in seen:
                seen.add(res.id)
                handles.append(Patch(facecolor=self._overlay_color(res.id),
                                     label=res.label))
        if handles:
            self.fig.legend(handles=handles, loc="upper right",
                            fontsize=6, frameon=False)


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

    title = "Raw signals — electrode rows (full recording)"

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
        color = self._data_color()
        bursts = self._enabled_results(("burst",))
        nbs = self._enabled_results(("network_burst",))
        show_spikes = any(
            self.results[rid].kind == "spikes"
            for rid in self.enabled_overlays if rid in self.results)
        # adaptive decimation: ~4000 points per row keeps real
        # recordings (10 kHz * minutes) interactive
        n_samples = rec.raw.shape[1] if rec.raw is not None else \
            int(rec.duration * rec.fs)
        step = max(1, int(n_samples // 4000) or 1)
        handles = []
        for k in range(n_show):
            ax = self.fig.add_subplot(n_show, 1, k + 1)
            ax.plot(rec.t[::step], rec.raw[k, ::step], lw=0.25,
                    color=color)
            ax.set_xlim(0, rec.duration)
            ax.set_xticks([])
            ax.set_yticks([])
            ax.set_ylabel(str(k + 1), rotation=0, fontsize=6,
                          ha="right", va="center")
            if show_spikes and len(rec.spikes[k]):
                ax.plot(rec.spikes[k],
                        np.full(len(rec.spikes[k]), rec.raw[k].max()),
                        marker="|", ls="none", color="#e4572e",
                        markersize=2.5, markeredgewidth=0.5)
            for res in bursts:
                for ch, s0, s1 in res.data:
                    if ch == k:
                        ax.axvspan(s0, s1,
                                   color=self._overlay_color(res.id),
                                   alpha=0.45, lw=0)
            for res in nbs:
                for s0, s1 in res.data:
                    for x in (s0, s1):
                        ax.axvline(x, color=self._overlay_color(res.id),
                                   lw=0.6, alpha=0.8)
            for spine in ax.spines.values():
                spine.set_visible(False)
        # one legend entry per enabled result
        for res in bursts + nbs:
            handles.append(Patch(facecolor=self._overlay_color(res.id),
                                 label=res.label))
        if handles:
            self.fig.get_axes()[0].legend(
                handles=handles, loc="upper right", fontsize=5,
                frameon=False, ncol=max(len(handles), 1))
        self.fig.get_axes()[-1].set_xticks(np.arange(0, rec.duration + 1, 5))
        self.fig.supxlabel("time [s]", fontsize=8)


# ---------------------------------------------------------------------------
# Raster view
# ---------------------------------------------------------------------------

class RasterView(BaseView):
    """Spike raster with burst / network-burst *result* overlays.

    Each enabled result (e.g. "Bursts, ISI_max = 100 ms" vs
    "… 1000 ms", or several network-burst variants) gets its own
    colour; bursts are drawn as tick markers above each electrode row,
    network bursts as background bands.  This replaces round 1's fixed
    four-overlay checkbox set: an algorithm with different parameters
    is a different result, and the same algorithm run twice with
    different parameters produces two comparable overlays.
    """

    title = "Raster plot"

    def _draw(self):
        rec = self.recording
        ax = self.fig.add_subplot(111)
        offsets = np.arange(rec.n_channels) + 1
        ax.eventplot(rec.spikes, colors=self._data_color(),
                     lineoffsets=offsets, linelengths=0.85, linewidths=0.4)

        bursts = self._enabled_results(("burst",))
        nbs = self._enabled_results(("network_burst",))
        for res in nbs:
            color = self._overlay_color(res.id)
            for s0, s1 in res.data:
                ax.axvspan(s0, s1, color=color, alpha=0.18, lw=0)
        for res in bursts:
            color = self._overlay_color(res.id)
            for ch, s0, s1 in res.data:
                ax.plot([s0, s1], [ch + 1.45, ch + 1.45],
                        lw=1.6, color=color, solid_capstyle="butt")
        handles = []
        for res in nbs:
            handles.append(Patch(facecolor=self._overlay_color(res.id),
                                 alpha=0.35, label=res.label))
        for res in bursts:
            handles.append(Line2D([0], [0], color=self._overlay_color(res.id),
                                 lw=2, label=res.label))
        if handles:
            ax.legend(handles=handles, loc="upper right", fontsize=6,
                      frameon=False)
        ax.set_ylim(0, rec.n_channels + 2)
        ax.set_xlim(0, rec.duration)
        ax.set_ylabel("electrode")
        ax.set_xlabel("time [s]")
        ax.grid(True, axis="x", alpha=0.4)
        ax.set_title("spike raster — one overlay per computed detection "
                     "variant", fontsize=8)


# ---------------------------------------------------------------------------
# Pairwise synchrony (matrix)
# ---------------------------------------------------------------------------

class PairwiseSynchronyView(BaseView):
    """2-D matrix of a pairwise synchrony measure.

    The measure is selected in the control row (Manuel: "pairwise-
    synchrony (select the algorithm such as selinger CC or ISI-distance
    etc.)").  When the Feature calculation tab has produced a result for
    the selected measure, that stored result is shown; otherwise a demo
    placeholder matrix is rendered (clearly labelled).
    """

    title = "Pairwise synchrony (matrix)"

    #: (algorithm id, label, implemented as demo?) — the mea-drug-effect-
    #: workflow measure list (lib/features/synchrony_measures.py).
    ALGORITHMS = (
        ("selinger_cc", "Selinger CC (binned corrcoef)", True),
        ("a_isi", "ISI-distance (PySpike, port pending)", False),
        ("a_spike", "SPIKE-distance (PySpike, port pending)", False),
        ("a_spike_sync", "SPIKE-sync (PySpike, port pending)", False),
        ("ari_spike", "ARI-SPIKE (port pending)", False),
        ("sttc", "STTC (port pending)", False),
    )

    def _make_controls(self):
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(4, 2, 4, 2)
        self.combo = QComboBox()
        for alg_id, label, _impl in self.ALGORITHMS:
            self.combo.addItem(label, alg_id)
        self.combo.currentIndexChanged.connect(lambda _: self.refresh())
        lay.addWidget(self.combo)
        return box

    @property
    def algorithm(self) -> str:
        return self.combo.currentData() if hasattr(self, "combo") else \
            self.ALGORITHMS[0][0]

    def _demo_matrix(self, alg_id: str):
        return demo_synchrony_matrix(self.recording, alg_id)

    def _draw(self):
        alg_id = self.algorithm
        label = {a: l for a, l, _ in self.ALGORITHMS}[alg_id]
        res = self._last_enabled_result("synchrony")
        if res is not None and res.data.get("algorithm") == alg_id:
            matrix = res.data["matrix"]
            is_real = res.data.get("real", False)
            note = f"stored result: {res.label}"
        else:
            matrix, is_real = self._demo_matrix(alg_id)
            note = (f"computed from {_data_note(self.recording).lower()}"
                    if is_real else
                    "placeholder (algorithm port pending)")
        ax = self.fig.add_subplot(111)
        im = ax.imshow(matrix, cmap="viridis", vmin=0, vmax=1,
                       interpolation="nearest")
        self.fig.colorbar(im, ax=ax, shrink=0.85)
        ax.set_title(f"{label} — {note}", fontsize=8)
        ax.set_xlabel("electrode")
        ax.set_ylabel("electrode")


# ---------------------------------------------------------------------------
# Spike-contrast
# ---------------------------------------------------------------------------

class SpikeContrastView(BaseView):
    """Spike-contrast: the two diagrams of Manuel's method.

    Manuel: "note that spike-contrast has two diagrams, one is the
    binned spiketrain over time (using the optimal bin size) — so this
    fits to the rasterplot, and one is the synchrony curve over bin
    size — so this has a different x axis than the rasterplot."

    Top: binned population spike train at the optimal bin size (same
    x-axis as the raster).  Bottom: the curve over bin size with the
    optimum marked.  In this skeleton both are demo placeholders (the
    real Spike-Contrast numerics are ported in a later round).
    """

    title = "Spike-contrast"

    def _demo_data(self) -> dict:
        return demo_spike_contrast(self.recording)

    def _draw(self):
        res = self._last_enabled_result("spike_contrast")
        if res is not None:
            data, note = res.data, f"stored result: {res.label}"
        else:
            data, note = self._demo_data(), \
                f"computed from {_data_note(self.recording).lower()}"
        gs = self.fig.add_gridspec(2, 1, height_ratios=[1.4, 1])
        ax1 = self.fig.add_subplot(gs[0])
        ax1.fill_between(data["rate_bins"], data["rate"], lw=0,
                         color=self._data_color(), alpha=0.8)
        ax1.set_ylabel("spikes / bin")
        ax1.set_xlabel("time [s]")
        ax1.set_title(f"binned spike train — optimal bin "
                      f"{data['opt_bin_ms']:.0f} ms — {note}", fontsize=8)
        ax1.grid(True, alpha=0.4)
        ax2 = self.fig.add_subplot(gs[1])
        ax2.plot(data["bin_sizes_ms"], data["curve"], marker="o", ms=2.5,
                 lw=1, color=self._data_color())
        ax2.axvline(data["opt_bin_ms"], color="#e4572e", lw=1, ls="--")
        ax2.set_xscale("log")
        ax2.set_xlabel("bin size [ms]")
        ax2.set_ylabel("Spike-contrast S(Δ)")
        ax2.grid(True, alpha=0.4, which="both")


# ---------------------------------------------------------------------------
# Connectivity graph (TSPE) + network measures
# ---------------------------------------------------------------------------

class GraphView(BaseView):
    """Connectivity graph view: TSPE now, other graph algorithms later.

    Manuel: "for tspe, it is an entirely different plot as it is a
    graph … and also display complex network measures and delay etc."

    Left: adjacency matrix (demo placeholder).  Right: complex network
    measures (degree, clustering, path length, …) and delays — demo
    values, clearly labelled, until the TSPE + bctpy ports land.
    """

    title = "Connectivity graph (TSPE)"

    ALGORITHMS = (("tspe", "TSPE (Total Spiking Probability Edges)"),)

    def _make_controls(self):
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(4, 2, 4, 2)
        self.combo = QComboBox()
        for alg_id, label in self.ALGORITHMS:
            self.combo.addItem(label, alg_id)
        self.combo.currentIndexChanged.connect(lambda _: self.refresh())
        lay.addWidget(self.combo)
        return box

    def _demo_data(self) -> dict:
        return demo_tspe_graph(self.recording)

    def _draw(self):
        res = self._last_enabled_result("graph")
        if res is not None:
            data, note = res.data, f"stored result: {res.label}"
        else:
            data, note = self._demo_data(), \
                "demo placeholder (numerics pending port)"
        gs = self.fig.add_gridspec(1, 2, width_ratios=[1.3, 1])
        ax = self.fig.add_subplot(gs[0])
        im = ax.imshow(data["matrix"], cmap="magma", interpolation="nearest")
        self.fig.colorbar(im, ax=ax, shrink=0.8)
        ax.set_title(f"{self.combo.currentText()} — {note}", fontsize=8)
        ax.set_xlabel("target electrode")
        ax.set_ylabel("source electrode")
        axm = self.fig.add_subplot(gs[1])
        axm.axis("off")
        rows = list(data["measures"].items())
        table = axm.table(
            cellText=[[f"{v}"] for _k, v in rows],
            rowLabels=[k for k, _v in rows],
            colLabels=["value"], loc="center", cellLoc="center")
        table.auto_set_font_size(False)
        table.set_fontsize(8)
        table.scale(1, 1.4)
        axm.set_title("complex network measures (demo)", fontsize=8)


# ---------------------------------------------------------------------------
# Feature map
# ---------------------------------------------------------------------------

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

    def set_recording(self, recording):
        if recording is not None and hasattr(self, "combo"):
            current = self.combo.currentText()
            self.combo.blockSignals(True)
            self.combo.clear()
            self.combo.addItems(list(recording.features))
            if current in list(recording.features):
                self.combo.setCurrentText(current)
            self.combo.blockSignals(False)
        super().set_recording(recording)

    def _draw(self):
        rec = self.recording
        name = self.combo.currentText() if hasattr(self, "combo") else ""
        if name not in rec.features:
            name = list(rec.features)[0]
        layout, (n_rows, n_cols) = _layout_of(rec)
        grid = np.full((n_rows, n_cols), np.nan)
        for k in range(rec.n_channels):
            r, c = layout[k]
            grid[r, c] = rec.features[name][k]
        ax = self.fig.add_subplot(111)
        im = ax.imshow(grid, cmap="YlGnBu")
        self.fig.colorbar(im, ax=ax, shrink=0.85, label=name)
        ax.set_xticks(range(n_cols))
        ax.set_yticks(range(n_rows))
        ax.set_title("electrode-wise statistics", fontsize=9)
