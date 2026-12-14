#!/usr/bin/env python3
"""DrCell2 launcher — the one command to start the application.

From the repository root::

    python run.py                 # interactive GUI (empty window)
    python run.py --demo          # GUI with a synthetic 60-electrode recording
    python run.py --load <file>   # GUI with a real DrCell file, e.g.
                                  #   --load data/01_pre_spon_RAW.mat --load-start 60 --load-end 90
    python run.py --help          # all options (theme, screenshot, ...)

``run.py`` is a thin, documented alias for ``python -m drcell2.gui``
(the canonical entry point, see ``drcell2/gui/__main__.py`` and
``docs/getting-started.md``).  Unlike ``python -m drcell2.gui`` it also
works when the current directory is not the repository root, and it
prints a helpful message when the dependencies are missing.

Dependencies (see ``drcell2/requirements.txt``)::

    python -m pip install -r drcell2/requirements.txt
"""
from __future__ import annotations

import os
import sys

# Make the drcell2 package importable no matter where run.py is launched
# from ("python -m drcell2.gui" in contrast requires the repository root
# as the current directory).
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    from drcell2.gui.app import cli_main
except ImportError as exc:
    msg = str(exc)
    # The libGL hint is a Linux thing only — on Windows/macOS Qt ships
    # everything it needs inside the wheel.
    if (sys.platform.startswith("linux") and
            ("libGL" in msg or "libEGL" in msg or "libxkbcommon" in msg)):
        # Headless/stripped Linux systems: Qt needs the OpenGL client libs.
        sys.exit(
            f"DrCell2 could not load Qt: {exc}\n"
            "Install the system libraries Qt links against, e.g. on "
            "Debian/Ubuntu:\n"
            "    sudo apt install libgl1 libegl1 libxkbcommon0 "
            "libdbus-1-3\n"
            "(or run on a machine with a desktop environment; see "
            "docs/getting-started.md > Troubleshooting)"
        )
    sys.exit(
        f"DrCell2 could not start: {exc}\n"
        "Install the dependencies first — from the repository root:\n"
        "    python -m pip install -r drcell2/requirements.txt\n"
        "(PySide6-Essentials, numpy, scipy, h5py, pyspike, matplotlib, "
        "Pillow)"
    )

if __name__ == "__main__":
    raise SystemExit(cli_main())
