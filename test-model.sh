#!/usr/bin/env bash
# Usage: ./test-model.sh /path/to/model.gguf   (no argument: the model saved in Settings)
cd "$(dirname "$0")" && exec .venv/bin/python -m app.tools.test_model "$@"
