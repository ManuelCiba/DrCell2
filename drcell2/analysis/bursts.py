"""Burst and network-burst detection — ports of the DrCell1 algorithms.

Ports (with the MATLAB source in brackets; fidelity notes in
``docs/numerics-validation.md``):

* :func:`bursts_isi_max` — ``Neuro/Burstdetection/burstdetection.m::
  Burstdetection_ISImax`` (used by DrCell1's ``baker`` and
  ``chiappalone`` cases and as the final stage of Selinger/Kapucu):
  greedy segmentation — extend from spike *m* while
  ``ISI <= ISI_max``, keep the segment when it has at least
  ``SIB_min`` spikes, then skip ``IBI_min`` seconds.
* :func:`bursts_chiappalone` — the *documented intent* of DrCell1's
  ``'chiappalone'`` case (``burstdetection.m:92-93``): the MATLAB call
  passes the literal ``ISI_max = 100`` into a seconds unit slot — a
  unit slip for 100 ms.  The port applies the documented intent and
  does not replicate the defect.
* :func:`bursts_selinger` — ``Burstdetection_SELINGER`` (the
  ``'selinger'`` case: ISIs of *all* electrodes pooled): Otsu
  threshold on the log10-ISI histogram, floored at ``TH_min``
  (DrCell1 default 100 ms), then :func:`bursts_isi_max` per electrode.
* :func:`bursts_kapucu` — ``Burstdetection_KAPUCU`` (Kapucu et al.
  2012): per electrode, cumulative-mean-amplitude (CMA) of the ISI
  histogram, skewness-dependent alphas, ISI_max = first bin where the
  CMA drops below ``CMA_max * alpha1``.
* :func:`burst_parameter_calculation` — subset of
  ``BurstParameterCalculation.m`` (per-electrode N / BR / mean BD /
  mean SIB / mean IBI + chip-level means over the non-zero values).
* :func:`detect_bursts_workflow` — the *production* semantics of
  ``mea-drug-effect-workflow/lib/features/bursts.py`` (ISI threshold
  + per-electrode minimum burst rate; the two registered defaults
  100 ms / 1000 ms of ``script_2_1_calc_bursts.py``).
* :func:`detect_network_bursts_event_overlap` —
  ``mea-drug-effect-workflow/lib/features/networkbursts.py::
  detect_network_bursts`` (sweep line over per-channel burst
  intervals; ≥ ``min_active_bursts`` simultaneously bursting
  electrodes for ≥ ``min_duration``).

With ``IBI_min = 0`` the DrCell1 :func:`bursts_isi_max` and the
workflow segmentation are *identical* (a cross-check used by the
tests); they differ for ``IBI_min > 0`` (DrCell1 skips idle time
between bursts) and in the per-electrode burst-rate filter, which
only the workflow variant applies.
"""

from __future__ import annotations

import numpy as np
from scipy.stats import skew as _scipy_skew

__all__ = ["bursts_isi_max", "bursts_chiappalone", "bursts_selinger",
           "bursts_kapucu", "burst_parameter_calculation",
           "detect_bursts_workflow",
           "detect_network_bursts_event_overlap"]


# ---------------------------------------------------------------------------
# DrCell1 Burstdetection_ISImax (burstdetection.m:828-874)
# ---------------------------------------------------------------------------

def bursts_isi_max(spikes_per_channel, isi_max_s, sib_min=3,
                   ibi_min_s=0.0):
    """ISI-threshold burst detection — faithful port of DrCell1.

    Per electrode: start at spike *m*; extend while
    ``t[i+1] - t[i] <= isi_max_s``; the segment has ``o`` spikes.
    ``o >= sib_min`` → burst (``start = t[m]``,
    ``end = t[m+o-1]``); ``m += o``; then skip spikes while
    ``t[m] - end <= ibi_min_s``.  Segments below ``sib_min`` are
    skipped entirely (``m += o``) — exactly the MATLAB loop, including
    the outer bound ``m <= N-1`` (a burst never *starts* at the last
    spike).

    ``isi_max_s`` may be a scalar or a per-channel sequence (Selinger
    and Kapucu pass per-electrode thresholds — burstdetection.m:834).

    Note on DrCell1's ``'chiappalone'`` case (burstdetection.m:92-93):
    it calls this algorithm with the literal ``ISI_max = 100`` in a
    seconds unit slot (the function contract is ``ISI_max /s``,
    burstdetection.m:828, and every other call site passes seconds) —
    a unit slip for 100 ms.  :func:`bursts_chiappalone` applies the
    documented intent; passing the literal ``100.0`` here reproduces
    the (degenerate) MATLAB behaviour if ever needed explicitly.

    Returns ``[(channel, start_s, end_s, n_spikes), ...]``.
    """
    spikes_per_channel = list(spikes_per_channel)
    n_ch = len(spikes_per_channel)
    # burstdetection.m:834-839: a scalar ISI_max is broadcast to all
    # electrodes; a vector is used per electrode (Selinger/Kapucu).
    if np.ndim(isi_max_s):
        arr = np.asarray(isi_max_s, dtype=float).ravel()
        if arr.size == 1:
            isi = np.full(n_ch, arr[0])
        elif arr.size == n_ch:
            isi = arr
        else:
            isi = np.resize(arr, n_ch)
    else:
        isi = np.full(n_ch, float(isi_max_s))

    out = []
    for ch, times in enumerate(spikes_per_channel):
        t = np.asarray(times, dtype=float).ravel()
        t = t[t > 0]
        n = len(t)
        if n < 2:                       # nothing to segment
            continue
        m = 0
        while m <= n - 2:             # MATLAB: while m <= N-1 (1-based)
            i = 0
            while t[m + 1 + i] - t[m + i] <= isi[ch]:
                i += 1
                if m + i >= n - 1:
                    break
            o = 1 + i
            if o >= sib_min:
                beg, end = t[m], t[m + o - 1]
                out.append((ch, float(beg), float(end), int(o)))
                m += o
                if m >= n - 1:
                    break
                # IBI_min idle-time skip (burstdetection.m:864-868)
                while m < n and t[m] - end <= ibi_min_s:
                    m += 1
                    if m >= n - 1:
                        break
            else:
                m += o
    return out


def bursts_chiappalone(spikes_per_channel):
    """Chiappalone-style bursts — the *documented intent* of DrCell1's
    ``'chiappalone'`` case (``burstdetection.m:92-93``).

    DrCell1 calls ``Burstdetection_ISImax(SPIKES, 100, 10, 0)`` there.
    The function's own contract is ``ISI_max /s`` (burstdetection.m:828)
    and every other call site passes seconds (the ``'baker'`` case uses
    the ``pref.ISI_max`` GUI default ``0.1``), so the literal ``100``
    is a **unit slip**: 100 s where 100 ms (``0.1``) was intended.  With
    ``ISI_max = 100`` seconds, every ISI of a minutes-long recording
    satisfies ``ISI <= ISI_max`` and all spikes merge into a single
    meaningless burst per electrode.

    This port does **not** replicate the defect: it applies the
    documented intent, ``isi_max_s = 0.1`` (100 ms), with the same
    ``SIB_min = 10`` and ``IBI_min = 0`` as the MATLAB call.  Golden
    files for the *defective* MATLAB output are not planned (stage B1
    of ``docs/numerics-validation.md`` lists isi_max/kapucu/selinger/
    …, not the ``'chiappalone'`` literal); should bit-fidelity to the
    defect ever be needed, call :func:`bursts_isi_max` with the literal
    ``100.0`` explicitly.

    Returns ``[(channel, start_s, end_s, n_spikes), ...]``.
    """
    return bursts_isi_max(spikes_per_channel, 0.1, 10, 0.0)


# ---------------------------------------------------------------------------
# DrCell1 Burstdetection_SELINGER (burstdetection.m:220-377)
# ---------------------------------------------------------------------------

def _otsu_threshold_from_counts(counts):
    """Otsu's method on a histogram — port of burstdetection.m:301-317.

    MATLAB details kept: ``max()`` ignores NaN (division 0/0 in the
    first / last bin), *all* argmax positions are averaged
    (``mean(find(sigma_b_squared == maxval))``) and rounded
    half-away-from-zero.
    """
    counts = np.asarray(counts, dtype=float)
    total = counts.sum()
    if total <= 0:
        return None
    nbins = counts.size
    p = counts / total
    omega = np.cumsum(p)
    mu = np.cumsum(p * np.arange(1, nbins + 1))
    mu_t = mu[-1]
    with np.errstate(divide="ignore", invalid="ignore"):
        sigma_b = (mu_t * omega - mu) ** 2 / (omega * (1 - omega))
    maxval = np.nanmax(sigma_b) if np.all(np.isnan(sigma_b)) \
        else np.nanmax(sigma_b)
    if not np.isfinite(maxval):
        return None
    idx = np.flatnonzero(sigma_b == maxval)
    if idx.size == 0:
        return None
    return int(np.floor(idx.mean() + 0.5))    # MATLAB round()


def bursts_selinger(spikes_per_channel, th_min_s=0.1,
                    flag_all_el=True):
    """Selinger burst detection — port of Burstdetection_SELINGER.

    Builds the (log10) ISI histogram — pooled over all electrodes when
    ``flag_all_el`` (DrCell1's ``'selinger'`` case), per electrode
    otherwise (``'selinger_one_el'``) — with ``ceil(sqrt(n))`` bins,
    zeroes bins at <= 1 ms (``elements(xvalues <= -3) = 0``), finds the
    Otsu threshold ``TH = 10^bin_center`` and floors it at
    ``TH_min`` (DrCell1 default 100 ms), then runs
    :func:`bursts_isi_max` with ``SIB_min=3, IBI_min=0``.

    Returns ``(bursts, thresholds)`` (bursts as in
    :func:`bursts_isi_max`).
    """
    spikes_per_channel = list(spikes_per_channel)
    n_ch = len(spikes_per_channel)
    trains = [np.sort(np.asarray(t, dtype=float).ravel()[np.asarray(
        t, dtype=float).ravel() > 0]) for t in spikes_per_channel]

    # burstdetection.m:223: fallback when the whole matrix has <= 3 rows
    if max((len(t) for t in trains), default=0) <= 3:
        th = np.full(n_ch, 0.1)
        return (bursts_isi_max(trains, th, 3, 0.0), th)

    def isis_of(train):
        return np.diff(train) if len(train) > 1 else np.array([])

    all_isis = [isis_of(t) for t in trains]

    th = np.zeros(n_ch)
    pooled = (np.concatenate([i[i > 0] for i in all_isis])
              if any(len(i) for i in all_isis) else np.array([]))
    for ch in range(n_ch):
        if flag_all_el:
            sel = pooled
        else:
            sel = all_isis[ch][all_isis[ch] > 0] if ch < len(all_isis) \
                else np.array([])
        if len(sel) == 0:
            th[ch] = 0.0
            continue
        log_isi = np.log10(sel)
        nbins = int(np.ceil(np.sqrt(len(log_isi))))
        elements, edges = np.histogram(log_isi, bins=nbins)
        bin_width = edges[1] - edges[0]
        bin_centers = edges[:-1] + bin_width / 2.0
        elements = elements.astype(float)
        elements[bin_centers <= -3] = 0.0        # drop <= 1 ms
        idx = _otsu_threshold_from_counts(elements)
        if idx is None:
            TH = 0.0
        else:
            TH = float(10 ** bin_centers[idx])
        if TH < th_min_s:
            TH = th_min_s
        th[ch] = TH
    bursts = bursts_isi_max(trains, th, 3, 0.0)
    return bursts, th


# ---------------------------------------------------------------------------
# DrCell1 Burstdetection_KAPUCU (burstdetection.m:151-218)
# ---------------------------------------------------------------------------

def bursts_kapucu(spikes_per_channel):
    """Kapucu burst detection — port of Burstdetection_KAPUCU.

    Per electrode (needs >= 3 spikes): ISI histogram with 100 bins
    over ``[0, max(ISI)]``; ``CMA = cumsum(counts) / (1..bins)``; the
    reference bin is the *first* maximum of the CMA; the skewness of
    the ISIs picks ``alpha1``/``alpha2`` (skew<1: 1/0.5, <4: 0.7/0.5,
    <9: 0.5/0.3, else 0.3/0.1); the ISI threshold is the first bin
    after the reference where ``CMA <= CMA_max * alpha1``, converted
    to seconds.  Electrodes without enough spikes get threshold 0 (no
    bursts), like MATLAB's implicit zero-extension.

    Edge case (documented deviation): when the CMA maximum falls into
    the **last** histogram bin — near-uniform ISI trains, all ISIs in
    one bin — MATLAB's ``CMA_cut(1:Maximum_Bin) = []`` empties the
    search array and ``threshold_alpha1_array(1,1)`` raises an
    index-out-of-bounds error (``burstdetection.m:207, 211``): DrCell1
    *crashes* on such an electrode.  The port returns no threshold for
    that electrode (threshold stays 0, no bursts) instead of crashing.

    Returns ``(bursts, thresholds)``.
    """
    spikes_per_channel = list(spikes_per_channel)
    n_ch = len(spikes_per_channel)
    trains = [np.sort(np.asarray(t, dtype=float).ravel()[np.asarray(
        t, dtype=float).ravel() > 0]) for t in spikes_per_channel]

    min_spikes = 3
    th = np.zeros(n_ch)
    for ch, train in enumerate(trains):
        if len(train) < min_spikes:
            continue
        isis = np.diff(train)
        if len(isis) == 0:
            continue
        max_time = float(isis.max())
        if max_time <= 0:
            continue
        elements, edges = np.histogram(isis, bins=100,
                                        range=(0.0, max_time))
        bins = len(elements)
        bin_size = edges[1] - edges[0]
        cma = np.cumsum(elements) / np.arange(1, bins + 1)
        max_bin = int(np.flatnonzero(cma == cma.max())[0])  # first max

        skw = float(_scipy_skew(isis, bias=True))  # MATLAB skewness
        if skw < 1:
            alpha1, alpha2 = 1.0, 0.5        # noqa: F841 (alpha2 unused)
        elif skw < 4:
            alpha1, alpha2 = 0.7, 0.5        # noqa: F841
        elif skw < 9:
            alpha1, alpha2 = 0.5, 0.3        # noqa: F841
        else:
            alpha1, alpha2 = 0.3, 0.1        # noqa: F841

        cma_alpha1 = cma[max_bin] * alpha1
        cma_cut = cma[max_bin + 1:]                 # CMA_cut(1:Max)=[]
        below = np.flatnonzero(cma_cut <= cma_alpha1)
        if below.size == 0:
            continue
        threshold_bin = int(below[0]) + 1 + max_bin  # + Maximum_Bin
        th[ch] = threshold_bin * bin_size

    bursts = bursts_isi_max(trains, th, 3, 0.0)
    return bursts, th


# ---------------------------------------------------------------------------
# BurstParameterCalculation.m (subset)
# ---------------------------------------------------------------------------

def burst_parameter_calculation(bursts, n_channels, rec_dur):
    """Per-electrode and chip-level burst statistics (subset).

    Port of ``BurstParameterCalculation.m``: ``N`` (bursts), ``BR``
    [1/min], mean BD / SIB / IBI per electrode (means over the
    electrode's bursts, 0 when none) and the chip-level
    ``ae*`` values (means over the *non-zero* per-electrode values,
    like MATLAB's ``mean(nonzeros(...))``).
    """
    per_ch = {ch: [] for ch in range(n_channels)}
    for ch, beg, end, n_spikes in bursts:
        per_ch.setdefault(ch, []).append((beg, end, n_spikes))

    stats = {"N": np.zeros(n_channels),
             "BR": np.zeros(n_channels),
             "BDmean": np.zeros(n_channels),
             "SIBmean": np.zeros(n_channels),
             "IBImean": np.zeros(n_channels)}
    for ch, items in per_ch.items():
        if not items:
            continue
        stats["N"][ch] = len(items)
        stats["BR"][ch] = len(items) / rec_dur * 60.0
        stats["BDmean"][ch] = float(np.mean(
            [e - b for b, e, _ in items]))
        stats["SIBmean"][ch] = float(np.mean(
            [n for _, _, n in items]))
        if len(items) > 1:
            stats["IBImean"][ch] = float(np.mean(
                [items[i][0] - items[i - 1][1]
                 for i in range(1, len(items))]))

    chip = {}
    for key, short in (("BR", "aeBR"), ("BDmean", "aeBD"),
                      ("SIBmean", "aeSIB"), ("IBImean", "aeIBI")):
        nz = stats[key][stats[key] > 0]
        chip[short] = float(nz.mean()) if nz.size else 0.0
    chip["aeN"] = int(stats["N"].sum())       # total bursts (DrCell1 aeN)
    return stats, chip


# ---------------------------------------------------------------------------
# mea-drug-effect-workflow production semantics
# ---------------------------------------------------------------------------

def detect_bursts_workflow(spikes_per_channel, isi_threshold,
                           min_spikes_in_burst=3, min_burst_rate=0.0,
                           duration_s=None):
    """ISI-threshold bursts, mea-drug-effect-workflow semantics.

    Port of ``lib/features/bursts.py::_detect_bursts_for_one_channel``
    + the per-electrode ``min_burst_rate`` filter of ``calc_features``:
    segments are split where ``ISI > isi_threshold``; segments with at
    least ``min_spikes_in_burst`` spikes are bursts; electrodes whose
    burst rate (bursts / duration) is below ``min_burst_rate`` are
    dropped entirely.

    Returns ``[(channel, start_s, end_s, n_spikes), ...]`` — the same
    tuple shape as :func:`bursts_isi_max` (with ``IBI_min = 0`` the
    two segmentations are identical; enforced by tests).

    Quoted burst counts must name the parameter that produced them.
    Worked example (Japan RAW test slice, 60–90 s window, 64
    electrodes, 2983 detected spikes): ``isi_threshold = 0.1`` with no
    rate filter gives **249** bursts; the registered ``bursts_100ms``
    GUI preset (``min_burst_rate = 0.05`` Hz) drops the 13 electrodes
    that burst exactly once in 30 s (1/30 Hz < 0.05 Hz) → **236**.
    ``isi_threshold = 1.0`` gives **143** with and without the preset
    filter (0.005 Hz × 30 s = 0.15 — not binding for any electrode).
    ``IBI_min`` is *not* a parameter of this function at all; in the
    DrCell1 port :func:`bursts_isi_max` it changes nothing on this
    recording (249 with IBI_min = 0.05 as without).  See
    ``docs/numerics-validation.md`` §0.7.
    """
    out = []
    for ch, times in enumerate(spikes_per_channel):
        t = np.sort(np.asarray(times, dtype=float).ravel())
        # NOTE: no t>0 filter here — mea-drug-effect-workflow passes
        # real spike trains that may contain t = 0.  (The DrCell1
        # Burstdetection_ISImax port keeps its nonzeros() semantics of
        # dropping 0-padded entries; real TS data has no t = 0 spikes.)
        if len(t) < min_spikes_in_burst:
            continue
        isis = np.diff(t)
        starts, ends = [], []
        in_burst = False
        seg_start = 0
        for i, isi in enumerate(isis):
            if isi <= isi_threshold:
                if not in_burst:
                    in_burst = True
                    seg_start = i
            else:
                if in_burst:
                    in_burst = False
                    if (i + 1) - seg_start >= min_spikes_in_burst:
                        starts.append(seg_start)
                        ends.append(i + 1)
        if in_burst:
            if len(t) - seg_start >= min_spikes_in_burst:
                starts.append(seg_start)
                ends.append(len(t))
        if not starts:
            continue
        if min_burst_rate > 0 and duration_s and duration_s > 0:
            if len(starts) / duration_s < min_burst_rate:
                continue
        out.extend((ch, float(t[a]), float(t[b - 1]), int(b - a))
                   for a, b in zip(starts, ends))
    return out


def detect_network_bursts_event_overlap(bursts, min_active_bursts=3,
                                        min_duration=0.1):
    """Network bursts by event overlap (mea-drug-effect-workflow port).

    Sweep line over the per-channel burst intervals: a network burst is
    a maximal interval in which at least ``min_active_bursts``
    electrodes are simultaneously bursting and which lasts at least
    ``min_duration`` [s].  At equal times ``+1`` events are processed
    before ``-1`` events (``events.sort(key=lambda x: (x[0], -x[1]))``).

    ``bursts``: ``[(channel, start, end, n_spikes), ...]`` (any
    per-channel burst list).  Returns ``[(start_s, end_s), ...]``.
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
            if t - network_start >= min_duration:
                network_bursts.append((network_start, t))
            network_start = None
    if network_start is not None and \
            events[-1][0] - network_start >= min_duration:
        network_bursts.append((network_start, events[-1][0]))
    return network_bursts
