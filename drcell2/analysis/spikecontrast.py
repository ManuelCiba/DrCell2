"""Spike-Contrast (Ciba et al.) — native implementation of the curve.

Spike-Contrast measures the synchrony of a population of spike trains
as a function of the time scale (bin size) Δ:

* **contrast**  ``C(Δ) = Σ_k |θ_{k+1} − θ_k| / (2 · N_sp)`` — the
  variability of the population spike counts θ_k of *all* electrodes
  in consecutive bins of width Δ **that overlap by half**;
* **amplitude** ``A(Δ) = (Σ_k n_k θ_k / Σ_k θ_k − 1) / (E − 1)`` —
  how many electrodes contribute to the bins that carry the spikes
  (n_k = electrodes with ≥ 1 spike in bin k, E = number of trains,
  silent ones included);
* **synchrony**  ``S(Δ) = C(Δ) · A(Δ)``; the *Spike-contrast value* of
  a recording is ``max_Δ S(Δ)`` (Manuel's feature
  ``s_max``, the time scale of the maximum is ``s_max_bin``).

Δ runs from half the recording duration down to
``max(ISI_min / 2, 10 ms)`` in steps of a factor 0.9.

This is the definition documented in the feature catalogue of
``mea-drug-effect-workflow`` (``lib/feature_catalog/catalog.py``,
entry ``sc_curve``, refs Ciba et al. 2018) — the production pipeline
evaluates it through ``elephant.spike_train_synchrony.spike_contrast``.
This native port exists so DrCell2 has no elephant dependency for the
GUI; a numerical cross-check against elephant on real data is still
**pending** (no elephant in this sandbox) — marked unverified in
``docs/numerics-validation.md``.
"""

from __future__ import annotations

import numpy as np

__all__ = ["spike_contrast_curve"]

#: smallest bin size [s] (catalog: max(ISI_min/2, 10 ms))
MIN_BIN_S = 0.010
#: step factor between consecutive bin sizes
BIN_STEP = 0.9


def spike_contrast_curve(spikes_per_channel, duration):
    """Spike-contrast curve of a list of spike trains.

    Returns a dict with the keys the GUI view expects:

    ``bin_sizes_ms`` / ``curve`` — S(Δ) over the bin sizes;
    ``opt_bin_ms`` — argmax Δ;
    ``rate`` / ``rate_bins`` — the population spike-count histogram at
    the optimal bin size (non-overlapping bins, for the top panel);
    ``s_max`` / ``s_mean`` / ``n_spikes`` — scalar summaries.
    """
    trains = [np.sort(np.asarray(t, dtype=float).ravel())
              for t in spikes_per_channel]
    n_trains = len(trains)
    all_spikes = (np.concatenate(trains) if trains else np.array([]))
    n_spikes = int(all_spikes.size)
    duration = float(duration)
    result = {"bin_sizes_ms": np.array([]), "curve": np.array([]),
              "opt_bin_ms": float("nan"), "rate": np.array([]),
              "rate_bins": np.array([]), "s_max": 0.0, "s_mean": 0.0,
              "n_spikes": n_spikes}
    if n_spikes == 0 or n_trains < 2 or duration <= 0:
        return result

    # ISI_min over all trains (catalog: max(ISI_min/2, 10 ms))
    isi_min = np.inf
    for t in trains:
        if t.size >= 2:
            isi_min = min(isi_min, float(np.min(np.diff(t))))
    d_min = max(isi_min / 2.0 if np.isfinite(isi_min) else MIN_BIN_S,
                MIN_BIN_S)

    # Δ from duration/2 down to d_min, factor 0.9
    deltas = []
    d = duration / 2.0
    while d >= d_min:
        deltas.append(d)
        d *= BIN_STEP
    if not deltas:
        deltas = [d_min]

    curve = np.zeros(len(deltas))
    for k, delta in enumerate(deltas):
        # bins of width delta overlapping by half: starts k*delta/2
        starts = np.arange(0.0, max(duration - delta, 0.0) + 1e-12,
                           delta / 2.0)
        theta = np.zeros(len(starts), dtype=float)
        n_k = np.zeros(len(starts), dtype=float)
        if n_spikes:
            # counts of ALL electrodes per overlapping bin
            for s_idx, s0 in enumerate(starts):
                lo = np.searchsorted(all_spikes, s0, side="left")
                hi = np.searchsorted(all_spikes, s0 + delta,
                                     side="right")
                theta[s_idx] = hi - lo
            # electrodes with >= 1 spike per bin
            for t in trains:
                if t.size == 0:
                    continue
                lo = np.searchsorted(t, starts, side="left")
                hi = np.searchsorted(t, starts + delta, side="right")
                n_k += (hi - lo > 0).astype(float)
        sum_theta = theta.sum()
        if sum_theta <= 0 or len(theta) < 2:
            continue
        contrast = np.sum(np.abs(np.diff(theta))) / (2.0 * n_spikes)
        amplitude = ((n_k * theta).sum() / sum_theta - 1.0) \
            / (n_trains - 1.0)
        curve[k] = contrast * amplitude

    best = int(np.nanargmax(curve))
    opt_delta = deltas[best]

    # population histogram at the optimal bin size (display, top panel)
    n_bins = int(np.floor(duration / opt_delta + 1e-9)) or 1
    edges = opt_delta * np.arange(n_bins + 1)
    rate = np.zeros(n_bins)
    for t in trains:
        rate += np.histogram(t, bins=edges)[0]

    return {
        "bin_sizes_ms": np.array(deltas) * 1000.0,
        "curve": curve,
        "opt_bin_ms": opt_delta * 1000.0,
        "rate": rate,
        "rate_bins": edges[:-1],
        "s_max": float(curve[best]),
        "s_mean": float(np.nanmean(curve)),
        "n_spikes": n_spikes,
    }
