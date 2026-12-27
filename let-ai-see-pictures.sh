#!/usr/bin/env bash
# Lets the local model see pictures in the chat. Downloads one small file (122 MB) next to the model. Run it once.
set -e
cd "$(dirname "$0")"
exec .venv/bin/python -m app.tools.get_vision
