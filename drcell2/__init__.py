"""DrCell2 — next-generation MEA analysis workbench (skeleton).

Neuron / Cardio mode GUI for multielectrode-array recordings:
data import, preprocessing, spike detection, spike sorting,
postprocessing (spike features, bursts, synchrony, connectivity)
and export.

This package is the Python port of the MATLAB DrCell1 toolbox.
The MATLAB sources (``Cardio/``, ``Neuro/``, ``shared/``) stay untouched
in this repository as the behavioural reference for the port.

Run the GUI skeleton::

    python run.py                     # alias, works from any directory
    python -m drcell2.gui             # canonical (from the repository root)
    python -m drcell2.gui --demo --screenshot shot.png
"""

__version__ = "0.1.0.dev0"
