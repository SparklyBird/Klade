#!/usr/bin/env bash
# Starts Klade in its own window. The first start installs what it needs.
set -e
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || python3 -m venv .venv
if ! cmp -s requirements.txt .venv/installed.txt; then
  echo "Installing packages ..."
  .venv/bin/python -m pip install -q --disable-pip-version-check -r requirements.txt
  [ "$(uname)" != Darwin ] || .venv/bin/python -m pip install -q --disable-pip-version-check --only-binary=:all: tesserocr || echo "Scans cannot be read on this macOS, everything else works."
  cp requirements.txt .venv/installed.txt
fi
exec .venv/bin/python -m app.desktop
