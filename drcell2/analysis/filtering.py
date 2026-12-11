"""Preprocessing filter — port of DrCell1's ``shared/Filter/bandstop.m``.

DrCell1's default preprocessing ("Filter" button, tab 2 of ``Neuro.m``)
calls ``bandstop(RAW, f_edge, SaRa, ...)``; with the default
``lowerBoundary == 0`` it is **not** a band-stop but a *high-pass*:

.. code-block:: matlab

    filterName = 'HP_cheby2_order3_ripple20';
    [z, p, k] = cheby2(3, 20, f_edge*2/SaRa, 'high');
    [sos, g]   = zp2sos(z, p, k);
    Hd         = dfilt.df2tsos(sos, g);
    MM         = filter(Hd, MM);          % causal, along time

This module reproduces that path with ``scipy.signal``:

* ``cheby2(3, 20, 50, 'highpass', fs=fs, output='sos')`` — the same
  Chebyshev-II design (order 3, 20 dB stopband attenuation; MATLAB's
  normalised ``Wn = 2*f/fs`` equals scipy's Hz-with-``fs`` convention);
* ``sosfilt`` — a causal direct-form-II-transposed cascade, like
  MATLAB's ``filter`` on a ``df2tsos`` object.  **``filtfilt`` (zero
  phase) would NOT match DrCell1** and must not be used when golden
  files are compared.

Fidelity notes (``docs/numerics-validation.md``):

* DrCell1 filters in ``single`` precision; this port computes in
  float64 and casts the result back to the input dtype;
* coefficient equality MATLAB-vs-scipy is *expected* (same bilinear
  design) but NOT golden-file verified in this sandbox (no MATLAB);
* the saved fallback ``filterParameter_HP_50Hz.mat`` in DrCell1
  contains ``a, b`` for one specific ``SaRa`` — DrCell2 always designs
  for the file's actual sample rate instead.
"""

from __future__ import annotations

import numpy as np
from scipy.signal import cheby2, sosfilt

__all__ = ["cheby2_highpass", "DRCELL_FILTER_NAME"]

#: DrCell1 bandstop.m:14
DRCELL_FILTER_NAME = "HP_cheby2_order3_ripple20"


def cheby2_highpass(raw, fs, f_edge=50.0, order=3, stop_atten_db=20.0):
    """Causal Chebyshev-II high-pass, DrCell1's default preprocessing.

    Parameters
    ----------
    raw : (n_ch, n_samples) array
    fs : sampling rate [Hz]
    f_edge : cut-off [Hz] (DrCell1 GUI default: 50)
    order, stop_atten_db : DrCell1 fixed design parameters.

    Returns
    -------
    New ``(n_ch, n_samples)`` array (same dtype as the input).
    """
    raw = np.asarray(raw)
    if raw.ndim != 2:
        raise ValueError("raw must be (n_channels, n_samples)")
    fs = float(fs)
    f_edge = float(f_edge)
    if fs <= 0:
        raise ValueError("fs must be positive")
    if not 0 < f_edge < fs / 2:
        raise ValueError(f"f_edge={f_edge} must be in (0, fs/2)")

    sos = cheby2(order, stop_atten_db, f_edge, btype="highpass",
                 fs=fs, output="sos")
    out = sosfilt(sos, raw.astype(np.float64, copy=False), axis=1)
    return out.astype(raw.dtype, copy=False)
