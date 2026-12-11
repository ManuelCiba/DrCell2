"""Spike detection — ports of DrCell1's threshold pipeline.

Two stages, exactly as in DrCell1:

1. :func:`calculate_threshold` — port of
   ``shared/Spikedetection/calculateThreshold.m`` (the *non-simple*,
   automatic path that ``Neuro.m``'s "Calculate" button runs): search
   spike-free noise windows (std < ``Std_noisewindow``), collect
   ``2 s`` worth of them per electrode into a buffer ``CALC``, and set
   the negative threshold to ``-Multiplier * COL_RMS`` where
   ``COL_RMS = sqrt(mean(CALC.^2))``.  Electrodes on which no
   spike-free window is found before half the recording are flagged
   "noisy" and get threshold 10000 (i.e. no spikes — DrCell1's
   sentinel value, ``calculateThreshold.m:171``).

   GUI defaults (``Neuro.m``): multiplier 5 (``CELL_sensitivityBox``),
   ``Std_noisewindow`` 5 (``STD_noisewindow`` edit box),
   ``Size_noisewindow`` 50 ms (box value 50 / 1000 —
   ``Neuro.m:4183``).

2. :func:`detect_spikes_threshold` — port of
   ``shared/Spikedetection/spikedetection.m`` (negative spikes): all
   samples below the threshold form runs; the spike time is the time
   of the **minimum** sample within the run (``spikedetection.m:198``
   ``[Amp, I] = min(SEARCH)``), the amplitude that minimum value.
   Single-sample runs use that sample directly.

Fidelity notes (``docs/numerics-validation.md``):

* window starts are 1-based in MATLAB (``int32(0.01*SaRa+1)``); the
  0-based port starts at ``int(0.01*fs)`` — a possible ±1 sample
  offset of the noise-window grid (affects COL_RMS only through the
  window contents; Tier-B hazard);
* ``spikedetection.m:136-138`` zeros the mask of channel 1 for
  recordings with more than 60 electrodes (``M2(:,1) = 0``) — almost
  certainly a MATLAB indexing bug (it kills one *column*, not one
  *row*).  DrCell2 does **not** replicate it; the deviation is
  documented;
* dynamic thresholds (``DynamicThreshold``) are not ported yet.
"""

from __future__ import annotations

import numpy as np

__all__ = ["calculate_threshold", "detect_spikes_threshold",
           "NOISY_THRESHOLD"]

#: DrCell1 sentinel for "no valid threshold" (calculateThreshold.m:171)
NOISY_THRESHOLD = 10000.0

#: Neuro.m defaults
DEFAULT_MULTIPLIER = 5.0        # CELL_sensitivityBox
DEFAULT_STD_NOISEWINDOW = 5.0  # STD_noisewindow
DEFAULT_SIZE_NOISEWINDOW = 0.05  # s — GUI '50' / 1000 (Neuro.m:4183)


def calculate_threshold(raw, fs, multiplier=DEFAULT_MULTIPLIER,
                        std_noisewindow=DEFAULT_STD_NOISEWINDOW,
                        size_noisewindow=DEFAULT_SIZE_NOISEWINDOW):
    """DrCell1 threshold calculation (auto, non-simple path).

    Parameters
    ----------
    raw : (n_ch, n_samples) array
    fs : sampling rate [Hz]
    multiplier : threshold factor (DrCell1 GUI: 5)
    std_noisewindow : a window counts as "spike-free" when its std is
        below this value (DrCell1 GUI: 5)
    size_noisewindow : noise-window length [s] (DrCell1 GUI: 0.05)

    Returns
    -------
    thresholds : (n_ch,) negative thresholds (``-multiplier * COL_RMS``;
        ``NOISY_THRESHOLD`` for electrodes without a spike-free window)
    col_rms : (n_ch,) RMS of the collected spike-free noise
    elec_check : (n_ch,) bool — spike-free windows were found
    """
    raw = np.asarray(raw, dtype=np.float64)
    if raw.ndim != 2:
        raise ValueError("raw must be (n_channels, n_samples)")
    fs = float(fs)
    n_ch, n_samples = raw.shape

    win_len = int(size_noisewindow * fs)          # samples per window
    if win_len < 2:
        raise ValueError("size_noisewindow too small for this fs")
    need_windows = int(np.ceil(2.0 / size_noisewindow))  # 2 s of noise
    step_ok = win_len                              # accepted: full step
    step_bad = win_len // 2                        # rejected: half step

    thresholds = np.full(n_ch, NOISY_THRESHOLD)
    col_rms = np.zeros(n_ch)
    elec_check = np.zeros(n_ch, dtype=bool)

    for ch in range(n_ch):
        signal = raw[ch]
        calc = np.empty(0, dtype=np.float64)
        n_win = 0
        start = int(0.01 * fs)                     # MATLAB +1, 0-based
        half_recording = n_samples // 2
        while n_win < need_windows:
            end = start + win_len
            if end > n_samples:
                break
            sigma = signal[start:end].std()
            if 0.0 < sigma < std_noisewindow:
                calc = np.concatenate(
                    (calc, signal[start:end]))
                n_win += 1
                start += step_ok
            else:
                start += step_bad
                if end > n_samples:
                    break
                # calculateThreshold.m:118: give up past half the
                # recording when nothing was found
                if start > half_recording and n_win == 0:
                    n_win = -1                     # flag: noisy
                    break
        if n_win <= 0 or calc.size == 0:
            continue                                # keeps sentinel
        # CALC is capped at 2*SaRa samples in DrCell1
        calc = calc[:int(2 * fs)]
        elec_check[ch] = True
        col_rms[ch] = np.sqrt(np.mean(calc ** 2))
        thresholds[ch] = -multiplier * col_rms[ch]
    return thresholds, col_rms, elec_check


def detect_spikes_threshold(raw, fs, thresholds, polarity="negative"):
    """DrCell1 spike detection: threshold-crossing runs, peak inside.

    Parameters
    ----------
    raw : (n_ch, n_samples) array
    fs : sampling rate [Hz]
    thresholds : (n_ch,) scalar threshold per channel (negative for
        negative polarity, positive for positive)
    polarity : "negative" | "positive"

    Returns
    -------
    spikes : list of sorted spike times [s] per channel
    amplitudes : list of peak amplitudes per channel
    """
    raw = np.asarray(raw, dtype=np.float64)
    if raw.ndim != 2:
        raise ValueError("raw must be (n_channels, n_samples)")
    fs = float(fs)
    n_ch, n_samples = raw.shape
    thresholds = np.asarray(thresholds, dtype=float).ravel()
    if thresholds.size != n_ch:
        raise ValueError("need one threshold per channel")

    spikes, amplitudes = [], []
    for ch in range(n_ch):
        th = thresholds[ch]
        if th >= NOISY_THRESHOLD or th <= -NOISY_THRESHOLD:
            spikes.append(np.array([]))
            amplitudes.append(np.array([]))
            continue
        signal = raw[ch]
        if polarity == "negative":
            mask = signal < th
            peak_of = np.argmin
        elif polarity == "positive":
            mask = signal > th
            peak_of = np.argmax
        else:
            raise ValueError(f"unknown polarity {polarity!r}")

        # contiguous runs of the mask  (spikedetection.m:184-205)
        edges = np.flatnonzero(np.diff(mask.astype(np.int8)))
        run_starts = np.flatnonzero(
            mask & ~np.concatenate(([False], mask[:-1])))
        run_ends = np.flatnonzero(
            mask & ~np.concatenate((mask[1:], [False]))) + 1
        times, amps = [], []
        for s, e in zip(run_starts, run_ends):
            seg = signal[s:e]
            i = int(peak_of(seg))
            times.append((s + i) / fs)   # T(potspikebeg-1+I), 0-based
            amps.append(float(seg[i]))
        order = np.argsort(times)
        spikes.append(np.asarray(times, dtype=float)[order])
        amplitudes.append(np.asarray(amps, dtype=float)[order])
    return spikes, amplitudes
