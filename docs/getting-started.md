# DrCell2 — Getting started

How to install and start DrCell2 (the Python/PySide6 port of the MATLAB
DrCell toolbox). The MATLAB DrCell1 stays in this repository as the
behavioural reference — see the repository README for the legacy MATLAB
instructions.

## Requirements

* **Python ≥ 3.10** (this guide was verified with **Python 3.10.22** and
  PySide6-Essentials **6.12.1** on Linux).
* Windows, macOS and Linux desktops all work — PySide6 wheels exist for
  all three. On a *headless* Linux server, see Troubleshooting below.

## 1. Install

From the repository root:

```bash
python -m venv .venv
# Windows:       .venv\Scripts\activate
# macOS / Linux: source .venv/bin/activate

python -m pip install -r drcell2/requirements.txt
```

That installs PySide6-Essentials, numpy, scipy, h5py, pyspike, matplotlib
and Pillow (`drcell2/requirements.txt`). Note: **pyspike** builds a small
C extension — on systems with a noexec `/tmp` install it with
`TMPDIR=<writable-dir> python -m pip install pyspike`.

## 2. Start the GUI

One command, from the repository root:

```bash
python run.py            # empty window
python run.py --demo     # with a synthetic 60-electrode recording
```

You should see a window titled **"DrCell2 — MEA analysis workbench
(skeleton)"**: 7 tabs (Data / Preprocessing / Spike Detection / Spike
Sorting / Feature calculation / Export / Tools) holding action buttons, a
sidebar (Neuron/Cardio mode, plot style, overlays, theme) and the
always-visible recording view below. The default theme is `drcell-dark`;
themes are switchable in the sidebar (Ctrl+L / Ctrl+D toggle light/dark).

`python run.py` is a documented alias for the canonical module entry
point:

```bash
python -m drcell2.gui    # identical to python run.py, but must be
                         # started from the repository root
```

(`python -m drcell2.gui` resolves the package via the current directory
because the repo has no `pyproject.toml`/`setup.py` yet; `run.py` also
works from any other working directory.)

## 3. Load your own data

Interactive: **Data tab → "Import recording…"** (file dialog for
`*_RAW.mat *_TS.mat *.mat`), or from the command line:

```bash
# a spike-time file (TS) — loads completely:
python run.py --load path/to/000uM_180s_merged_TS.mat

# a raw-signal file (RAW, can be gigabytes) — load a time window, e.g. 60–90 s:
python run.py --load path/to/01_pre_spon_RAW.mat --load-start 60 --load-end 90

# additionally restrict channels (1-based, e.g. electrodes 1-16 and 20):
python run.py --load path/to/01_pre_spon_RAW.mat --load-start 60 --load-end 90 \
    --load-channels "1-16, 20"
```

The status bar confirms what is loaded, e.g.
`loaded 000uM_180s_merged_TS.mat   |   000uM_180s_merged_TS.mat (TS) — 60 electrodes, 10.0 kHz, 180 s`
(partial RAW loads add `window 60–90 s of 600 s`).

### Data formats DrCell2 accepts

* **DrCell-native `_RAW.mat`** (raw signals: fields `M, T, SaRa, rec_dur,
  EL_NUMS, EL_NAMES, …`) — MATLAB **v7** and **v7.3/HDF5**; partial
  time-window/channel loads for big files.
* **DrCell-native `_TS.mat`** (spike times: `SPIKEZ.TS`, seconds,
  0-padded, plus `AMP` amplitudes) — v7 and v7.3; the signal views
  reconstruct amplitude stems lazily.
* Not yet ported (buttons honestly report "port pending"): Axion `.spk`,
  MCS `.h5`, 3brain `.brw/.bxr` vendor readers, spike sorting, export.

## Command-line options

```
python run.py --help
  --demo                    load a synthetic recording
  --load MAT                load a real DrCell _RAW.mat/_TS.mat file
  --load-start S            time-window start for --load (RAW files)
  --load-end S              time-window end (0 = whole file)
  --load-channels SPEC      channel subset, 1-based (e.g. '1-16, 20')
  --theme NAME              start-up theme (drcell-light/drcell-dark/
                            mauve-light/mauve-dark)
  --offscreen               force Qt offscreen platform (headless)
  --screenshot PNG          save a screenshot and keep running
  --gallery DIR             save demo screenshots of all views and exit
```

For **headless** use (servers, CI), add `--offscreen` and, to make a
screenshot run terminate automatically:

```bash
DRCELL2_EXIT_AFTER_SCREENSHOT=1 python run.py --demo --offscreen --screenshot shot.png
QT_QPA_PLATFORM=offscreen python -m drcell2.gui --demo --gallery docs/screenshots
```

## Tests

46 headless tests, all passing (verified 2026-12-16: **~82 s** on this
1-CPU sandbox with the real test data present; the 29 analysis tests
alone run in ~8 s and need no GUI dependency — of the 17 GUI-level
tests, the two launcher-shim tests spawn Python subprocesses, which is
what costs the extra time on slow machines):

```bash
QT_QPA_PLATFORM=offscreen python -m unittest discover -s drcell2/tests
```

(The real-data tests skip cleanly when
`ObsidianVault/Projects/DrCell2/Testdata` is absent.)

## Building a standalone app

You can hand people a DrCell2 that runs **without installing Python**:
[`drcell2.spec`](../drcell2.spec) is a tested [PyInstaller](https://pyinstaller.org)
recipe. Build it *inside your normal DrCell2 venv* after adding the tool:

```bash
python -m pip install pyinstaller          # build-time only, not a runtime dep

pyinstaller --clean --noconfirm drcell2.spec               # one-folder app
DRCELL2_ONEFILE=1 pyinstaller --clean --noconfirm drcell2.spec  # single file
```

* **One-folder** → `dist/DrCell2/` (Linux/macOS) or `dist\DrCell2\` (Windows),
  a directory you ship zipped. Double-click `DrCell2(.exe)`. Starts faster
  and is the more robust variant (no self-extraction, friendlier to
  antivirus).
* **One-file** → `dist/DrCell2` (Linux/macOS) or `dist\DrCell2.exe`
  (Windows), a single ~120–150 MB file that unpacks itself to a temp
  directory on every start — the "double-clickable single file" feel,
  at the cost of slower startup and occasional antivirus false positives
  (unsigned packed executables are a classic heuristic trigger; code
  signing is the real fix if that becomes a problem).

Set `DRCELL2_CONSOLE=0` to build without the console window (on Windows
that is the friendier default for end users — stdout is then lost).

**Cross-platform = one build per operating system.** A Linux build does not
run on Windows: PyInstaller does not cross-compile, it *packages the
Python it runs in*. To ship all three platforms, run the build once per
OS — by hand, or via the tag-triggered workflow
[`ci/build-artifacts.yml`](../ci/build-artifacts.yml) (never run yet at
the time of writing — treat its first run as an experiment; to activate
it, move the file to `.github/workflows/`, one `git mv`).

**What was verified (Linux, PyInstaller 6.22.3, Python 3.10, PySide6
6.12.1, 1-CPU sandbox, 2026-12-14):** both variants build (one-folder
39 s → 328 MB, starts in ~4.6 s; one-file 100 s → 126 MB, starts in
~10.7 s including self-extraction) and the frozen app renders the
`--demo` window and loads a real `--load` file pixel-identically to the
unfrozen `python run.py`. The pyspike compiled backends are bundled via
the spec's `hiddenimports` (without them PyInstaller's analysis can miss
the try/except backend import and pyspike silently falls back to its
~100× slower pure-Python path). Not verified here: Windows and macOS
builds (no such machine in the sandbox), and `DRCELL2_CONSOLE=0`.

**The pyspike backends — why the hidden imports exist.** pyspike imports
its compiled modules (`pyspike.cython.cython_add`, `cython_distances`,
`cython_directionality`, `cython_get_tau`, `cython_profiles`,
`cython_simulated_annealing`) inside `try/except` blocks: if they are
missing, it *silently* falls
back to a pure-Python implementation that is roughly **100× slower** —
no error, no warning, the ISI-/SPIKE-distance matrices just take ages.
Three consequences:

* **Source installs:** `pip install pyspike` compiles the backends
  automatically — *if* a C compiler and an executable temp directory are
  available (`/tmp` mounted `noexec` needs `TMPDIR=<writable-dir>`, see
  the note in `drcell2/requirements.txt`).
* **Check after installing:** `python -c "import
  pyspike.cython.cython_profiles"` — an `ImportError` means you are on
  the slow path (the test suite reports this as a skip, not a failure:
  `test_pyspike_cython_backend_or_documented_fallback`).
* **Frozen builds:** PyInstaller's static analysis cannot see the
  `try/except` import, so `drcell2.spec` pins all six backends in
  `hiddenimports` — verified necessary (a control build without them
  failed with `ModuleNotFoundError: pyspike.cython.cython_get_tau`).

## Troubleshooting Qt

**`ImportError: libGL.so.1: cannot open shared object file`** (headless or
minimal Linux): Qt links against the OpenGL client libraries. Install
them once — Debian/Ubuntu:

```bash
sudo apt install libgl1 libegl1 libxkbcommon0 libdbus-1-3
```

(or, without root, extract those `.so` files somewhere and point
`LD_LIBRARY_PATH` at the directory — this is what the sandbox recipes
do). A normal desktop already has them.

**`qt.qpa.plugin: Could not load the Qt platform plugin "xcb"`** on a
machine without a display: nothing is broken — run headless with
`--offscreen` (or `QT_QPA_PLATFORM=offscreen`). With Wayland trouble on a
desktop, force X11 with `QT_QPA_PLATFORM=xcb`.

**`DrCell2 could not start: No module named 'PySide6'`** (printed by
`run.py`): the dependencies are missing — install them (step 1). If a
*different* module is named, it is still missing from the active
environment; make sure you activated the right venv.

**Windows:** no known special cases; use a normal user install of Python
3.10+ and a venv. **macOS:** a python.org interpreter works; if
Qt complains about a non-framework build, install
`python.org`-supported PySide6 or use Homebrew Python.

If the window starts but the plot area is blank: that is expected before
any recording is loaded — use `--demo`, `--load`, or Data → Import.

## Where to read on

* GUI architecture and design decisions: [`gui-design.md`](gui-design.md)
* What is ported and how faithful: [`numerics-validation.md`](numerics-validation.md)
  §0 and [`drcell2/README.md`](../drcell2/README.md)
* STTW check against Lieb et al. 2017: [`sttw-check.md`](sttw-check.md)
