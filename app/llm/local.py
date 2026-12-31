"""Local GGUF models through llama-cpp-python: Llama(model_path=..., n_gpu_layers=..., n_ctx=...),
the same direct load as in the AI-ChatBot project, plus GPU-layer fitting and JSON-constrained output."""
import atexit
import ctypes
import io
import json
import logging
import re
import threading
import time
from pathlib import Path
from typing import Optional

from . import gguf, runtime
from .base import LLM, LLMError

log = logging.getLogger("klade.local")

_CACHE: dict = {}              # (path, n_ctx, requested layers) -> (Llama, layers used)
atexit.register(_CACHE.clear)  # before Python closes its output, or the library complains
_LOAD_LOCK = threading.Lock()
_RUN_LOCK = threading.Lock()   # llama.cpp contexts are not thread-safe
_MIN_OUTPUT = 400


def resolve_model_path(raw: str) -> Path:
    """Accepts a pasted Windows 'Copy as path' value (with quotes) or a folder holding one .gguf."""
    p = Path((raw or "").strip().strip('"').strip("'"))
    try:
        p = p.expanduser()
        there = p.is_dir() or p.is_file()
    except (OSError, RuntimeError, ValueError):                 # far too long, or characters that no path has
        there = False
    if not there:
        raise LLMError(f"Model file not found: {str(p)[:200]}")
    if p.is_dir():
        found = sorted(f for f in p.glob("*.gguf") if not _is_projector(f))
        if len(found) != 1:
            raise LLMError("Model folder must contain exactly one .gguf file." if found
                           else "No .gguf file found in that folder.")
        p = found[0]
    if p.suffix.lower() != ".gguf":
        raise LLMError("Model file must be a .gguf file.")
    if _is_projector(p):
        raise LLMError("This file only lets a model see pictures. Choose the model itself, the bigger file next to it.")
    return p


def circles(tail: bytes, times: int = 5) -> int:
    """How many bytes at the end only repeat what stands before them, or 0. Lines of dots and empty cells are no such thing."""
    for size in range(10, len(tail) // times + 1):
        piece = tail[-size:]
        if tail.endswith(piece * times) and re.search(rb"[A-Za-z\x80-\xff]{2}", piece):
            return size * (times - 1)
    return 0


def _shrink(image: bytes, tokens: float) -> bytes:
    """Gemma sees 48 x 48 pixels per token and looks at a picture as a whole, so all of it must fit into one batch."""
    from PIL import Image
    with Image.open(io.BytesIO(image)) as im:
        scale = (tokens * 48 * 48 / (im.width * im.height)) ** 0.5
        if scale >= 1:
            return image
        small, out = im.convert("RGB").resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))), Image.LANCZOS), io.BytesIO()
    small.save(out, "PNG")
    return out.getvalue()


def _too_old_for_pictures() -> str:
    return f"The installed llama-cpp-python {runtime.info()['version'] or ''} is too old for pictures. {runtime.INSTALL_HINT} to update it."


def _is_projector(p: Path) -> bool:
    return "mmproj" in p.name.lower()


def find_projector(model: Path) -> Optional[Path]:
    """The small file that lets a model see pictures. It lies next to the model and has "mmproj" in its name."""
    def words(p):
        return set(re.findall(r"[a-z]+|\d+[a-z]*", p.stem.lower()))

    def of_another(p):                                          # several models in one folder: the file of Gemma is no use for EuroLLM
        family = {w for w in words(p) if len(w) > 2 and w.isalpha()} - {"mmproj", "model", "proj", "vision", "instruct", "gguf", "fp"}
        return bool(family) and not family & words(model)
    return max((f for f in model.parent.glob("*.gguf") if _is_projector(f) and not of_another(f)), key=lambda f: (len(words(f) & words(model)), f.name), default=None)


def plan_gpu_layers(desc: dict, n_ctx: int, requested: int, gpu: dict = None) -> int:
    """requested -1 = automatic: everything if it fits, otherwise as many layers as VRAM holds."""
    if requested >= 0:
        return requested
    return gguf.suggest_gpu_layers(desc, n_ctx, gpu["freeMiB"] if gpu else None)


def _load(path: Path, n_ctx: int, requested: int):
    llama_cpp = runtime.import_llama()
    try:
        desc = gguf.describe_model(path)
    except (gguf.GGUFError, OSError) as e:
        raise LLMError(f"The model file cannot be read: {e}") from None
    if desc.get("trainCtx"):
        n_ctx = min(n_ctx, desc["trainCtx"])
    gpu = gguf.detect_gpu()
    layers = plan_gpu_layers(desc, n_ctx, requested, gpu)
    total = desc.get("layers") or 0
    slow = gguf.crowded(desc, n_ctx, gpu) if requested < 0 else ""
    while True:
        runtime.clear_log()
        t = time.monotonic()
        try:
            llm = llama_cpp.Llama(model_path=str(path), n_ctx=n_ctx, n_gpu_layers=layers,
                                  flash_attn=True, swa_full=False, verbose=False)
            break
        except Exception as e:  # noqa: BLE001 - llama-cpp-python raises plain ValueError / RuntimeError
            why = runtime.last_errors() or str(e)[:200]
            log.warning("load failed with %s GPU layers: %s", layers, why)
            if "unknown model architecture" in why or runtime.arch_supported(desc["arch"]) is False:
                raise LLMError(f"The installed llama-cpp-python {runtime.info()['version'] or ''} is too old for this "
                               f"model (architecture '{desc['arch']}'). {runtime.INSTALL_HINT} to update it.") from None
            if "corrupted or incomplete" in why:
                raise LLMError("The model file is damaged or its download did not finish. Download it again.") from None
            now = total if layers < 0 else layers
            if requested >= 0 or now <= 0:
                raise LLMError(f"Could not load the model. {why}. If memory ran out, lower the context size "
                               "or the GPU layers in Settings.") from None
            layers = int(now * 0.75)   # automatic mode: retry with fewer layers on the GPU
    log.info("loaded %s in %.1f s, GPU layers %s", path.name, time.monotonic() - t,
             runtime.offloaded_layers() or layers)
    llm._klade_plan = {"desc": desc, "layers": layers, "slow": slow}
    return llm, n_ctx


def _holds(llm, n_ctx: int) -> float:
    """About how many MiB of graphics memory a loaded model takes"""
    plan = getattr(llm, "_klade_plan", None)
    if not plan or not plan["desc"].get("layers"):
        return 0
    d, total = plan["desc"], plan["desc"]["layers"]
    layers = total + 1 if plan["layers"] < 0 else plan["layers"]
    return layers * (d["sizeBytes"] / (total + 1) + gguf.kv_bytes(d, n_ctx) / total) / gguf.MIB


def held_here() -> float:
    """MiB that the models of this program take"""
    return sum(_holds(llm, n) for llm, n in list(_CACHE.values()))


def _roomier(llm, n_ctx: int) -> bool:
    """Whether much more of a model would fit now than when it was loaded: a game was closed since then"""
    plan = getattr(llm, "_klade_plan", None)
    if not plan or not plan["slow"]:
        return False
    gpu, total = gguf.detect_gpu(), plan["desc"]["layers"]
    if not gpu:
        return False
    fits = gguf.suggest_gpu_layers(plan["desc"], n_ctx, gpu["freeMiB"] + _holds(llm, n_ctx))
    return (total if fits < 0 else fits) >= plan["layers"] + total // 4


def _close(llm):
    """Gives the graphics memory back at once. Other objects may still hold the model, and two of them do not fit."""
    eyes, llm._klade_eyes = getattr(llm, "_klade_eyes", None), None
    for x in (getattr(eyes, "_exit_stack", None), llm):
        if hasattr(x, "close"):
            x.close()


def _in_memory(path: Path, n_ctx: int, layers: int) -> tuple:
    """(Llama, context). Only one model is there at a time. The caller holds both locks, so nobody writes with the old one."""
    key = (str(path), n_ctx, layers)
    if key not in _CACHE:
        for old, _ in list(_CACHE.values()):
            _close(old)
        _CACHE.clear()
        _CACHE[key] = _load(path, n_ctx, layers)
    return _CACHE[key]


class LocalLLM(LLM):
    name = "local"
    is_local = True

    def __init__(self, model_path: str, n_ctx: int = 8192, n_gpu_layers: int = -1):
        path = resolve_model_path(model_path)
        self._file = (path, n_ctx, n_gpu_layers)
        with _LOAD_LOCK:
            there = _CACHE.get((str(path), n_ctx, n_gpu_layers))
        better = there is not None and _roomier(*there)
        if there is None or better:
            with _RUN_LOCK, _LOAD_LOCK:                         # another job may still be writing with the old one
                if better and _CACHE.get((str(path), n_ctx, n_gpu_layers)) is there:
                    log.info("there is more graphics memory now, the model is loaded again")
                    _close(_CACHE.pop((str(path), n_ctx, n_gpu_layers))[0])
                there = _in_memory(*self._file)
        self._llm, n_ctx = there
        self.slow = (getattr(self._llm, "_klade_plan", None) or {}).get("slow", "")
        self.projector = find_projector(path)
        if self.projector is None:
            self.blind = f"This model cannot see pictures yet. Run let-ai-see-pictures{runtime.END} in the Klade folder once, it adds what is missing (122 MB)."
        self.context_tokens = n_ctx
        self.max_output_tokens = max(512, min(2500, n_ctx // 3))

    def _awake(self):
        """Loads the model again when another one took its place. The caller holds _RUN_LOCK."""
        with _LOAD_LOCK:
            self._llm = _in_memory(*self._file)[0]
        return self._llm

    def _prompt_text(self, text: str, bos: str = "") -> str:
        """For pictures: the runtime adds the first token itself."""
        from llama_cpp.llama_chat_format import Jinja2ChatFormatter
        m = self._llm
        template = (m.metadata or {}).get("tokenizer.chat_template")
        if not template:
            return f"USER: {text}\nASSISTANT:"
        eos = m.detokenize([m.token_eos()], special=True).decode("utf-8", "ignore") if m.token_eos() >= 0 else ""
        return Jinja2ChatFormatter(template, eos_token=eos, bos_token=bos)(messages=[{"role": "user", "content": text}], enable_thinking=False).prompt

    def _look(self, text: str, images) -> int:
        """Puts text and pictures into the model, the way MTMDChatHandler of llama-cpp-python does it. Returns how many
        tokens that took. The pictures are prepared on the CPU, because the graphics memory is full with the model."""
        import llama_cpp
        m = self._llm
        eyes = getattr(m, "_klade_eyes", None)
        try:
            if eyes is None:
                from llama_cpp.llama_chat_format import MTMDChatHandler
                eyes = MTMDChatHandler(clip_model_path=str(self.projector), verbose=False, use_gpu=False)
                eyes._init_mtmd_context(m)
                m._klade_eyes = eyes
            from llama_cpp import mtmd_cpp as mt
        except (ImportError, AttributeError):
            raise LLMError(_too_old_for_pictures()) from None
        except Exception as e:  # noqa: BLE001 - the library raises plain ValueError
            raise LLMError(f"The file {self.projector.name} does not fit this model, so it cannot see pictures. {runtime.last_errors() or str(e)[:160]}") from None
        marker = mt.mtmd_default_marker().decode("utf-8")
        whole = self._prompt_text((marker + "\n") * len(images) + text.replace(marker, "")).encode("utf-8")
        bitmaps, chunks = [], None
        most = min(m.n_batch, getattr(getattr(m, "context_params", None), "n_ubatch", None) or m.n_batch)
        try:
            for image in images:
                bitmaps.append(eyes._create_bitmap_from_bytes(_shrink(image, 0.9 * most)))
            given = mt.mtmd_input_text()
            given.text = whole
            if hasattr(given, "text_len"):
                given.text_len = len(whole)
            given.add_special, given.parse_special = True, True
            chunks = mt.mtmd_input_chunks_init()
            if mt.mtmd_tokenize(eyes.mtmd_ctx, chunks, ctypes.byref(given), (mt.mtmd_bitmap_p_ctypes * len(bitmaps))(*bitmaps), len(bitmaps)) != 0:
                raise LLMError("The model could not read the picture.")
            parts = [mt.mtmd_input_chunks_get(chunks, i) for i in range(mt.mtmd_input_chunks_size(chunks))]
            size = sum(mt.mtmd_input_chunk_get_n_tokens(p) for p in parts)
            if any(mt.mtmd_input_chunk_get_type(p) != mt.MTMD_INPUT_CHUNK_TYPE_TEXT and mt.mtmd_input_chunk_get_n_tokens(p) > most for p in parts):
                raise LLMError("The picture is too large for this model.")       # llama.cpp would stop the whole program
            if size + _MIN_OUTPUT > self.context_tokens:
                raise LLMError("The pictures do not fit the model's context. Attach fewer, or raise the context size in Settings.")
            m.reset()
            m._ctx.kv_cache_clear()
            for part in parts:
                if mt.mtmd_input_chunk_get_type(part) == mt.MTMD_INPUT_CHUNK_TYPE_TEXT:
                    n = ctypes.c_size_t()
                    tokens = mt.mtmd_input_chunk_get_tokens_text(part, ctypes.byref(n))
                    if tokens and n.value:
                        m.eval([tokens[j] for j in range(n.value)])
                else:
                    past = llama_cpp.llama_pos(0)
                    if mt.mtmd_helper_eval_chunk_single(eyes.mtmd_ctx, m._ctx.ctx, part, llama_cpp.llama_pos(m.n_tokens), llama_cpp.llama_seq_id(0),
                                                        m.n_batch, False, ctypes.byref(past)) != 0:
                        raise LLMError("The model could not read the picture.")
                    m.n_tokens = past.value
            return size
        except (ValueError, RuntimeError) as e:
            raise LLMError(f"The model could not read the picture. {str(e)[:160]}") from None
        finally:
            if chunks is not None:
                mt.mtmd_input_chunks_free(chunks)
            for b in bitmaps:
                mt.mtmd_bitmap_free(b)

    def _prompt_tokens(self, text: str) -> list:
        """The model's own chat template with thinking switched off. Reasoning would cost thousands of slow
        tokens per step, and every statement is checked against the report afterwards anyway."""
        from llama_cpp.llama_chat_format import Jinja2ChatFormatter
        m = self._llm
        template = (m.metadata or {}).get("tokenizer.chat_template")
        if not template:   # old models without a template
            return m.tokenize(f"USER: {text}\nASSISTANT:".encode("utf-8"), add_bos=True, special=True)
        bos, eos = (m.detokenize([t], special=True).decode("utf-8", "ignore") if t >= 0 else ""
                    for t in (m.token_bos(), m.token_eos()))
        prompt = Jinja2ChatFormatter(template, eos_token=eos, bos_token=bos)(
            # Some templates (Gemma, ...) reject the system role, so everything goes into the user turn.
            messages=[{"role": "user", "content": text}], enable_thinking=False).prompt
        return m.tokenize(prompt.encode("utf-8"), add_bos=False, special=True)

    def count_tokens(self, text: str) -> int:
        with _RUN_LOCK:
            return len(self._awake().tokenize(text.encode("utf-8"), add_bos=False, special=False))

    def complete(self, system, user, max_tokens, schema=None, images=()):
        """Drives the token loop directly. create_chat_completion(stream=True) re-decodes its backlog after
        every token and stalls when a model emits a broken character; this also makes Cancel immediate."""
        import llama_cpp
        # A grammar built from the schema: the model can only write JSON of the right shape.
        grammar = llama_cpp.LlamaGrammar.from_json_schema(json.dumps(schema or {"type": "object"}), verbose=False)
        # Its strings may contain line breaks, and small models then wander off instead of closing the string.
        grammar._grammar = grammar._grammar.replace(r'char ::= [^"\\] |', r'char ::= [^"\\\x7F\x00-\x1F] |')
        out, n, start = bytearray(), 0, None
        with _RUN_LOCK:
            m = self._awake()
            if images:
                if self.blind:
                    raise LLMError(self.blind)
                prompt, used = None, self._look(system + "\n\n" + user, images)
            else:
                prompt = self._prompt_tokens(system + "\n\n" + user)
                used = len(prompt)
            room = self.context_tokens - used - 8
            if room < _MIN_OUTPUT:
                raise LLMError("This part of the report does not fit the model's context. "
                               "Raise the context size in Settings.")
            limit = min(max_tokens, self.max_output_tokens, room)
            stream = self._stream(prompt, grammar)
            try:
                for token in stream:
                    if self.should_stop and self.should_stop():
                        raise LLMError("Cancelled")
                    if llama_cpp.llama_vocab_is_eog(m._model.vocab, token):
                        break
                    out += m.detokenize([token])
                    n += 1
                    start = start or time.monotonic()
                    if self.on_tokens and n % 10 == 0:
                        self.on_tokens(n, (n - 1) / max(time.monotonic() - start, 1e-6))
                    if n >= limit:
                        break
                    if n % 16 == 0 and (again := circles(bytes(out[-1500:]))):
                        self.circled = True                     # nothing new will come, and the limit is minutes away
                        del out[-again:]
                        break
            finally:
                stream.close()
        return out.decode("utf-8", "replace")

    def _stream(self, prompt, grammar):
        started = False
        try:
            for token in self._tokens(prompt, grammar):
                started = True
                yield token
            return
        except (AttributeError, TypeError, ctypes.ArgumentError) as e:   # low-level functions change between versions
            if started:
                raise
            if prompt is None:
                raise LLMError(_too_old_for_pictures()) from None
            log.warning("fast token loop not available, using the slow one: %r", e)
        self._llm.reset()
        yield from self._llm.generate(prompt, temp=0.1, top_k=40, top_p=0.95, min_p=0.05, repeat_penalty=1.0, grammar=grammar)

    def _tokens(self, prompt, grammar):
        """Writes token by token. Llama.generate checks the whole vocabulary against the grammar before every
        token, 262,000 entries for Gemma, and that takes longer than the model itself. Only the most likely
        tokens matter, so only those are checked, and the rest just when none of them is allowed."""
        import llama_cpp
        import numpy as np
        m, rng = self._llm, np.random.default_rng(7)
        vocab, size = m._model.vocab, m.n_vocab()
        entry = np.dtype([("id", np.intc), ("logit", np.single), ("p", np.single)], align=True)
        checker = llama_cpp.llama_sampler_init_grammar(vocab, grammar._grammar.encode("utf-8"), b"root")
        if not checker:
            raise LLMError("The model runtime rejected the JSON grammar.")

        def pick(logits):
            for top in (48, 2048, size):
                ids = np.argpartition(logits, -top)[-top:] if top < size else np.arange(size)
                found = np.zeros(len(ids), dtype=entry)
                found["id"], found["logit"] = ids, logits[ids]
                table = llama_cpp.llama_token_data_array(
                    data=ctypes.cast(found.ctypes.data, llama_cpp.llama_token_data_p), size=len(ids), selected=-1, sorted=False)
                llama_cpp.llama_sampler_apply(checker, ctypes.byref(table))
                found = found[np.isfinite(found["logit"])]
                if len(found):
                    # Nearly always the most likely token. No penalty for repeating: quotes must be copied word for word.
                    p = np.exp((found["logit"].astype(np.float64) - found["logit"].max()) / self.heat)
                    p[p < 0.05] = 0
                    return int(rng.choice(found["id"], p=p / p.sum()))
            return None

        try:
            if prompt is not None:
                m.reset()   # no prefix reuse: hybrid and sliding-window caches cannot be rewound safely
                m.eval(prompt)
            while True:
                pointer = llama_cpp.llama_get_logits_ith(m._ctx.ctx, -1)
                token = pick(np.ctypeslib.as_array(pointer, shape=(size,)))
                if token is None:
                    return
                llama_cpp.llama_sampler_accept(checker, token)
                yield token
                m.eval([token])
        finally:
            llama_cpp.llama_sampler_free(checker)
