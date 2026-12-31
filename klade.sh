#!/usr/bin/env bash
# Starts Klade in its own window. The first start installs what it needs, see app/desktop.py.
set -e
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || python3 -m venv .venv
exec .venv/bin/python -m app.desktop
