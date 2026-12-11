"""Detection-variant registry: burst / network-burst variants as buttons.

Manuel's round-2 request: the same detection *algorithm* is often used
with different parameters (e.g. burst detection with ``ISI_max`` =
100 ms or 1000 ms — the two variants his ``mea-drug-effect-workflow``
production pipeline uses), and in the future further algorithms will be
added (DrCell1 already has Selinger and Kapucu as additional burst
detectors).  Therefore:

* the **Feature calculation** tab gets one button per detection
  *variant* (algorithm + parameter set), each with a "plot" checkbox
  that sends the result to the currently active recording view;
* the two production defaults are registered up front:
  ``bursts_100ms`` and ``bursts_1000ms`` (and the matching
  network-burst variants);
* a **custom** variant per family opens the parameter dialogue
  (ISI_max, min spikes per burst, …) and additionally lets the user
  pick the algorithm — every DrCell1 algorithm is listed, the ones
  not yet ported answer "port pending" instead of pretending to run.

Adding a variant = one ``DetectionVariant`` entry — the button, dialogue,
run callback and result plumbing are generated automatically
(``action_specs()`` → the action registry in ``gui/actions.py``).

**What actually runs in this skeleton** (honest scope): the
ISI-threshold burst detector and the event-overlap network-burst
merger are *demo ports* of Manuel's production implementations
(``mea-drug-effect-workflow``: ``lib/features/bursts.py::
_detect_bursts_for_one_channel`` and ``lib/features/networkbursts.py::
detect_network_bursts``), executed on the synthetic demo recording so
the plot-into-view architecture is exercised end-to-end.  They are NOT
yet golden-file validated against DrCell1/elephant (see
``docs/numerics-validation.md``) and must not be used for science yet.
All other algorithms are placeholders that report "port pending".
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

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
        # further DrCell1 algorithms — port pending:
        "selinger": {"label": "Selinger (DrCell1)", "implemented": False},
        "kapucu": {"label": "Kapucu (DrCell1)", "implemented": False},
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
               "bursts need >= min spikes). Demo port of the "
               "mea-drug-effect-workflow implementation, run here on the "
               "synthetic demo recording — not yet golden-file validated "
               "against DrCell1.")

_NB_DESC = ("Network bursts = per-channel bursts (same ISI-threshold "
            "parameters) merged by event overlap; a network burst is an "
            "interval in which at least 'min active bursts' electrodes "
            "burst simultaneously for at least 'min duration'. Demo port "
            "of the mea-drug-effect-workflow implementation on the "
            "synthetic demo recording — not yet golden-file validated "
            "against DrCell1.")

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
# Demo implementations (ISI threshold + event overlap)
# ---------------------------------------------------------------------------

def detect_bursts_isi_threshold(spikes_per_channel, isi_max_s: float,
                                min_spikes: int, min_burst_rate_hz: float,
                                duration_s: float) -> list[tuple]:
    """ISI-threshold burst detection on all channels.

    Demo port of ``mea-drug-effect-workflow/lib/features/bursts.py::
    _detect_bursts_for_one_channel`` (same semantics: sort spikes,
    split the train where ISI > isi_max, keep segments with at least
    ``min_spikes`` spikes; electrodes whose burst rate is below
    ``min_burst_rate_hz`` are dropped entirely).

    Returns ``[(channel, start_s, end_s, n_spikes), ...]``.
    """
    bursts = []
    for ch, times in enumerate(spikes_per_channel):
        if len(times) < min_spikes:
            continue
        isis = np.diff(times) if len(times) > 1 else []
        segments = []
        start_idx = 0
        for i, isi in enumerate(isis):
            if isi > isi_max_s:
                segments.append((start_idx, i + 1))
                start_idx = i + 1
        segments.append((start_idx, len(times)))
        kept = [(times[a], times[b - 1], b - a)
                for a, b in segments if b - a >= min_spikes]
        burst_rate = len(kept) / duration_s if duration_s > 0 else 0.0
        if burst_rate >= min_burst_rate_hz:
            bursts.extend((ch, s, e, n) for s, e, n in kept)
    return bursts


def detect_network_bursts_event_overlap(bursts, min_active_bursts: int,
                                        min_duration_s: float) -> list[tuple]:
    """Merge per-channel bursts into network bursts by event overlap.

    Demo port of ``mea-drug-effect-workflow/lib/features/networkbursts.py::
    detect_network_bursts`` (same sweep-line semantics: a network burst
    is a maximal interval in which >= ``min_active_bursts`` channels are
    simultaneously bursting and which lasts >= ``min_duration_s``).

    ``bursts`` is the output of :func:`detect_bursts_isi_threshold`.
    Returns ``[(start_s, end_s), ...]``.
    """
    events = []
    for _ch, start, end, _n in bursts:
        events.append((start, +1))
        events.append((end, -1))
    if not events:
        return []
    events.sort(key=lambda x: (x[0], -x[1]))
    network_bursts = []
    active = 0
    network_start = None
    for t, delta in events:
        active += delta
        if active >= min_active_bursts and network_start is None:
            network_start = t
        elif active < min_active_bursts and network_start is not None:
            if t - network_start >= min_duration_s:
                network_bursts.append((network_start, t))
            network_start = None
    if network_start is not None and events[-1][0] - network_start >= min_duration_s:
        network_bursts.append((network_start, events[-1][0]))
    return network_bursts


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
            return (f"{variant.label}: no recording loaded — data import "
                    f"is not wired yet in this skeleton")
        if variant.custom:
            algorithm = _algorithm_from_values(variant.family, params)
            if algorithm is not None and not ALGORITHMS[
                    variant.family][algorithm]["implemented"]:
                return (f"{variant.label}: algorithm "
                        f"'{ALGORITHMS[variant.family][algorithm]['label']}' "
                        f"is not ported yet — only the ISI-threshold family "
                        f"runs in this skeleton")
        values = _params_from_dialog(variant, params)
        # a preset whose parameters were edited becomes its own result
        result_id = variant.id
        suffix = ""
        if not variant.custom and values != {
                k: variant.params[k] for k in values}:
            result_id = f"{variant.id}_custom"
            suffix = " (modified parameters)"

        if variant.family == "burst":
            bursts = detect_bursts_isi_threshold(
                recording.spikes,
                isi_max_s=float(values["isi_max_ms"]) / 1000.0,
                min_spikes=int(values["min_spikes"]),
                min_burst_rate_hz=float(values["min_burst_rate_hz"]),
                duration_s=recording.duration)
            result = FeatureResult(
                id=result_id,
                label=f"Bursts, ISI_max = "
                      f"{float(values['isi_max_ms']):g} ms{suffix}",
                kind="burst",
                data=[(ch, s, e) for ch, s, e, _n in bursts],
                source=f"isi_threshold {values}")
            message = (f"{variant.label}: {len(bursts)} bursts on "
                       f"{len({b[0] for b in bursts})} electrodes "
                       f"(demo run on synthetic data — numerics pending "
                       f"port)")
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
                source=f"event_overlap {values}")
            message = (f"{variant.label}: {len(network_bursts)} network "
                       f"bursts (demo run on synthetic data — numerics "
                       f"pending port)")

        if window is not None:
            window.add_result(
                result, plot_into_view=bool(
                    (context or {}).get("plot_into_view")))
        return message

    return run


def action_specs() -> list:
    """One ActionSpec per registered detection variant."""
    from .actions import ActionSpec

    specs = []
    for variant in all_variants():
        params = _burst_param_specs(**variant.params) \
            if variant.family == "burst" \
            else _network_burst_param_specs(**variant.params)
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
