"""Local preferences and backwards-compatible credential discovery."""

import json
import os
import re
import shlex
import sys
import tempfile
from pathlib import Path

from . import downloader as dl
from . import releases as nr

HOME = Path.home()
DATA = HOME / "Library/Application Support/Медиатека"
PREFS = DATA / "settings.json"
EXCLUDE = DATA / "exclude.txt"
TOKEN = DATA / "token"
DEFAULTS = dict(
    library=nr.LIBRARY_DIR,
    dump=dl.DUMP_DIR,
    to_music=False,
    no_remixes=True,
    no_singles=False,
    since="",
    selected=[],
)


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf8", dir=path.parent, delete=False
    ) as f:
        f.write(text)
    os.replace(f.name, path)


def load():
    if not EXCLUDE.exists():
        original = Path(__file__).resolve().parents[2] / "new_releases_exclude.txt"
        if getattr(sys, "frozen", False):
            original = HOME / "scripts/new_releases_exclude.txt"
        write(EXCLUDE, original.read_text() if original.is_file() else "")
    try:
        prefs = json.loads(PREFS.read_text())
        if isinstance(prefs, dict):
            return {**DEFAULTS, **prefs}
    except (OSError, ValueError):
        pass
    return DEFAULTS.copy()


def credential():
    if TOKEN.is_file():
        return TOKEN.read_text().strip() or None
    token = dl.load_token()
    if token:
        return token
    # Finder launches do not inherit the interactive shell environment.
    try:
        lines = (HOME / ".zshrc").read_text().splitlines()
        for line in reversed(lines):
            match = re.fullmatch(r"\s*(?:export\s+)?YANDEX_MUSIC_TOKEN=(.+)", line)
            if match:
                parts = shlex.split(match[1], comments=True)
                if len(parts) == 1 and re.fullmatch(r"[A-Za-z0-9_.~+/=-]+", parts[0]):
                    return parts[0]
    except (OSError, ValueError):
        pass
    return None
