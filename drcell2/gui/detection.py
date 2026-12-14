"""Detection-variant registry: burst / network-burst variants as buttons.

Manuel's round-2 request: the same detection *algorithm* is often used
with different parameters (e.g. burst detection with ``ISI_max`` =
100 ms or 1000 ms — the two variants his ``mea-drug-effect-workflow``
production pipeline uses), and in the future further algorithms will
be added (DrCell1 already has Selinger and Kapucu as additional burst
detectors).  Therefore:

* the **Feature calculation** tab gets one button per detection
  *variant* (algorithm + parameter set), each with a "plot" checkbox
  that sends the result to the currently active recording view;
* the two production defaults are registered up front:
  ``bursts_100ms`` and ``bursts_1000ms`` (and the matching
  network-burst variants);
* **DrCell1 algorithm ports** (round 2.1): the ISI-threshold detector
  (both the DrCell1 ``Burstdetection_ISImax`` loop and the
  mea-drug-effect-workflow semantics), **Selinger** (Otsu threshold on
  the pooled log-ISI histogram) and **Kapucu** (CMA of the ISI
  histogram) are real ports in ``drcell2/analysis/bursts.py`` and run
  on whatever recording is loaded — real or demo;
* a **custom** variant per family opens the parameter dialogue
  (ISI_max, min spikes per burst, …) and additionally lets the user
  pick the algorithm — every DrCell1 algorithm is listed, the ones not
  yet ported answer "port pending" instead of pretending to run.

Adding a variant = one ``DetectionVariant`` entry — the button,
dialog, run callback and result plumbing are generated automatically
(``action_specs()`` → the action registry in ``gui/actions.py``).

**Validation status** (see ``docs/numerics-validation.md``): the ports
reproduce the documented MATLAB semantics and pass synthetic
hand-computed tests plus a DrCell1-⇔-workflow cross-check on real
recordings; golden-file comparison against MATLAB outputs is still
pending (no MATLAB in the sandbox).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from drcell2.analysis import bursts as _bursts
from .plotstyles import FeatureResult

# ---------------------------------------------------------------------------
# Variant registry
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DetectionVariant:
    """One button on the Feature calculation tab."""

    id: str                     # registry + result id, e.g. "bursts_100ms"
    label: str                  # button title
    family: str                 # "burst" | "network_burst"
    algorithm: str              # algorithm id (see ALGORITHMS below)
    params: dict = field(default_factory=dict)
    description: str = ""
    custom: bool = False        # includes the algorithm chooser in the dialog


_VARIANTS: dict[str, DetectionVariant] = {}
_ORDER: list[str] = []


def register_variant(variant: DetectionVariant) -> DetectionVariant:
    _VARIANTS[variant.id] = variant
    _ORDER.append(variant.id)
    return variant


def all_variants() -> list[DetectionVariant]:
    return [_VARIANTS[v] for v in _ORDER]


def variant_by_id(variant_id: str) -> DetectionVariant:
    return _VARIANTS[variant_id]


def variants_for_family(family: str) -> list[DetectionVariant]:
    return [v for v in all_variants() if v.family == family]


# ---------------------------------------------------------------------------
# Algorithms
# ---------------------------------------------------------------------------

#: family -> {algorithm id: (label, implemented?, parameter-schema keys)}
ALGORITHMS: dict[str, dict[str, dict]] = {
    "burst": {
        # the production default of mea-drug-effect-workflow (script_2_1):
        "isi_threshold": {
            "label": "ISI threshold (mea-drug-effect-workflow)",
            "implemented": True,
        },
        # DrCell1 algorithms — ported in round 2.1:
        "selinger": {"label": "Selinger (DrCell1, Otsu on log-ISI)",
                     "implemented": True},
        "kapucu": {"label": "Kapucu (DrCell1, ISI-histogram CMA)",
                   "implemented": True},
        # further DrCell1 algorithms — port pending:
        "baker": {"label": "Baker & Levinson (DrCell1)", "implemented": False},
        "cocatre": {"label": "Cocatre-Zilgien (DrCell1)",
                    "implemented": False},
        "jungblut": {"label": "Jungblut (DrCell1)", "implemented": False},
        "wagenaar": {"label": "Wagenaar (DrCell1)", "implemented": False},
        "tam": {"label": "TAM (DrCell1)", "implemented": False},
    },
    "network_burst": {
        # the production default of mea-drug-effect-workflow (script_2_2):
        "event_overlap": {
            "label": "Event overlap of per-channel bursts "
                     "(mea-drug-effect-workflow)",
            "implemented": True,
        },
        "chiappalone": {"label": "Chiappalone (DrCell1)",
                        "implemented": False},
        "pasquale": {"label": "Pasquale histogram (DrCell1)",
                     "implemented": False},
        "jimbo": {"label": "Jimbo (DrCell1)", "implemented": False},
    },
}


def _burst_param_specs(isi_max_ms=100.0, min_spikes=3, min_burst_rate_hz=0.05):
    """Parameter schema shared by all ISI-threshold burst variants."""
    from .actions import ParamSpec

    return (
        ParamSpec("isi_max_ms", "ISI_max (spikes closer than this are one "
                                "burst)", "float", isi_max_ms, minimum=1.0,
                  unit="ms"),
        ParamSpec("min_spikes", "Min spikes per burst", "int", min_spikes,
                  minimum=2),
        ParamSpec("min_burst_rate_hz", "Min burst rate per electrode "
                                        "(below = not bursting)",
                  "float", min_burst_rate_hz, minimum=0.0, unit="Hz"),
    )


def _network_burst_param_specs(isi_max_ms=100.0, min_spikes=3,
                               min_active_bursts=3, min_duration_s=0.1):
    """Parameter schema shared by the event-overlap network-burst variants."""
    from .actions import ParamSpec

    return (
        ParamSpec("isi_max_ms", "ISI_max of the underlying per-channel "
                                "bursts", "float", isi_max_ms, minimum=1.0,
                  unit="ms"),
        ParamSpec("min_spikes", "Min spikes per per-channel burst", "int",
                  min_spikes, minimum=2),
        ParamSpec("min_active_bursts", "Min simultaneously bursting "
                                       "electrodes", "int", min_active_bursts,
                  minimum=1),
        ParamSpec("min_duration_s", "Min network-burst duration", "float",
                  min_duration_s, minimum=0.0, unit="s"),
    )


def _selinger_param_specs(th_min_ms=100.0, min_spikes=3):
    """Parameter schema of the Selinger variant (DrCell1 defaults)."""
    from .actions import ParamSpec

    return (
        ParamSpec("th_min_ms", "TH_min — lower bound of the Otsu "
                                "threshold", "float", th_min_ms,
                  minimum=1.0, unit="ms"),
        ParamSpec("min_spikes", "Min spikes per burst", "int", min_spikes,
                  minimum=2),
    )


def _algorithm_choice(family: str, default: str):
    from .actions import ParamSpec

    order = [default] + [a for a in ALGORITHMS[family] if a != default]
    choices = tuple(ALGORITHMS[family][a]["label"] for a in order)
    return ParamSpec("algorithm", "Algorithm", "choice",
                     ALGORITHMS[family][default]["label"], choices)


# ---------------------------------------------------------------------------
# The registered variants (Manuel's production defaults + custom slots)
# ---------------------------------------------------------------------------

_BURST_DESC = ("Per-electrode burst detection with the ISI-threshold "
               "method (spikes with ISI <= ISI_max belong to one burst; "
               "bursts need >= min spikes; electrodes below the min "
               "burst rate are dropped). Real port of the "
               "mea-drug-effect-workflow semantics "
               "(drcell2/analysis/bursts.py) — runs on the loaded "
               "recording; golden-file validation against DrCell1 "
               "pending.")

_SELINGER_DESC = ("Selinger et al. burst detection (DrCell1 "
                  "Burstdetection_SELINGER): Otsu threshold on the "
                  "histogram of log10 ISIs pooled over all electrodes, "
                  "floored at TH_min (DrCell1 default 100 ms), then "
                  "ISI-threshold bursts per electrode. Real port "
                  "(round 2.1) — runs on the loaded recording; "
                  "golden-file validation pending.")

_KAPUCU_DESC = ("Kapucu et al. (2012) burst detection (DrCell1 "
                "Burstdetection_KAPUCU): per-electrode ISI histogram, "
                "cumulative-mean-amplitude threshold with "
                "skewness-dependent alphas — fully data-driven, no "
                "free parameters. Real port (round 2.1) — runs on the "
                "loaded recording; golden-file validation pending.")

_NB_DESC = ("Network bursts = per-channel bursts (same ISI-threshold "
            "parameters) merged by event overlap; a network burst is an "
            "interval in which at least 'min active bursts' electrodes "
            "burst simultaneously for at least 'min duration'. Real "
            "port of the mea-drug-effect-workflow implementation "
            "(drcell2/analysis/bursts.py) — runs on the loaded "
            "recording; golden-file validation pending.")

register_variant(DetectionVariant(
    id="bursts_100ms",
    label="Bursts (ISI_max = 100 ms)",
    family="burst",
    algorithm="isi_threshold",
    params={"isi_max_ms": 100.0, "min_spikes": 3, "min_burst_rate_hz": 0.05},
    description=_BURST_DESC,
))
register_variant(DetectionVariant(
    id="bursts_1000ms",
    label="Bursts (ISI_max = 1000 ms)",
    family="burst",
    algorithm="isi_threshold",
    params={"isi_max_ms": 1000.0, "min_spikes": 3, "min_burst_rate_hz": 0.005},
    description=_BURST_DESC,
))
register_variant(DetectionVariant(
    id="bursts_selinger",
    label="Bursts (Selinger, DrCell1)…",
    family="burst",
    algorithm="selinger",
    params={"th_min_ms": 100.0, "min_spikes": 3},
    description=_SELINGER_DESC,
))
register_variant(DetectionVariant(
    id="bursts_kapucu",
    label="Bursts (Kapucu, DrCell1)…",
    family="burst",
    algorithm="kapucu",
    params={},
    description=_KAPUCU_DESC,
))
register_variant(DetectionVariant(
    id="bursts_custom",
    label="Burst detection (custom parameters)…",
    family="burst",
    algorithm="isi_threshold",
    params={"isi_max_ms": 100.0, "min_spikes": 3, "min_burst_rate_hz": 0.05},
    description=_BURST_DESC + " The algorithm can be switched — DrCell1 "
                              "algorithms not yet ported report 'port "
                              "pending' instead of running.",
    custom=True,
))
register_variant(DetectionVariant(
    id="network_bursts_100ms",
    label="Network bursts (ISI 100 ms)",
    family="network_burst",
    algorithm="event_overlap",
    params={"isi_max_ms": 100.0, "min_spikes": 3, "min_active_bursts": 3,
            "min_duration_s": 0.1},
    description=_NB_DESC,
))
register_variant(DetectionVariant(
    id="network_bursts_1000ms",
    label="Network bursts (ISI 1000 ms)",
    family="network_burst",
    algorithm="event_overlap",
    params={"isi_max_ms": 1000.0, "min_spikes": 3, "min_active_bursts": 3,
            "min_duration_s": 0.1},
    description=_NB_DESC,
))
register_variant(DetectionVariant(
    id="network_bursts_custom",
    label="Network bursts (custom parameters)…",
    family="network_burst",
    algorithm="event_overlap",
    params={"isi_max_ms": 100.0, "min_spikes": 3, "min_active_bursts": 3,
            "min_duration_s": 0.1},
    description=_NB_DESC + " The algorithm can be switched — DrCell1 "
                           "algorithms not yet ported report 'port "
                           "pending' instead of running.",
    custom=True,
))


# ---------------------------------------------------------------------------
# Implementations — thin wrappers around the real ports in
# drcell2/analysis/bursts.py (kept here so the round-2 tests and the
# GUI keep calling detection.detect_bursts_isi_threshold etc.)
# ---------------------------------------------------------------------------

def detect_bursts_isi_threshold(spikes_per_channel, isi_max_s: float,
                                min_spikes: int, min_burst_rate_hz: float,
                                duration_s: float) -> list[tuple]:
    """ISI-threshold burst detection on all channels.

    Delegates to :func:`drcell2.analysis.bursts.detect_bursts_workflow`
    (mea-drug-effect-workflow semantics: split at ISI > threshold,
    keep segments with >= min_spikes spikes, drop electrodes below the
    minimum burst rate).  With ``IBI_min = 0`` this is identical to the
    DrCell1 ``Burstdetection_ISImax`` loop (cross-checked by tests).

    Returns ``[(channel, start_s, end_s, n_spikes), ...]``.
    """
    return _bursts.detect_bursts_workflow(
        spikes_per_channel, isi_threshold=isi_max_s,
        min_spikes_in_burst=min_spikes, min_burst_rate=min_burst_rate_hz,
        duration_s=duration_s)


def detect_network_bursts_event_overlap(bursts, min_active_bursts: int,
                                        min_duration_s: float) -> list[tuple]:
    """Merge per-channel bursts into network bursts by event overlap.

    Delegates to
    :func:`drcell2.analysis.bursts.detect_network_bursts_event_overlap`
    (mea-drug-effect-workflow sweep-line semantics: a network burst is
    a maximal interval in which >= ``min_active_bursts`` channels are
    simultaneously bursting and which lasts >= ``min_duration_s``).

    Returns ``[(start_s, end_s), ...]``.
    """
    return _bursts.detect_network_bursts_event_overlap(
        bursts, min_active_bursts=min_active_bursts,
        min_duration=min_duration_s)


# ---------------------------------------------------------------------------
# Run callbacks + generated action specs
# ---------------------------------------------------------------------------

def _params_from_dialog(variant: DetectionVariant, values: dict) -> dict:
    """Dialog values -> plain parameter dict (drop the algorithm label)."""
    params = {k: v for k, v in values.items() if k != "algorithm"}
    return params


def _algorithm_from_values(family: str, values: dict) -> str:
    label = values.get("algorithm")
    for alg_id, meta in ALGORITHMS[family].items():
        if meta["label"] == label:
            return alg_id
    return None


def _make_run(variant: DetectionVariant):
    def run(params, context):
        window = (context or {}).get("window")
        recording = getattr(window, "recording", None)
        if recording is None:
            return (f"{variant.label}: no recording loaded — import a "
                    f"recording first (Data tab)")
        algorithm = variant.algorithm
        if variant.custom:
            chosen = _algorithm_from_values(variant.family, params)
            if chosen is not None:
                algorithm = chosen
            if algorithm is not None and not ALGORITHMS[
                    variant.family][algorithm]["implemented"]:
                return (f"{variant.label}: algorithm "
                        f"'{ALGORITHMS[variant.family][algorithm]['label']}' "
                        f"is not ported yet — only the ISI-threshold, "
                        f"Selinger and Kapucu burst detectors and the "
                        f"event-overlap network-burst detector run")
        values = _params_from_dialog(variant, params)
        # a preset whose parameters were edited becomes its own result
        result_id = variant.id
        suffix = ""
        if not variant.custom and values != {
                k: variant.params[k] for k in values
                if k in variant.params}:
            result_id = f"{variant.id}_custom"
            suffix = " (modified parameters)"

        data_note = getattr(recording, "kind", "?")
        if variant.family == "burst":
            if algorithm == "selinger":
                bursts, th = _bursts.bursts_selinger(
                    recording.spikes,
                    th_min_s=float(values.get("th_min_ms", 100.0)) / 1000.0,
                    flag_all_el=True)
                bursts = [(ch, s, e, n) for ch, s, e, n in bursts
                          if n >= int(values.get("min_spikes", 3))]
                algo_note = (f"Selinger port, Otsu threshold "
                             f"{th.min() * 1000:.0f}–{th.max() * 1000:.0f} ms")
                label = f"Bursts (Selinger, TH_min = " \
                        f"{float(values.get('th_min_ms', 100.0)):g} ms)" \
                        f"{suffix}"
            elif algorithm == "kapucu":
                bursts, th = _bursts.bursts_kapucu(recording.spikes)
                algo_note = ("Kapucu port, data-driven CMA thresholds "
                             f"({int((th > 0).sum())} electrodes)")
                label = f"Bursts (Kapucu, data-driven){suffix}"
            else:
                bursts = detect_bursts_isi_threshold(
                    recording.spikes,
                    isi_max_s=float(values["isi_max_ms"]) / 1000.0,
                    min_spikes=int(values["min_spikes"]),
                    min_burst_rate_hz=float(values["min_burst_rate_hz"]),
                    duration_s=recording.duration)
                algo_note = (f"ISI-threshold port "
                             f"(ISI_max {float(values['isi_max_ms']):g} ms)")
                label = (f"Bursts, ISI_max = "
                         f"{float(values['isi_max_ms']):g} ms{suffix}")
            result = FeatureResult(
                id=result_id,
                label=label,
                kind="burst",
                data=[(ch, s, e) for ch, s, e, _n in bursts],
                source=f"{algo_note} on {data_note} recording")
            message = (f"{variant.label}: {len(bursts)} bursts on "
                       f"{len({b[0] for b in bursts})} electrodes "
                       f"({algo_note} on {data_note} recording; golden-file "
                       f"validation pending)")
        else:
            per_channel = detect_bursts_isi_threshold(
                recording.spikes,
                isi_max_s=float(values["isi_max_ms"]) / 1000.0,
                min_spikes=int(values["min_spikes"]),
                min_burst_rate_hz=0.0,
                duration_s=recording.duration)
            network_bursts = detect_network_bursts_event_overlap(
                per_channel,
                min_active_bursts=int(values["min_active_bursts"]),
                min_duration_s=float(values["min_duration_s"]))
            result = FeatureResult(
                id=result_id,
                label=f"Network bursts, ISI "
                      f"{float(values['isi_max_ms']):g} ms{suffix}",
                kind="network_burst",
                data=network_bursts,
                source=f"event_overlap {values} on {data_note} recording")
            message = (f"{variant.label}: {len(network_bursts)} network "
                       f"bursts (event-overlap port on {data_note} "
                       f"recording; golden-file validation pending)")

        if window is not None:
            window.add_result(
                result, plot_into_view=bool(
                    (context or {}).get("plot_into_view")))
        return message

    return run


def _variant_params(variant: DetectionVariant) -> tuple:
    """Parameter schema of a variant, by family and algorithm."""
    if variant.family == "network_burst":
        return _network_burst_param_specs(**variant.params)
    if variant.algorithm == "selinger":
        return _selinger_param_specs(**variant.params)
    if variant.algorithm == "kapucu":
        return ()                      # data-driven, no parameters
    return _burst_param_specs(**variant.params)


def action_specs() -> list:
    """One ActionSpec per registered detection variant."""
    from .actions import ActionSpec

    specs = []
    for variant in all_variants():
        params = _variant_params(variant)
        if variant.custom:
            params = (_algorithm_choice(variant.family, variant.algorithm),) \
                + params
        section = ("Burst detection" if variant.family == "burst"
                   else "Network bursts")
        specs.append(ActionSpec(
            id=variant.id,
            title=variant.label,
            tab="Feature calculation",
            section=section,
            description=variant.description,
            params=params,
            run=_make_run(variant),
            plottable=True,
            modes=("neuron",),
        ))
    return specs


# ---------------------------------------------------------------------------
# Self-registration: importing this module adds the variant buttons to the
# action registry (gui/actions.py).  gui/app.py and the tests import this
# module; the action registry itself stays free of detection imports
# (one-way dependency, no import cycle).
# ---------------------------------------------------------------------------

def _register_all():
    from .actions import register

    for spec in action_specs():
        register(spec)


_register_all()
