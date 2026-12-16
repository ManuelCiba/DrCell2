# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for DrCell2 — builds a standalone desktop app.

Usage (from the repository root, in the venv that has the runtime
dependencies *and* PyInstaller installed):

    pyinstaller --clean --noconfirm drcell2.spec               # one-folder app
    DRCELL2_ONEFILE=1 pyinstaller --clean --noconfirm drcell2.spec  # single file

(The toggle is an environment variable because PyInstaller does not
accept `--onefile`/`--onedir` when a spec file is given.)

Both variants end up in ``dist/``:

* one-folder → ``dist/DrCell2/`` (a directory you ship as a zip; starts
  faster, plays nicer with antivirus)
* one-file  → ``dist/DrCell2`` (Linux/macOS) or ``dist/DrCell2.exe``
  (Windows) — a single file that self-extracts to a temp dir at startup

A build is **per operating system**: build on Linux for Linux users, on
Windows for Windows users, on macOS for Mac users. A Linux binary does
not run on Windows. For a release, build all three (see
.github/workflows/build-artifacts.yml) — "cross-platform" here means
one artifact per OS, not one universal file.

Verified: Linux one-folder AND one-file builds (PyInstaller 6.22.3,
Python 3.10, PySide6 6.12.1) that start with `--demo --offscreen
--screenshot` and load a real file via `--load` — see
docs/getting-started.md > "Building a standalone app".
Windows/macOS builds use the same spec but have not been run yet.
"""

import os

# --- knobs -----------------------------------------------------------------
# DRCELL2_ONEFILE=1 -> single file; default (unset/0): one folder.
ONEFILE = os.environ.get("DRCELL2_ONEFILE", "0") == "1"
# A console window shows stdout (status prints, warnings). Set
# DRCELL2_CONSOLE=0 to build a windowed app with no console (on Windows
# this is the friendlier default for end users, at the cost of hiding
# log output).
CONSOLE = os.environ.get("DRCELL2_CONSOLE", "1") == "1"
NAME = "DrCell2"

# Modules that static analysis can miss:
# * drcell2.analysis.* is imported lazily *inside* GUI action functions
#   (modulegraph does find function-level imports, but make it explicit).
# * pyspike loads its compiled backend via try/except with a silent
#   pure-Python fallback — without the .so files the app still runs but
#   the ISI/SPIKE-distance matrices get ~100x slower. Keep them in
#   (why, and how to check for the fallback:
#   docs/getting-started.md > "Building a standalone app", and the
#   comment block in drcell2/requirements.txt).
# * scipy/h5py/PySide6/matplotlib data files are handled by the hook
#   collection that ships with PyInstaller (pyinstaller-hooks-contrib).
hiddenimports = [
    "drcell2",
    "drcell2.analysis",
    "drcell2.analysis.bursts",
    "drcell2.analysis.drcell1_io",
    "drcell2.analysis.filtering",
    "drcell2.analysis.spikecontrast",
    "drcell2.analysis.spikedetection",
    "drcell2.analysis.synchrony",
    "pyspike.cython.cython_add",
    "pyspike.cython.cython_directionality",
    "pyspike.cython.cython_distances",
    "pyspike.cython.cython_get_tau",
    "pyspike.cython.cython_profiles",
    "pyspike.cython.cython_simulated_annealing",
]

a = Analysis(
    ["run.py"],
    pathex=[],
    binaries=[],
    # drcell2 needs no data files of its own: the --demo recording is
    # synthetic (generated in drcell2/gui/views.py) and there is no
    # packaged sample data. matplotlib fonts/styles etc. are collected
    # automatically by its PyInstaller hook.
    datas=[],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter"],
    noarchive=False,
)
pyz = PYZ(a.pure)

if ONEFILE:
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name=NAME,
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=CONSOLE,
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name=NAME,
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=CONSOLE,
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        upx_exclude=[],
        name=NAME,
    )
