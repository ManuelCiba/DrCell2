"""DrCell2 analysis package — the ported DrCell1 / workflow numerics.

Modules
-------
``drcell1_io``      DrCell ``_RAW.mat`` / ``_TS.mat`` readers (v7 +
                    v7.3), Recording object, electrode layouts.
``filtering``       DrCell1 default preprocessing (causal Chebyshev-II
                    50 Hz high-pass, bandstop.m port).
``spikedetection``  DrCell1 threshold calculation + spike detection
                    (calculateThreshold.m / spikedetection.m ports).
``bursts``          burst detection (DrCell1 ISImax / Selinger /
                    Kapucu ports + the mea-drug-effect-workflow
                    production semantics) and event-overlap network
                    bursts.
``synchrony``      Selinger CC + STTC (production ports) and PySpike
                    matrices.
``spikecontrast``   native Spike-Contrast curve (Ciba et al.).

Everything here is GUI-independent and unit-tested on synthetic data
plus the real test recordings (when present).  Golden-file comparison
against MATLAB DrCell1 outputs is pending — see
``docs/numerics-validation.md`` for the per-function fidelity notes
and hazards.
"""

from . import (bursts, drcell1_io, filtering, spikedetection,
               spikecontrast, synchrony)   # noqa: F401

__all__ = ["bursts", "drcell1_io", "filtering", "spikedetection",
           "spikecontrast", "synchrony"]
