# DrCell2 GUI skeleton (Python/PySide6)

Runnable skeleton of the DrCell2 GUI — the Python port of the MATLAB
DrCell1 toolbox. Design decisions: [`docs/gui-design.md`](../docs/gui-design.md).
STTW/SWTTEO fidelity check: [`docs/sttw-check.md`](../docs/sttw-check.md).
Numerics validation plan: [`docs/numerics-validation.md`](../docs/numerics-validation.md).

![DrCell2 — default theme, raster view with burst-variant overlays](../docs/screenshots/view1_raster_burst-variants_drcell-dark.png)

## Run

```bash
pip install -r drcell2/requirements.txt   # PySide6-Essentials, numpy, matplotlib
python -m drcell2.gui                     # interactive (empty window)
python -m drcell2.gui --demo              # interactive with a synthetic 60-electrode recording
```

Headless (CI / sandbox) with screenshots:

```bash
QT_QPA_PLATFORM=offscreen python -m drcell2.gui --demo --screenshot shot.png
QT_QPA_PLATFORM=offscreen python -m drcell2.gui --demo --gallery docs/screenshots
```

Programmatic:

```python
from drcell2.gui import app
app.main(demo=True, screenshot="shot.png", theme="drcell-dark")
```

## What you get

* 7 tabs (Data / Preprocessing / Spike Detection / Spike Sorting /
  **Feature calculation** / Export / Tools) holding action buttons; every
  button opens a parameter pop-up (extensible action registry — see
  `gui/actions.py`). Plottable feature buttons carry a "plot" checkbox
  that sends their result to the currently active recording view.
* Neuron / Cardio mode switch (filters mode-specific actions).
* Always-visible recording view with a **plot-style dropdown**
  (extensible registry — `gui/plotstyles.py`): raw signals (two DrCell1
  display modes; overlays: spikes, bursts, network bursts), raster plot
  (one overlay per computed burst / network-burst variant, e.g. ISI
  100 ms vs 1000 ms), pairwise-synchrony matrix (algorithm selectable),
  spike-contrast (binned train + curve over bin size), connectivity graph
  (TSPE + network measures), and the 2-D feature map.
* **Detection-variant registry** (`gui/detection.py`): one button per
  burst / network-burst variant — the production defaults `bursts_100ms`
  and `bursts_1000ms` (mea-drug-effect-workflow parameters) plus custom-
  parameter slots; the ISI-threshold and event-overlap algorithms run
  as demo ports on the synthetic recording.
* 4 themes with **drcell-dark as the default** (persisted across
  sessions): DrCell Classic light/dark (DrCell1's button colours) and
  Mauve light/dark (pink/purple, no orange). Contrast is WCAG-AA-tested.
  Ctrl+L / Ctrl+D switch light/dark.
* `--demo` loads a synthetic recording so all views render without data.

## Status

Skeleton — real analysis numerics are not ported yet. What runs on
button clicks: the demo ISI-threshold burst detector and event-overlap
network-burst merger (demo ports of the mea-drug-effect-workflow
implementations, on synthetic data, not yet golden-file validated), a
demo Selinger-CC corrcoef, and clearly-labelled placeholders for
everything else. No file I/O, no spike detection, no export. MATLAB
DrCell1 (`Cardio/`, `Neuro/`, `shared/`, `DrCell.m`) remains untouched
in this repository as the behavioural reference for the port.

## Sandbox test recipe (this repo was verified with)

```bash
python -m venv .venv/gui && .venv/gui/bin/pip install PySide6-Essentials numpy matplotlib
LD_LIBRARY_PATH=<extracted libGL/libEGL/libxkbcommon/libdbus> \
QT_QPA_PLATFORM=offscreen .venv/gui/bin/python -m unittest discover -s drcell2/tests
LD_LIBRARY_PATH=<extracted libGL/libEGL/libxkbcommon/libdbus> \
QT_QPA_PLATFORM=offscreen .venv/gui/bin/python -m drcell2.gui --demo \
    --screenshot docs/screenshots/view2_signal_all_drcell-dark.png
```

(The system-library workaround is only needed in stripped containers where
`libGL.so.1` is missing — a normal desktop needs none of it.)
