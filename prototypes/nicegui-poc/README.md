# DrCell2 NiceGUI proof-of-concept — THROWAWAY

This directory is **not product code** and is deliberately excluded from the
`drcell2` package and the test suite. It is the working prototype behind
[`docs/nicegui-evaluation.md`](../../docs/nicegui-evaluation.md) — kept in the
repo so the evaluation can be re-run, extended or played with, without
pretending to be a supported part of DrCell2.

## What it does

A single-page NiceGUI app that:

- serves a page and auto-loads a real recording (Labview TS, 60 ch,
  9252 spikes) through `drcell2.analysis`,
- renders an interactive spike raster (ECharts scatter with zoom/pan),
- re-runs real burst detection when the ISI-threshold slider or the
  algorithm selector change (`detect_bursts_workflow` / `bursts_selinger` /
  `bursts_kapucu`),
- computes and renders a Selinger-CC heatmap and a Spike-Contrast curve,
- runs the full DrCell1 detection pipeline on the Japan RAW 30 s slice in a
  worker thread with streamed stage/progress updates (linear progress +
  log),
- and packages into a working PyInstaller build (one-folder and one-file).

## How to run

```bash
# one-time venv (nicegui is NOT a drcell2 runtime dependency)
python3 -m venv --system-site-packages .venv-nicegui   # needs numpy/scipy/h5py/pyspike importable
.venv-nicegui/bin/pip install nicegui pyinstaller websocket-client

# serve the app (test data must exist; override with DRCELL2_TESTDATA)
DRCELL2_TESTDATA=/path/to/Testdata .venv-nicegui/bin/python app.py
# -> open http://127.0.0.1:8770/

# headless interaction test (no browser needed)
.venv-nicegui/bin/python test_headless.py

# socket.io transport test (against a running app.py)
.venv-nicegui/bin/python test_socketio.py 8770

# PyInstaller
.venv-nicegui/bin/pyinstaller poc.spec --noconfirm           # one-folder -> dist/
POC_ONEFILE=1 .venv-nicegui/bin/pyinstaller poc.spec --noconfirm  # one-file -> dist-onefile/
```

## Status

Everything in `docs/nicegui-evaluation.md` §"What was verified" was
verified by actually running these scripts (2026-12-16, Linux sandbox,
NiceGUI 3.19.0, PyInstaller 6.22.3). The one thing that could NOT be
verified there is rendering inside a real browser — no browser exists in
that environment; server-side evidence (embedded element tree in the HTML,
socket.io handshake, headless `nicegui.testing.User` simulation) is what the
evaluation rests on.
