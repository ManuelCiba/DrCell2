"""Recording-view plot-style registry — round 2 architecture.

Manuel's round-2 request replaces the round-1 "one raster view with
fixed overlays" with a **plot-style dropdown** in the recording view:
each style is one entry of an *extensible registry* (the same pattern
as the action registry in ``gui/actions.py``), and each style declares
which kinds of results can be overlaid on it.

The styles Manuel listed (verbatim semantics):

* **raw signals** — with or without spikes / bursts / network bursts
  (two display modes: all electrodes in a 1 s window, or electrode
  rows over the whole recording — DrCell1's two view modes);
* **rasterplot** — with or without bursts / network bursts;
* **pairwise synchrony** — a 2-D matrix; the algorithm is selectable
  (Selinger CC, ISI-distance, SPIKE-distance, …);
* **spike-contrast** — only this one option (two diagrams: binned
  spike train over time at the optimal bin size, and the
  synchrony/contrast curve over bin size — different x-axis than the
  raster);
* **graph** — TSPE now, other graph algorithms later; complex network
  measures and delays are displayed alongside;
* (**feature map**) — kept from round 1 (2-D colormap of electrode-wise
  statistics).

Adding a new style = one ``PlotStyle`` entry + one view class; the
sidebar dropdown, overlay panel and smoke tests pick it up
automatically.

**Feature results.**  Analysis runs (feature calculation tab) store
``FeatureResult`` objects in the main window's result store.  A view
draws the results whose ids are in its enabled-overlay set; the
sidebar lists one checkbox per available result whose *kind* matches
the current style's ``overlay_kinds``.  This is how "plot into the
currently active recording view" works: run + ticked checkbox →
result stored → overlay checkbox enabled → view redraws.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable


@dataclass
class FeatureResult:
    """One computed feature handed to the views (demo data for now)."""

    id: str                  # unique, e.g. "bursts_100ms"
    label: str               # shown in the overlay panel
    kind: str                # "burst" | "network_burst" | "synchrony" |
                             # "spike_contrast" | "graph" | "spikes"
    data: object             # payload; interpretation is up to the view
    source: str = ""         # provenance (algorithm + params, or "demo")


@dataclass(frozen=True)
class PlotStyle:
    """One selectable recording-view style."""

    id: str                          # registry id, e.g. "raster"
    label: str                       # shown in the sidebar dropdown
    factory: Callable                # (recording) -> BaseView instance
    overlay_kinds: tuple = ()         # FeatureResult kinds this style shows
    description: str = ""
    #: single-result styles (matrices, graphs) show ONE enabled result of
    #: their kind; additive styles (raster, raw signals) draw all of them.
    exclusive: bool = False


_REGISTRY: dict[str, PlotStyle] = {}
_ORDER: list[str] = []


def register_style(style: PlotStyle) -> PlotStyle:
    _REGISTRY[style.id] = style
    _ORDER.append(style.id)
    return style


def all_styles() -> list[PlotStyle]:
    return [_REGISTRY[s] for s in _ORDER]


def style_by_id(style_id: str) -> PlotStyle:
    return _REGISTRY[style_id]


# ---------------------------------------------------------------------------
# Registry entries (factories are wired at the bottom of views.py)
# ---------------------------------------------------------------------------

def _build_registry():
    from . import views as v

    register_style(PlotStyle(
        id="raw-all",
        label="Raw signals — all electrodes (1 s)",
        factory=v.SignalAllView,
        overlay_kinds=("spikes", "burst", "network_burst"),
        description="DrCell1 view 1: every electrode, a short (~1 s) time "
                   "window. Overlays: detected spikes, bursts, network "
                   "bursts.",
    ))
    register_style(PlotStyle(
        id="raw-rows",
        label="Raw signals — electrode rows (full recording)",
        factory=v.SignalRowsView,
        overlay_kinds=("spikes", "burst", "network_burst"),
        description="DrCell1 view 2 (generalised): electrodes as rows over "
                    "the whole recording, scrollable; 4 rows visible by "
                    "default. Same overlays as the 1 s view.",
    ))
    register_style(PlotStyle(
        id="raster",
        label="Raster plot",
        factory=v.RasterView,
        overlay_kinds=("burst", "network_burst"),
        description="Spike raster over the whole recording. Overlays: burst "
                    "variants (e.g. ISI 100 ms vs 1000 ms) and network-"
                    "burst variants, one checkbox per computed result.",
    ))
    register_style(PlotStyle(
        id="pairwise-synchrony",
        label="Pairwise synchrony (matrix)",
        factory=v.PairwiseSynchronyView,
        overlay_kinds=("synchrony",),
        exclusive=True,
        description="2-D matrix of a pairwise synchrony measure; the "
                    "algorithm is selected in the view (Selinger CC, "
                    "ISI-distance, SPIKE-distance, SPIKE-sync, ARI-SPIKE, "
                    "STTC).",
    ))
    register_style(PlotStyle(
        id="spike-contrast",
        label="Spike-contrast",
        factory=v.SpikeContrastView,
        overlay_kinds=("spike_contrast",),
        exclusive=True,
        description="Spike-contrast only (one option): binned spike train "
                    "over time at the optimal bin size + the synchrony "
                    "curve over bin size (different x-axis than the "
                    "raster).",
    ))
    register_style(PlotStyle(
        id="graph",
        label="Connectivity graph",
        factory=v.GraphView,
        overlay_kinds=("graph",),
        exclusive=True,
        description="Connectivity graph (TSPE now; other graph algorithms "
                    "later) plus complex network measures and delays.",
    ))
    register_style(PlotStyle(
        id="feature-map",
        label="Feature map (electrode-wise statistics)",
        factory=v.FeatureMapView,
        overlay_kinds=(),
        description="2-D colormap of a per-electrode feature on the MEA "
                    "layout.",
    ))


_build_registry()
