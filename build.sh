#!/bin/zsh
set -eu
cd "$(dirname "$0")"
export PYINSTALLER_CONFIG_DIR="$PWD/build/cache"
if [[ ! -x .venv/bin/pyinstaller ]]; then uv sync --locked --python 3.12; fi
.venv/bin/python assets/icon.py
.venv/bin/pyinstaller --noconfirm mediateka.spec
codesign --force --deep --sign - "dist/Медиатека.app"
codesign --verify --deep --strict "dist/Медиатека.app"
