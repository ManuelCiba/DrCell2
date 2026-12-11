"""DrCell2 GUI package (skeleton).

Run::

    python -m drcell2.gui                # interactive
    python -m drcell2.gui --demo --screenshot shot.png
"""

from .app import cli_main, main

__all__ = ["main", "cli_main"]
