#!/usr/bin/env bash
# Installs or updates the runtime that opens .gguf models directly. Run it once.
set -e
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/python -m pip install -q -r requirements.txt
exec .venv/bin/python -m app.tools.install_runtime "$@"
