# DrCell2 GUI skeleton (Python/PySide6)

First runnable skeleton of the DrCell2 GUI — the Python port of the MATLAB
DrCell1 toolbox. Design decisions: [`docs/gui-design.md`](../docs/gui-design.md).
STTW/SWTTEO fidelity check: [`docs/sttw-check.md`](../docs/sttw-check.md).
Numerics validation plan: [`docs/numerics-validation.md`](../docs/numerics-validation.md).

![DrCell2 skeleton — dark theme, raster view](../docs/screenshots/view3_raster_overlays_drcell-dark.png)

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
  Postprocessing / Export / Tools) holding action buttons; every button
  opens a parameter pop-up (extensible action registry — see
  `gui/actions.py`).
* Neuron / Cardio mode switch (filters mode-specific actions).
* Always-visible central view, switchable between DrCell1's two electrode
  views (all-electrodes-1 s; electrode-rows full-recording, scrollable —
  4 rows visible by default, explicit page setting), a raster view with
  burst / network-burst / spike-contrast / TSPE overlays, and a 2-D
  feature map.
* 4 themes: DrCell Classic light/dark (DrCell1's button colours) and
  Ubuntu-inspired light/dark. Ctrl+L / Ctrl+D switch light/dark.
* `--demo` loads a synthetic recording so all views render without data.

## Status

Skeleton only — buttons log to the status bar instead of running analysis.
No file I/O, no spike detection, no features are wired yet. MATLAB DrCell1
(`Cardio/`, `Neuro/`, `shared/`, `DrCell.m`) remains untouched in this
repository as the behavioural reference for the port.

## Sandbox test recipe (this repo was verified with)

```bash
python -m venv .venv/gui && .venv/gui/bin/pip install PySide6-Essentials numpy matplotlib
LD_LIBRARY_PATH=<extracted libGL/libEGL/libxkbcommon/libdbus> \
QT_QPA_PLATFORM=offscreen .venv/gui/bin/python -m drcell2.gui --demo \
    --screenshot docs/screenshots/view1_signal_all_drcell-light.png
```

(The system-library workaround is only needed in stripped containers where
`libGL.so.1` is missing — a normal desktop needs none of it.)
