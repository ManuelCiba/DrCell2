"""Allow ``python -m drcell2.gui``."""

from .app import cli_main

if __name__ == "__main__":
    raise SystemExit(cli_main())
