"""Downloads the small file that lets the local model see pictures, puts it next to the model and tries it out.

    python -m app.tools.get_vision
"""
import hashlib
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import httpx

from .. import config
from ..llm import LLMError, gguf
from ..llm.local import find_projector, resolve_model_path
from ..util import swap

# Made from Google's original model. Versions with other training on top use the same one, their "eyes" are not changed.
KNOWN = {("gemma4", 3840): ("mmproj-gemma-4-12B-it-f16.gguf",
                            "https://huggingface.co/bartowski/gemma-4-12B-it-GGUF/resolve/bb07c3af101dca878f8d1852bd27fb7ef5dcee8d/mmproj-gemma-4-12B-it-f16.gguf",
                            "563192209f002b0a13af16a4992fdb9dd61187a36919eaf65f408bb47af3d272")}


def width(path: Path) -> int:
    meta = gguf.read_gguf_metadata(path)
    return int(meta.get(f"{meta.get('general.architecture')}.embedding_length") or 0)


def try_out() -> int:
    """Shows the model a picture with a word and a number in it."""
    from PIL import Image, ImageDraw, ImageFont

    from ..llm.local import LocalLLM
    s = json.loads((config.HOME / "settings.json").read_text("utf-8"))
    im = Image.new("RGB", (640, 360), "white")
    draw = ImageDraw.Draw(im)
    draw.ellipse((40, 60, 280, 300), fill="#C81E28")
    draw.text((320, 130), "Riga 47", fill="black", font=ImageFont.load_default(72))
    out = io.BytesIO()
    im.save(out, "PNG")
    try:
        reply = LocalLLM(s.get("modelPath", ""), s.get("nCtx") or 8192, s.get("nGpuLayers", -1)).complete_json(
            "You describe pictures. Reply with ONE JSON object only.", 'What is written in the picture, and what shape is next to it? JSON shape: {"text":"...","shape":"..."}', 200,
            {"type": "object", "properties": {"text": {"type": "string"}, "shape": {"type": "string"}}, "required": ["text", "shape"]}, images=[out.getvalue()])
    except LLMError as e:
        print(e)
        return 1
    print(f"The picture shows a red circle and the words \"Riga 47\". The model saw: {reply.get('shape')}, \"{reply.get('text')}\"")
    return 0 if "47" in str(reply.get("text")) else 1


def main() -> int:
    if "--try" in sys.argv:
        code = try_out()
        sys.stdout.flush()
        os._exit(code)                                          # the library complains when Python takes it apart at the end
    try:
        settings = json.loads((config.HOME / "settings.json").read_text("utf-8"))
        model = resolve_model_path(settings.get("modelPath", ""))
        about = gguf.describe_model(model)
    except (OSError, ValueError, LLMError, gguf.GGUFError) as e:
        print(f"Set the path to your model in Klade's settings first. ({e})")
        return 1
    print(f"Model: {model.name}")
    there = find_projector(model)
    if there:
        print(f"The file for pictures is there already: {there.name}")
        return check(there)
    name, url, sha256 = KNOWN.get((about["arch"], width(model)), ("", "", ""))
    if not url:
        print("Klade does not know the right file for this model. Look for a file with \"mmproj\" in its name")
        print(f"where the model came from, and put it into {model.parent}")
        return 1
    target, part = model.parent / name, model.parent / (name + ".part")
    print(f"Downloading {url}\nto {target}")
    try:
        with httpx.stream("GET", url, follow_redirects=True, timeout=60) as r:
            r.raise_for_status()
            seen = hashlib.sha256()
            total, done, shown = int(r.headers.get("content-length") or 0), 0, -1
            with open(part, "wb") as f:
                for piece in r.iter_bytes(1 << 20):
                    f.write(piece)
                    seen.update(piece)
                    done += len(piece)
                    if total and done * 20 // total != shown:
                        shown = done * 20 // total
                        print(f"\r{done / 1e6:.0f} of {total / 1e6:.0f} MB", end="", flush=True)
        if seen.hexdigest() != sha256:
            raise OSError("the file is not complete, or not the one Klade knows")
        swap(part, target)
    except (httpx.HTTPError, OSError) as e:
        part.unlink(missing_ok=True)
        print(f"\nThe download failed: {e}")
        print("You can also open the address in your browser and save the file into the model's folder.")
        return 1
    print()
    return check(target)


def check(file: Path) -> int:
    """In a process of its own: if the file makes the model crash, Klade must never load it."""
    print("Trying it out. Loading the model takes a moment.", flush=True)
    if subprocess.run([sys.executable, "-m", "app.tools.get_vision", "--try"]).returncode == 0:
        print("It works. Restart Klade, then the chat can see pictures.")
        return 0
    off = file.with_name(file.name + ".off")
    file.replace(off)
    print(f"It does not work with this model, so Klade will not use it. The file is called {off.name} now.")
    print("Everything else works as before. Close Klade and other programs that use the graphics card, rename the file back and try again.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
