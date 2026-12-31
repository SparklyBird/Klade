"""Loads a .gguf model and makes a small presentation with it, start to finish.

    python -m app.tools.test_model "F:\\models\\model.gguf" [--ctx 8192] [--gpu-layers -1]
"""
import argparse
import json
import logging
import math
import sys
import time
from pathlib import Path

from .. import config
from ..llm import LLMError, LocalLLM, gguf, runtime
from ..llm.local import plan_gpu_layers, resolve_model_path
from ..models import JobOptions
from ..readers.textish import parse_text
from ..render.pptx_builder import build_pptx
from ..summarize.pipeline import summarize
from ..util import UserError

SAMPLE = """# Northwind Logistics annual report 2025

## Results
Revenue grew 12.4% to 48.2 million euros in 2025, compared with 42.9 million euros in 2024.
Operating profit reached 5.1 million euros, which is 10.6% of revenue.
The road freight division contributed 31.7 million euros, and warehousing contributed 16.5 million euros.

## Operations
The company opened two new warehouses, one in Riga in March and one in Tallinn in September.
On-time delivery improved from 91% to 95% after the new route planning system went live in May.
Average fuel use per 100 kilometres fell by 6% because 40 older trucks were replaced.

## People
The number of employees rose from 312 to 347 during the year.
Staff turnover fell to 8%, the lowest level since 2019.

## Risks
Fuel prices remain the largest cost risk, and a 10% rise would reduce operating profit by about 0.7 million euros.
Two customers together account for 34% of revenue, so the loss of either would be significant.

## Outlook
The board expects revenue between 52 and 54 million euros in 2026.
A third warehouse in Vilnius is planned for the second quarter of 2026.
"""


def saved_settings() -> dict:
    try:
        return json.loads((config.HOME / "settings.json").read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def main(argv) -> int:
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    s = saved_settings()
    ap = argparse.ArgumentParser(prog="test_model")
    ap.add_argument("model", nargs="?", default=s.get("modelPath") or "")
    ap.add_argument("--ctx", type=int, default=s.get("nCtx") or 8192)
    ap.add_argument("--gpu-layers", type=int, default=s.get("nGpuLayers", -1))
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[2] / "test-result.pptx"))
    a = ap.parse_args(argv)
    if not a.model.strip():
        print("Drag a .gguf file onto test-model.bat, or save a model path in Settings first.")
        return 2
    try:
        path = resolve_model_path(a.model)
        d, gpu = gguf.describe_model(path), gguf.detect_gpu()
        layers = plan_gpu_layers(d, a.ctx, a.gpu_layers, gpu)
        print(f"Model:   {d['name']} ({d['arch']}), {d['sizeBytes'] / 1e9:.1f} GB, {d['layers']} layers")
        if gpu:
            print(f"GPU:     {gpu['name']}, {gpu['freeMiB'] / 1024:.1f} of {gpu['totalMiB'] / 1024:.1f} GB free")
            if why := gguf.crowded(d, a.ctx, gpu):
                print(f"         {why}")
        print(f"Plan:    context {a.ctx}, layers on the GPU: {'all' if layers < 0 else layers}")
        print("Loading. The first time takes a while ...", flush=True)
        t = time.monotonic()
        llm = LocalLLM(str(path), a.ctx, a.gpu_layers)
        took, after = time.monotonic() - t, gguf.detect_gpu()
        print(f"Loaded in {took:.0f} s. On the GPU: {runtime.offloaded_layers() or 'unknown'} layers.", flush=True)
        if gpu and after:
            print(f"         Graphics memory taken: {max(0, gpu['freeMiB'] - after['freeMiB']) / 1024:.1f} GB", flush=True)

        seen, log = {}, []
        llm.on_reply = lambda request, reply: log.append(f"=== REQUEST ===\n{request}\n\n=== REPLY ===\n{reply}\n")

        def progress(stage, frac, msg):
            if "per second" in msg:
                seen["speed"] = float(msg.rsplit("tokens, ", 1)[1].split()[0])
            print(f"\r{msg:<75}", end="", flush=True)

        t = time.monotonic()
        plan, stats, warnings = summarize(parse_text(SAMPLE, "Northwind Logistics 2025"), llm, JobOptions(slides=5),
                                          progress, lambda: False)
        took = time.monotonic() - t
        llm.on_reply = None
        Path(a.out).with_suffix(".txt").write_text("\n".join(log), "utf-8")
        info = build_pptx(plan, None, Path(a.out))
        print(f"\r{'':<75}\rMade {info.get('slides')} slides in {took:.0f} s. Statements: {stats['statements_kept']} kept, "
              f"{stats['statements_removed']} removed by the fact check. Figures: {stats['figures_kept']}.")
        for sec in plan.sections:
            kinds = [i.kind for i in sec.items]
            extra = [k for k in ("chart", "table") if k in kinds]
            print(f"  - {sec.title} ({', '.join([*extra, str(kinds.count('bullet')) + ' statements'])})")
        for w in warnings:
            print(f"  ! {w}")
        if seen.get("speed"):
            chunk = max(1500, llm.context_tokens - llm.max_output_tokens - 1500)
            mins = math.ceil(50 * 600 / chunk) * 1100 / seen["speed"] / 60 + 1200 / seen["speed"] / 60
            print(f"Speed: {seen['speed']:.1f} tokens per second. A 50-page report: very roughly {max(1, round(mins))} minutes.")
        print(f"Saved: {a.out} and {Path(a.out).with_suffix('.txt').name} (what the model wrote)")
        return 0
    except (LLMError, UserError) as e:
        print(f"\nTest failed. {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
