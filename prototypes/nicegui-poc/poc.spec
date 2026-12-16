# PyInstaller spec for the DrCell2 NiceGUI proof-of-concept (THROWAWAY).
# Modeled on drcell2.spec conventions; built to answer "does a NiceGUI app
# survive PyInstaller on this machine?" — see docs/nicegui-evaluation.md.

import os

HERE = os.path.dirname(os.path.abspath(SPEC))  # prototypes/nicegui-poc
REPO = os.environ.get("DRCELL2_REPO",
                      os.path.dirname(os.path.dirname(HERE)))
ONEFILE = os.environ.get("POC_ONEFILE", "") == "1"

a = Analysis(
    ["app.py"],
    pathex=[REPO],          # let the analyzer see drcell2.analysis at build time
    binaries=[],
    datas=[],
    hiddenimports=[
        # pyspike's compiled backends are imported via try/except with a
        # silent ~100x slower pure-Python fallback (same trap as drcell2.spec)
        "pyspike.cython.cython_add",
        "pyspike.cython.cython_distances",
        "pyspike.cython.cython_profiles",
        "pyspike.cython.cython_get_tau",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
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
        name="DrCell2NiceGUI-PoC",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=True,
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="DrCell2NiceGUI-PoC",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=True,
        icon=None,
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        name="DrCell2NiceGUI-PoC",
    )
