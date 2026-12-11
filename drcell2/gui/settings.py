"""Tiny JSON settings store for DrCell2 (theme persistence etc.).

The GUI needs to remember a handful of user choices across sessions
(currently: the selected theme).  A plain JSON file is used instead of
``QSettings`` so that the store is writable in stripped containers
(the round-1 sandbox had an unwritable ``$HOME/.config``), trivially
testable headless, and human-inspectable.

Location, in order:

1. ``$DRCELL2_SETTINGS`` — explicit override (used by the test suite to
   get a hermetic per-test file),
2. ``$XDG_CONFIG_HOME/drcell2/settings.json`` (default
   ``~/.config/drcell2/settings.json``) when the directory is writable,
3. a fallback file under the writable cache directory that
   ``gui/app.py`` also uses for matplotlib/Qt caches.
"""

from __future__ import annotations

import json
import os
import tempfile

_APP = "drcell2"
_NAME = "settings.json"


def settings_path() -> str:
    """Return the path of the settings file (never raises)."""
    override = os.environ.get("DRCELL2_SETTINGS")
    if override:
        return override
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(
        os.path.expanduser("~"), ".config")
    candidate = os.path.join(base, _APP, _NAME)
    try:
        os.makedirs(os.path.dirname(candidate), exist_ok=True)
        if os.access(os.path.dirname(candidate), os.W_OK):
            return candidate
    except OSError:
        pass
    # unwritable home (stripped container): use the temp cache
    fallback = os.path.join(tempfile.gettempdir(), "drcell2-cache", _NAME)
    os.makedirs(os.path.dirname(fallback), exist_ok=True)
    return fallback


def load_settings() -> dict:
    """Return the settings dict (empty when no file exists / unreadable)."""
    try:
        with open(settings_path(), encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_setting(key: str, value) -> None:
    """Persist one key; failures are silently ignored (cosmetic setting)."""
    data = load_settings()
    data[key] = value
    try:
        with open(settings_path(), "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
    except OSError:
        pass
