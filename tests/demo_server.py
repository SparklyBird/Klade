"""Klade server with a deterministic fake model, for browser tests and demos without an API key.

    python tests/demo_server.py [port]

The production code has no test hook: this script only swaps build_llm before starting app.server.
"""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("KLADE_HOME", tempfile.mkdtemp(prefix="klade_demo_"))

import app.jobs as jobs  # noqa: E402
from app import config, server  # noqa: E402
from conftest import FakeLLM  # noqa: E402


class SlowFake(FakeLLM):
    def complete_json(self, *a, **k):
        import time
        time.sleep(float(os.getenv("E2E_DELAY", "0.6")))
        return super().complete_json(*a, **k)


jobs.build_llm = lambda cfg: SlowFake()

if __name__ == "__main__":
    config.PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    server.main()
