"""Klade with the played model, for tests in a browser:  python tests/stage.py port [mood] [seconds an answer takes]"""
import os
import sys
import tempfile
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
os.environ.setdefault("KLADE_HOME", tempfile.mkdtemp(prefix="klade_stage_"))

os.environ.setdefault("KLADE_RATES", "off")                   # the built-in rates, nothing is asked on the internet

import uvicorn  # noqa: E402
from actor import Actor  # noqa: E402

from app import attach, config, jobs, ocr, server  # noqa: E402
from app.helpers import registers  # noqa: E402
from app.llm import LLMError  # noqa: E402
from app.models import ProviderConfig  # noqa: E402
from app.util import UserError  # noqa: E402


def alone():
    """Nothing on this computer is opened, saved outside of the test folder or fetched, whatever the test clicks."""
    from PIL import Image
    home = Path(os.environ["KLADE_HOME"])
    home.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (640, 400), "#1F5FBF").save(home / "Picked.png")

    def offline(*a, **k):
        raise UserError("The download did not work: no connection")

    def nobody(provider, *a, **k):
        if provider == "custom":                                # an own server on this PC needs no connection
            return ["played-model:Q4_K_M"]
        raise LLMError("No connection.")

    config.OUTPUT = home / "Documents"
    server.show = lambda path, folder: None
    attach.pick = lambda: [home / "Picked.png"]                 # as if it was chosen in the window of the system
    attach.clipboard_paths = lambda: []
    ocr.download = offline
    server.list_models = nobody
    known = {"40003999003": "SIA MORNING", "40003999018": "SIA EVENING"}         # the public registers are played too
    registers.online = lambda: True
    registers.vies = lambda vat: {"valid": True, "name": known.get(vat[2:], ""), "address": "", "why": ""}
    registers.company = lambda code: {"known": code in known, "name": known.get(code, ""), "address": "R\u012bga, Ostas iela 1", "ended": "", "insolvent": "2026-05-04" if code == "40003999018" else "", "stopped": "", "gaps": []}

if __name__ == "__main__":
    port, mood, pause = int(sys.argv[1]), (sys.argv[2:3] or ["good"])[0], float((sys.argv[3:4] or ["0"])[0])
    count = iter(range(10 ** 9))
    alone()
    jobs.build_llm = lambda cfg: Actor(mood, next(count), pause)
    if not os.getenv("STAGE_SETTINGS"):                         # as if a model was chosen
        server._provider = lambda: ProviderConfig(mode="local", model_path="model.gguf")
        server._load = lambda: {"mode": "local", "modelPath": os.getenv("STAGE_MODEL", "C:/models/played-model.gguf")}
    uvicorn.run(server.app, host="127.0.0.1", port=port, log_level="warning")
