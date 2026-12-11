"""Extensible action registry: tabs hold buttons, buttons open pop-ups.

This is the extension pattern Manuel asked for: the tab pages themselves
stay sparse (one button per analysis/step, grouped by section), and every
button opens a dialogue that carries the detailed parameters.  Adding a
new algorithm therefore means:

1. add one :class:`ParamSpec` list + optional ``run`` callable,
2. register it with :func:`register` — the button appears in its tab,
   filtered by the active Neuron/Cardio mode.

No tab layout has to be touched.  ``run`` callbacks are placeholders in
this skeleton (they log to the status bar and, for the Feature
calculation tab, hand demo results to the recording view); real
implementations will call the ported analysis functions and hand
results to the views the same way.

Round-2 additions:

* the former "Postprocessing" tab is now **Feature calculation**
  (Manuel's request — the tab computes features);
* actions may be ``plottable``: the tab page renders a small "plot"
  checkbox next to their button.  When ticked, the run result is sent
  to the *currently active* recording view (see ``MainWindow.
  add_result`` in ``gui/app.py``);
* burst / network-burst detection variants are generated from the
  detection-variant registry (``gui/detection.py``) — one button per
  variant (ISI 100 ms / ISI 1000 ms defaults + custom parameters),
  each plottable.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QSpinBox,
    QVBoxLayout,
)

from .plotstyles import FeatureResult
from .views import (
    demo_spike_contrast,
    demo_synchrony_matrix,
    demo_tspe_graph,
)


@dataclass(frozen=True)
class ParamSpec:
    """One parameter of an action dialogue."""

    key: str
    label: str
    kind: str = "float"          # float | int | bool | choice | str
    default: object = None
    choices: tuple = ()          # for kind == 'choice'
    minimum: float | None = None
    maximum: float | None = None
    unit: str = ""

    def make_widget(self):
        if self.kind == "float":
            w = QDoubleSpinBox()
            w.setDecimals(3)
            if self.minimum is not None:
                w.setMinimum(self.minimum)
            if self.maximum is not None:
                w.setMaximum(self.maximum)
            w.setValue(float(self.default))
        elif self.kind == "int":
            w = QSpinBox()
            if self.minimum is not None:
                w.setMinimum(int(self.minimum))
            if self.maximum is not None:
                w.setMaximum(int(self.maximum))
            w.setValue(int(self.default))
        elif self.kind == "bool":
            w = QCheckBox()
            w.setChecked(bool(self.default))
        elif self.kind == "choice":
            w = QComboBox()
            w.addItems(list(self.choices))
            if self.default in self.choices:
                w.setCurrentText(str(self.default))
        else:
            w = QLineEdit(str(self.default))
        return w

    def value(self, widget):
        if self.kind == "float":
            return widget.value()
        if self.kind == "int":
            return widget.value()
        if self.kind == "bool":
            return widget.isChecked()
        if self.kind == "choice":
            return widget.currentText()
        return widget.text()


@dataclass
class ActionSpec:
    """One button in one tab, opening one pop-up."""

    id: str
    title: str
    tab: str
    description: str = ""
    modes: tuple = ("neuron", "cardio")   # which modes show the button
    params: tuple = ()                    # tuple[ParamSpec]
    run: object | None = None            # callable(params, context) -> str|None
    big: bool = False                     # styled as DrCell1 "big" button
    section: str = "General"
    #: round 2: show a "plot" checkbox next to the button; when ticked,
    #: the run result is drawn into the currently active recording view.
    plottable: bool = False

    def dialog(self, parent=None, context=None) -> "ActionDialog":
        return ActionDialog(self, parent, context=context)


class ActionDialog(QDialog):
    """The pop-up: description, parameter form, Run/Close buttons."""

    def __init__(self, spec: ActionSpec, parent=None, context=None):
        super().__init__(parent)
        self.spec = spec
        self.context = context or {}
        self.setWindowTitle(spec.title)
        self.setMinimumWidth(380)
        lay = QVBoxLayout(self)
        if spec.description:
            desc = QLabel(spec.description)
            desc.setWordWrap(True)
            lay.addWidget(desc)
        form = QFormLayout()
        self.widgets = {}
        for p in spec.params:
            w = p.make_widget()
            self.widgets[p.key] = (p, w)
            suffix = f" [{p.unit}]" if p.unit else ""
            form.addRow(p.label + suffix, w)
        lay.addLayout(form)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Close)
        self.run_btn = buttons.addButton("Run", QDialogButtonBox.ButtonRole.AcceptRole)
        self.run_btn.setObjectName("RunButton")
        self.run_btn.clicked.connect(self._run)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def values(self) -> dict:
        return {k: p.value(w) for k, (p, w) in self.widgets.items()}

    def _run(self):
        params = self.values()
        if self.spec.run is not None:
            message = self.spec.run(params, context=self.context)
            if message:
                self.status_message = message
        self.accept()


# ---------------------------------------------------------------------------
# The registry
# ---------------------------------------------------------------------------

TABS = ["Data", "Preprocessing", "Spike Detection", "Spike Sorting",
        "Feature calculation", "Export", "Tools"]

_REGISTRY: dict[str, ActionSpec] = {}
_ORDER: list[str] = []


def register(spec: ActionSpec) -> ActionSpec:
    if spec.id in _REGISTRY:
        # re-registration (e.g. re-import) must not duplicate the button
        _ORDER.remove(spec.id)
    _REGISTRY[spec.id] = spec
    _ORDER.append(spec.id)
    return spec


def actions_for(tab: str | None = None, mode: str = "neuron") -> list[ActionSpec]:
    out = []
    for aid in _ORDER:
        spec = _REGISTRY[aid]
        if tab is not None and spec.tab != tab:
            continue
        if mode not in spec.modes:
            continue
        out.append(spec)
    return out


def all_actions() -> list[ActionSpec]:
    return [_REGISTRY[a] for a in _ORDER]


def action_by_id(action_id: str) -> ActionSpec | None:
    return _REGISTRY.get(action_id)


# ---------------------------------------------------------------------------
# Placeholder run callbacks
# ---------------------------------------------------------------------------

def _log_run(name):
    def run(params, context):  # noqa: ANN001
        pretty = ", ".join(f"{k}={v}" for k, v in params.items())
        return f"{name}: ran (skeleton) with {pretty or 'no parameters'}"
    return run


# ---------------------------------------------------------------------------
# Real run callbacks (round 2.1): data import, preprocessing, spike
# detection — the ported DrCell1 path (drcell2/analysis).
# Burst / network-burst variants come from gui/detection.py.
# ---------------------------------------------------------------------------

def _recording_of(context):
    window = (context or {}).get("window")
    return window, getattr(window, "recording", None)


def _parse_channels(text: str, n_total: int | None = None):
    """'1-16, 20, 24' (1-based) -> 0-based indices; '' -> None."""
    text = (text or "").strip()
    if not text:
        return None
    out = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            lo, hi = part.split("-", 1)
            out.extend(range(int(lo) - 1, int(hi)))
        else:
            out.append(int(part) - 1)
    out = sorted(set(out))
    if n_total is not None:
        out = [i for i in out if 0 <= i < n_total]
    return out or None


def _run_import(params, context):
    """Load a DrCell _RAW.mat / _TS.mat file (real portation path)."""
    from drcell2.analysis import drcell1_io

    window, _ = _recording_of(context)
    path = (params.get("path") or "").strip()
    if not path:
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getOpenFileName(
            window, "Import DrCell recording", "",
            "DrCell recordings (*_RAW.mat *_TS.mat *.mat);;All files (*)")
        if not path:
            return "Import cancelled"
    t_start = float(params.get("time_start_s", 0.0) or 0.0)
    t_end = float(params.get("time_end_s", 0.0) or 0.0)
    time_range = (t_start, t_end) if t_end > t_start else None
    channels = _parse_channels(params.get("channels", ""))

    try:
        rec = drcell1_io.read_drcell_mat(path, time_range=time_range,
                                         channels=channels)
    except FileNotFoundError:
        return f"Import failed: file not found — {path}"
    except Exception as exc:                      # noqa: BLE001
        return f"Import failed: {exc}"

    window.set_recording(rec)
    n_spikes = sum(len(s) for s in rec.spikes)
    part = (f", window {t_start:g}-{t_end:g} s"
            f" (of {rec.full_duration:.0f} s)"
            if rec.t0 > 0 or (time_range and t_end < rec.full_duration)
            else "")
    ch_part = f", {len(channels)} of the file's channels" \
        if channels else ""
    return (f"Loaded {rec.name}: {rec.n_channels} electrodes, "
            f"{rec.fs / 1000:.1f} kHz, {rec.duration:.0f} s"
            f"{part}{ch_part} — {rec.kind.upper()} file, "
            f"{n_spikes} spikes stored")


def _run_filter(params, context):
    """DrCell1 default preprocessing: causal Chebyshev-II high-pass."""
    from drcell2.analysis import filtering

    window, rec = _recording_of(context)
    if rec is None:
        return "Filter: no recording loaded"
    if not params.get("enable", True):
        return "Filter: disabled — nothing changed"
    try:
        rec.raw = filtering.cheby2_highpass(
            rec.raw, rec.fs, float(params.get("f_edge", 50.0)))
    except Exception as exc:                      # noqa: BLE001
        return f"Filter failed: {exc}"
    rec.filter_applied = filtering.DRCELL_FILTER_NAME
    window.refresh_views()
    return (f"Filtered ({rec.filter_applied}, {params.get('f_edge', 50):g} Hz "
            f"high-pass, causal) — {rec.name}")


def _run_threshold_detection(params, context):
    """DrCell1 spike detection: thresholds + crossing runs (real port)."""
    from drcell2.analysis import spikedetection

    window, rec = _recording_of(context)
    if rec is None:
        return "Spike detection: no recording loaded"
    if rec.raw is None and not rec.has_raw:
        return "Spike detection: recording has no raw signal"
    polarity = params.get("polarity", "negative")
    multiplier = float(params.get("threshold", 5.0))
    try:
        thresholds, col_rms, check = spikedetection.calculate_threshold(
            rec.raw, rec.fs, multiplier=multiplier)
        spikes, amplitudes = spikedetection.detect_spikes_threshold(
            rec.raw, rec.fs, thresholds, polarity=polarity)
    except Exception as exc:                      # noqa: BLE001
        return f"Spike detection failed: {exc}"

    rec.spikes = spikes
    rec.amplitudes = amplitudes
    rec.features = rec._basic_features()
    n_spikes = sum(len(s) for s in spikes)
    active = sum(1 for s in spikes if len(s) > 0)
    result = FeatureResult(
        id="spikes.threshold", label="Spikes (threshold detection)",
        kind="spikes", data=spikes,
        source=f"DrCell1 threshold port, factor {multiplier:g}, "
               f"polarity {polarity}")
    window.add_result(result, plot_into_view=bool(
        (context or {}).get("plot_into_view")))
    return (f"Spike detection: {n_spikes} spikes on {active}/"
            f"{rec.n_channels} electrodes "
            f"(threshold factor {multiplier:g}, polarity {polarity}; "
            f"{int(check.sum())} electrodes with spike-free noise "
            f"windows; golden-file validation pending)")


def _make_sync_run(alg_id: str, label: str):
    def run(params, context):
        window, rec = _recording_of(context)
        if rec is None:
            return f"Synchrony ({label}): no recording loaded"
        matrix, is_real = demo_synchrony_matrix(rec, alg_id)
        result = FeatureResult(
            id=f"sync.{alg_id}",
            label=f"Synchrony — {label}",
            kind="synchrony",
            data={"algorithm": alg_id, "matrix": matrix, "real": is_real},
            source=("ported production implementation on "
                    f"{getattr(rec, 'kind', '?')} recording"
                    if is_real else "placeholder — port pending"))
        window.add_result(result, plot_into_view=bool(
            (context or {}).get("plot_into_view")))
        if is_real:
            return (f"Synchrony ({label}): computed on the loaded "
                    f"recording ({getattr(rec, 'kind', '?')} data; "
                    f"golden-file validation pending)")
        return (f"Synchrony ({label}): placeholder — measure not "
                f"ported yet")
    return run


def _run_spike_contrast(params, context):
    window, rec = _recording_of(context)
    if rec is None:
        return "Spike-contrast: no recording loaded"
    data = demo_spike_contrast(rec)
    result = FeatureResult(
        id="spike_contrast",
        label="Spike-contrast",
        kind="spike_contrast",
        data=data,
        source=f"native Spike-Contrast port on {rec.kind} recording "
               f"(Ciba et al.; elephant cross-check pending)")
    window.add_result(result, plot_into_view=bool(
        (context or {}).get("plot_into_view")))
    return (f"Spike-contrast: S_max = {data['s_max']:.4f} at "
            f"{data['opt_bin_ms']:.0f} ms "
            f"({data['n_spikes']} spikes; elephant cross-check pending)")


def _run_tspe(params, context):
    window = (context or {}).get("window")
    recording = getattr(window, "recording", None)
    if recording is None:
        return "TSPE: no recording loaded"
    data = demo_tspe_graph(recording)
    result = FeatureResult(
        id="graph.tspe",
        label="Connectivity — TSPE",
        kind="graph",
        data=data,
        source="demo run (random graph placeholder — TSPE port pending)")
    window.add_result(result, plot_into_view=bool(
        (context or {}).get("plot_into_view")))
    return ("TSPE connectivity: computed (demo random-graph placeholder — "
            "real TSPE + network measures pending port)")


# ---------------------------------------------------------------------------
# The skeleton's action catalogue
# ---------------------------------------------------------------------------

#: the measure list of mea-drug-effect-workflow
#: (lib/features/synchrony_measures.py::MEASURES).
SYNC_MEASURES = (
    ("selinger_cc", "Selinger CC"),
    ("a_isi", "ISI-distance (A-ISI)"),
    ("a_spike", "SPIKE-distance (A-SPIKE)"),
    ("a_spike_sync", "SPIKE-sync"),
    ("ari_spike", "ARI-SPIKE"),
    ("sttc", "STTC"),
)

register(ActionSpec(
    id="data.import",
    title="Import recording…",
    tab="Data",
    section="Import",
    description="Load a DrCell _RAW.mat / _TS.mat file (round 2.1: real "
                "portation of read_mat.m — both MATLAB v7 and v7.3/HDF5 "
                "files, optional time window / channel subset for large "
                "RAW files; TS files reconstruct the amplitude-stem "
                "signal like DrCell1). Vendor formats (Axion .spk, MCS "
                ".h5, 3Brain .brw) are converted to DrCell format first "
                "(Conversion section).",
    params=(
        ParamSpec("path", "File path (empty = file dialog)", "str", ""),
        ParamSpec("time_start_s", "Window start (RAW, 0 = beginning)",
                  "float", 0.0, minimum=0.0, unit="s"),
        ParamSpec("time_end_s", "Window end (RAW, 0 = whole file)",
                  "float", 0.0, minimum=0.0, unit="s"),
        ParamSpec("channels", "Channels, 1-based (empty = all; e.g. "
                              "'1-16, 20')", "str", ""),
    ),
    run=_run_import,
    big=True,
))

register(ActionSpec(
    id="data.convert_axion",
    title="Convert Axion files…",
    tab="Data",
    section="Conversion",
    description="Convert Axion .spk/.raw (AxIS CSV) files to the DrCell "
                "TS/RAW format (port of axion_spk2TS.m / axion24well_csv2TS.m).",
    params=(ParamSpec("wells", "Wells to convert", "str", "all"),),
    run=_log_run("Axion conversion"),
))

register(ActionSpec(
    id="data.split",
    title="Split raw file…",
    tab="Data",
    section="Conversion",
    description="Split long raw recordings into equal-length .mat files.",
    params=(ParamSpec("minutes", "Segment length", "float", 5.0,
                      minimum=0.1, unit="min"),),
    run=_log_run("Split raw file"),
))

register(ActionSpec(
    id="prep.filter",
    title="Filter signal…",
    tab="Preprocessing",
    section="Filtering",
    description="DrCell1's default preprocessing (bandstop.m): causal "
                "Chebyshev-II order-3 high-pass, 20 dB stopband, at the "
                "cut-off (GUI default 50 Hz) — applied to the loaded raw "
                "signal in place. Round 2.1: real port "
                "(scipy cheby2 + sosfilt, no filtfilt).",
    params=(
        ParamSpec("enable", "Enable filter", "bool", True),
        ParamSpec("f_edge", "High-pass cut-off", "float", 50.0,
                  minimum=0.1, maximum=5000.0, unit="Hz"),
    ),
    run=_run_filter,
    big=True,
))

register(ActionSpec(
    id="prep.bad_channels",
    title="Manage bad electrodes…",
    tab="Preprocessing",
    section="Electrodes",
    description="Invert, zero (clear) or exclude electrodes from analysis.",
    params=(ParamSpec("electrodes", "Electrode numbers (comma-sep.)", "str", ""),
            ParamSpec("action", "Action", "choice", "Exclude",
                      ("Exclude", "Invert", "Clear"))),
    run=_log_run("Bad electrodes"),
))

register(ActionSpec(
    id="spike.drcell_threshold",
    title="DrCell threshold detection…",
    tab="Spike Detection",
    section="Detection",
    description="Nick et al. (2013) detection (round 2.1: real port of "
                "calculateThreshold.m + spikedetection.m): per-electrode "
                "RMS threshold from spike-free noise windows (auto window "
                "search, 5 µs..55 ms windows of < 5 std), then contiguous "
                "below-threshold runs with the spike time at the run "
                "minimum. Overwrites the recording's spikes. Dynamic "
                "thresholds: port pending.",
    params=(
        ParamSpec("threshold", "Threshold factor", "float", 5.0, minimum=1.0),
        ParamSpec("polarity", "Polarity", "choice", "negative",
                  ("negative", "positive", "both")),
    ),
    run=_run_threshold_detection,
    big=True,
    modes=("neuron",),
))

register(ActionSpec(
    id="spike.sttw",
    title="STTW / SWTTEO — bare (Lieb et al. 2017)…",
    tab="Spike Detection",
    section="Detection",
    description="Bare stationary-wavelet Teager-energy-operator detection. "
                "Wavelet, decomposition level and smoothing follow the "
                "published parameters (Lieb, Stark & Thielemann 2017, "
                "J Neural Eng 14:036013): sym5, 2 levels, 1.3 ms Hamming "
                "smoothing, no window normalisation. The paper leaves the "
                "real-data threshold rule open — the noise-based threshold "
                "factor is lab-tuned (DrCell1 testfoo.m; see "
                "docs/sttw-check.md).",
    params=(
        ParamSpec("wavelet", "Wavelet", "choice", "sym5",
                  ("sym4", "sym5", "sym7", "db7", "coif4")),
        ParamSpec("level", "SWT decomposition level", "int", 2,
                  minimum=1, maximum=5),
        ParamSpec("smooth_ms", "TEO smoothing window", "float", 1.3,
                  minimum=0.0, unit="ms"),
        ParamSpec("threshold_fac", "Threshold factor (lab-tuned)", "float",
                  1.11e3, minimum=0.0),
    ),
    run=_log_run("STTW/SWTTEO detection (bare, paper parameters)"),
    modes=("neuron",),
))

register(ActionSpec(
    id="spike.combined",
    title="Combined detection (threshold + STTW, lab-tuned)…",
    tab="Spike Detection",
    section="Detection",
    description="DrCell1's default ensemble: a spike counts only if it is "
                "found by BOTH the Nick et al. (2013) threshold detection "
                "and the STTW/SWTTEO detection (intersection of the two "
                "spike-position sets). This combined mode is lab-tuned and "
                "is NOT the method of Lieb et al. 2017 — the paper "
                "proposes neither count-matching nor intersection "
                "(details: docs/sttw-check.md).",
    params=(
        ParamSpec("threshold", "DrCell threshold factor", "float", 5.0,
                  minimum=1.0),
        ParamSpec("wavelet", "Wavelet", "choice", "sym5",
                  ("sym4", "sym5", "sym7", "db7", "coif4")),
        ParamSpec("level", "SWT decomposition level", "int", 2,
                  minimum=1, maximum=5),
        ParamSpec("smooth_ms", "TEO smoothing window", "float", 1.3,
                  minimum=0.0, unit="ms"),
    ),
    run=_log_run("Combined (threshold + STTW) detection"),
    modes=("neuron",),
))

register(ActionSpec(
    id="spike.cardio_beats",
    title="Cardio beat detection…",
    tab="Spike Detection",
    section="Detection",
    description="Cardiomyocyte field-potential beat detection "
                "(port of the Cardio QuickAnalysis routines).",
    params=(ParamSpec("min_rate", "Minimum beat rate", "float", 10.0,
                      unit="1/min"),),
    run=_log_run("Cardio beat detection"),
    modes=("cardio",),
))

register(ActionSpec(
    id="sort.automatic",
    title="Automated spike sorting (placeholder)…",
    tab="Spike Sorting",
    section="Sorting",
    description="Placeholder for a fully automated sorter. Recommended "
                "candidates for DrCell2: SpikeInterface wrappers around "
                "established sorters (e.g. Tridesclous, MountainSort4, "
                "SpyKING CIRCUS 2) — all well-established and unsupervised.",
    params=(ParamSpec("sorter", "Sorter", "choice", "tridesclous",
                      ("tridesclous", "mountainsort4", "spykingcircus2")),
            ParamSpec("detect_again", "Re-detect spikes first", "bool", False)),
    run=_log_run("Automated spike sorting"),
    big=True,
))

register(ActionSpec(
    id="sort.manual",
    title="Manual curation (placeholder)…",
    tab="Spike Sorting",
    section="Sorting",
    description="DrCell1's wavelet-feature + PCA + k-means sorting with "
                "interactive cluster editing. Will be re-implemented on "
                "the raster/signal views (click cluster to reassign).",
    params=(),
    run=_log_run("Manual curation"),
))

# --- Feature calculation: synchrony measures (one button per measure) ------

for _alg_id, _label in SYNC_MEASURES:
    register(ActionSpec(
        id=f"sync.{_alg_id}",
        title=f"Synchrony — {_label}…",
        tab="Feature calculation",
        section="Synchrony",
        description=f"Pairwise synchrony measure '{_label}' as a 2-D "
                    f"electrode-by-electrode matrix, computed on the "
                    f"loaded recording (round 2.1: real ports — Selinger "
                    f"CC and STTC from mea-drug-effect-workflow, "
                    f"ISI-/SPIKE-distance and SPIKE-sync via PySpike). "
                    f"Plot it into the 'Pairwise synchrony' recording view "
                    f"with the checkbox next to the button.",
        params=(),
        run=_make_sync_run(_alg_id, _label),
        plottable=True,
        modes=("neuron",),
    ))

register(ActionSpec(
    id="sync.spike_contrast",
    title="Spike-contrast…",
    tab="Feature calculation",
    section="Synchrony",
    description="Spike-contrast of the whole recording (Manuel's "
                "measure, Ciba et al. 2018; round 2.1: native port of "
                "the S(Δ) = C(Δ)·A(Δ) curve — contrast of half-"
                "overlapping binned population counts times amplitude "
                "term, Δ from half the recording down to max(ISI_min/2, "
                "10 ms) in factor-0.9 steps; elephant cross-check "
                "pending). The result feeds the 'Spike-contrast' "
                "recording view: binned spike train over time at the "
                "optimal bin size and the curve over bin size.",
    params=(),
    run=_run_spike_contrast,
    plottable=True,
    big=True,
    modes=("neuron",),
))

register(ActionSpec(
    id="conn.tspe",
    title="Connectivity — TSPE…",
    tab="Feature calculation",
    section="Connectivity",
    description="Total Spiking Probability Edges connectivity (De Blasi et "
                "al. 2018; elephant implementation) plus complex network "
                "measures and delays (bctpy). Feeds the 'Connectivity "
                "graph' recording view. Demo placeholder until the ports "
                "land.",
    params=(
        ParamSpec("window", "Window size", "float", 25.0, unit="ms"),
        ParamSpec("surrogate", "Surrogate thresholding", "bool", True),
    ),
    run=_run_tspe,
    plottable=True,
    modes=("neuron",),
))

register(ActionSpec(
    id="features.table",
    title="Feature table (all features)…",
    tab="Feature calculation",
    section="Spike features",
    description="Compute the full DrCell feature table per electrode "
                "(firing rate, ISI stats, burst features, SNR, entropy, …) "
                "— the Automated-Analysis feature set.",
    params=(ParamSpec("min_rate", "Min firing rate", "float", 0.5,
                      unit="Hz"),),
    run=_log_run("Feature table"),
))

register(ActionSpec(
    id="export.ts",
    title="Export spikes / raw…",
    tab="Export",
    section="Export",
    description="Write DrCell-native _TS.mat / _RAW.mat, or NWB.",
    params=(ParamSpec("format", "Format", "choice", "DrCell .mat",
                      ("DrCell .mat", "NWB", "CSV")),),
    run=_log_run("Export spikes"),
    big=True,
))

register(ActionSpec(
    id="export.features",
    title="Export feature table…",
    tab="Export",
    section="Export",
    description="Feature table as xlsx/csv (DrCell1 wrote 3 Excel sheets).",
    params=(ParamSpec("format", "Format", "choice", "xlsx",
                      ("xlsx", "csv")),),
    run=_log_run("Export features"),
))

register(ActionSpec(
    id="tools.automated_analysis",
    title="Automated Analysis (batch)…",
    tab="Tools",
    section="Batch",
    description="Batch-analyse a whole experiment: windowing, feature "
                "calculation, statistics, ML. Successor of DrCell1's "
                "Automated-Analysis tool (= mea-drug-effect-workflow).",
    params=(ParamSpec("window_min", "Window length", "float", 1.0,
                      unit="min"),),
    run=_log_run("Automated Analysis"),
    big=True,
))

register(ActionSpec(
    id="tools.about",
    title="About DrCell2…",
    tab="Tools",
    section="Help",
    description="DrCell2 skeleton (Python/PySide6) — port of the MATLAB "
                "DrCell1 toolbox. MATLAB sources remain in this repository "
                "as behavioural reference.",
    params=(),
    run=None,
))
