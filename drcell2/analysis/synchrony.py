"""Pairwise synchrony measures (port of the production implementations).

The two natively implemented measures are ports of Manuel's production
code ``mea-drug-effect-workflow/lib/features/synchrony_measures.py``:

* :func:`selinger_cc_matrix` — Selinger et al. (2004) cross-
  correlation: Pearson correlation of the **binary** binned spike
  trains, 0.5 s bins, no overlap, last incomplete bin dropped
  (``binned_matrix`` + ``selinger_cc_mean`` in the workflow; DrCell1:
  ``SyncMeasure_Crosscorrelation_Selinger``).
* :func:`sttc_matrix` — spike-time tiling coefficient (Cutts & Eglen
  2014), ``dt = 5 ms``; pairs in which a train tiles more than 90 % of
  the window are excluded (rate-dominated, STTC → 1).

The ISI-/SPIKE-distance and SPIKE-sync matrices wrap **PySpike**
(the same library the production pipeline uses through elephant):
:func:`pyspike_matrix`.  When PySpike is not installed the function
raises :class:`ImportError` and the GUI falls back to a labelled
placeholder.

All matrices are ``(n_ch, n_ch)``; undefined pairs (empty or constant
binned train, over-tiling STTC train) are ``NaN`` so the matrix view
can mask them.
"""

from __future__ import annotations

import itertools

import numpy as np

__all__ = ["selinger_cc_matrix", "sttc_matrix", "pyspike_matrix",
           "SELINGER_BIN_S", "STTC_DT_S", "STTC_MAX_TILING_FRACTION"]

#: production parameters (lib/features/synchrony_measures.py)
SELINGER_BIN_S = 0.5
STTC_DT_S = 0.005
STTC_MAX_TILING_FRACTION = 0.9


# ---------------------------------------------------------------------------
# Selinger CC
# ---------------------------------------------------------------------------

def binned_matrix(trains, duration, bin_s=SELINGER_BIN_S, binary=True):
    """(n_bins, n_electrodes) spike counts; last incomplete bin dropped.

    Port of synchrony_measures.py::binned_matrix (mea-drug-effect-
    workflow): bins of ``bin_s``, binary (0/1) by default.
    """
    n_bins = int(np.floor(duration / bin_s + 1e-9))
    if n_bins < 1:
        n_bins = 1
    edges = bin_s * np.arange(n_bins + 1)
    mat = np.array([np.histogram(t, bins=edges)[0] for t in trains],
                   dtype=float).T
    return (mat > 0).astype(float) if binary else mat


def selinger_cc_matrix(trains, duration, bin_s=SELINGER_BIN_S,
                       binary=True):
    """Pairwise Selinger cross-correlation matrix.

    Pearson correlation of the binned trains; a train without spikes
    or with a constant binned train has no defined correlation → its
    pairs are ``NaN``.  Diagonal = 1 for valid trains.
    """
    trains = [np.sort(np.asarray(t, dtype=float).ravel())
              for t in trains]
    n = len(trains)
    mat = np.full((n, n), np.nan)
    if n < 2:
        return mat
    binned = binned_matrix(trains, duration, bin_s=bin_s,
                           binary=binary)
    if binned.shape[0] < 2:
        return mat
    keep = (binned.sum(axis=0) > 0) & (binned.std(axis=0) > 0)
    if keep.sum() < 2:
        return mat
    corr = np.corrcoef(binned[:, keep], rowvar=False)
    idx = np.flatnonzero(keep)
    mat[np.ix_(idx, idx)] = corr
    return mat


# ---------------------------------------------------------------------------
# STTC (Cutts & Eglen 2014) — port of synchrony_measures.py
# ---------------------------------------------------------------------------

def _tiled_fraction(times, duration, dt):
    """Fraction of the window within ±dt of any spike (T in the STTC)."""
    times = np.asarray(times, dtype=float)
    isi = np.diff(times)
    covered = (np.minimum(isi, 2 * dt).sum() + min(times[0], dt)
               + min(duration - times[-1], dt))
    return covered / duration


def _nearest_distances(a, b):
    """Distance of every spike of a to the nearest spike of b."""
    idx = np.searchsorted(b, a)
    left = np.abs(a - b[np.clip(idx - 1, 0, len(b) - 1)])
    right = np.abs(b[np.clip(idx, 0, len(b) - 1)] - a)
    return np.minimum(left, right)


def _sttc_pair(a, b, t_a, t_b, dt):
    """STTC of one pair; 0/0 handled like elephant (term = 1)."""
    p_a = np.mean(_nearest_distances(a, b) <= dt)
    p_b = np.mean(_nearest_distances(b, a) <= dt)

    def term(p, t):
        den = 1.0 - p * t
        return 1.0 if den == 0 else (p - t) / den

    return 0.5 * (term(p_a, t_b) + term(p_b, t_a))


def sttc_matrix(trains, duration, dt=STTC_DT_S,
                max_tiling=STTC_MAX_TILING_FRACTION):
    """Pairwise STTC matrix (NaN for over-tiling or empty trains)."""
    trains = [np.sort(np.asarray(t, dtype=float).ravel())
              for t in trains]
    n = len(trains)
    mat = np.full((n, n), np.nan)
    if n < 2 or duration <= 0:
        return mat
    valid = [i for i, t in enumerate(trains)
             if len(t) >= 2 and
             _tiled_fraction(t, duration, dt) <= max_tiling]
    for i, j in itertools.combinations(valid, 2):
        value = _sttc_pair(
            trains[i], trains[j],
            _tiled_fraction(trains[i], duration, dt),
            _tiled_fraction(trains[j], duration, dt), dt)
        mat[i, j] = mat[j, i] = value
    for i in valid:
        mat[i, i] = 1.0
    return mat


# ---------------------------------------------------------------------------
# PySpike wrappers (ISI- / SPIKE-distance, SPIKE-sync)
# ---------------------------------------------------------------------------

def pyspike_matrix(trains, duration, measure="isi"):
    """Distance/similarity matrix from PySpike.

    ``measure``: ``"isi"`` (ISI-distance), ``"spike"``
    (SPIKE-distance), ``"ari_spike"`` (rate-independent SPIKE-distance)
    or ``"spike_sync"`` (SPIKE-synchronization, a similarity in [0,1]).
    ISI-/SPIKE-distance are **distances** (0 = identical); the matrix
    view shows them as-is.
    """
    import pyspike as spk

    trains = [np.sort(np.asarray(t, dtype=float).ravel())
              for t in trains]
    edges = [0.0, float(duration)]
    spiketrains = [spk.SpikeTrain(t, edges=edges) for t in trains]
    if measure == "isi":
        return spk.isi_distance_matrix(spiketrains)
    if measure == "spike":
        return spk.spike_distance_matrix(spiketrains)
    if measure == "ari_spike":
        try:
            return spk.spike_distance_matrix(spiketrains, ri=True)
        except TypeError:
            # older PySpike without the rate-independent flag
            return spk.spike_distance_matrix(spiketrains)
    if measure == "spike_sync":
        return spk.spike_sync_matrix(spiketrains)
    raise ValueError(f"unknown pyspike measure {measure!r}")
