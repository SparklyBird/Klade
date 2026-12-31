"""Local .gguf support: header reader, GPU-layer estimate, loader behaviour, reply repair. No runtime needed."""
import ctypes
import io
import json
import os
import struct
import sys
import types
import warnings

import numpy as np
import pytest
from PIL import Image

from app.content import Block, Document
from app.llm import LLMError, gguf, local, runtime
from app.llm.base import LLM, parse_json
from app.server import check_model
from app.summarize.pipeline import _chars_per_token


def _s(x):
    b = x.encode()
    return struct.pack("<Q", len(b)) + b


def write_gguf(path, arch="qwen35", layers=65, template="{% if enable_thinking %}<think>{% endif %}", pad=0):
    u32 = lambda k, v: _s(k) + struct.pack("<II", 4, v)                       # noqa: E731
    text = lambda k, v: _s(k) + struct.pack("<I", 8) + _s(v)                  # noqa: E731
    vocab = _s("tokenizer.ggml.tokens") + struct.pack("<IIQ", 9, 8, 3) + _s("a") + _s("bb") + _s("ccc")
    kv = [text("general.architecture", arch), text("general.name", "Test 27B"),
          u32(f"{arch}.block_count", layers), u32(f"{arch}.context_length", 262144),
          u32(f"{arch}.embedding_length", 5120), u32(f"{arch}.attention.head_count", 24),
          u32(f"{arch}.attention.head_count_kv", 4), u32(f"{arch}.attention.key_length", 256),
          u32(f"{arch}.full_attention_interval", 4), vocab, text("tokenizer.chat_template", template)]
    path.write_bytes(b"GGUF" + struct.pack("<IQQ", 3, 0, len(kv)) + b"".join(kv) + b"\0" * pad)
    return path


def test_reads_header(tmp_path):
    d = gguf.describe_model(write_gguf(tmp_path / "m.gguf"))
    assert (d["arch"], d["layers"]) == ("qwen35", 65)
    assert [i for i, (b, _) in enumerate(d["kv"], 1) if b] == list(range(4, 65, 4))         # hybrid: every 4th layer
    assert gguf.kv_bytes(d, 8192) == 16 * 2 * 4 * 256 * 2 * 8192
    assert d["name"] == "Test 27B" and d["thinkingTemplate"]


@pytest.mark.parametrize("data", [b"", b"PK\x03\x04", b"GGUF", b"GGUF" + b"\xff" * 40])
def test_bad_header_is_a_clear_error(tmp_path, data):
    f = tmp_path / "x.gguf"; f.write_bytes(data)
    with pytest.raises(gguf.GGUFError):
        gguf.describe_model(f)


def test_gpu_layers_for_27b_on_10gb():
    d = {"layers": 65, "sizeBytes": 13_326_125_984, "kv": [(4096 if i % 4 == 3 else 0, None) for i in range(65)]}
    n = gguf.suggest_gpu_layers(d, 8192, 9000)
    assert 25 <= n <= 42
    used = n * d["sizeBytes"] / 66
    assert used < 8000 * 1024 ** 2                                   # room left for buffers
    assert gguf.suggest_gpu_layers(d, 32768, 9000) < n               # more context, fewer layers
    assert gguf.suggest_gpu_layers(d, 8192, 24000) == -1             # fits completely
    assert gguf.suggest_gpu_layers(d, 8192, 500) == 0
    assert gguf.suggest_gpu_layers(d, 8192, None) == -1


def test_12b_that_fits_goes_fully_on_the_gpu():
    """Gemma style: most layers keep a short window. Counting full caches would push layers to the CPU for nothing."""
    m = {"g.block_count": 48, "g.attention.head_count": 16, "g.attention.head_count_kv": 8, "g.attention.key_length": 256,
         "g.attention.sliding_window": 1024, "g.attention.sliding_window_pattern": [i % 6 != 5 for i in range(48)]}
    d = {"layers": 48, "sizeBytes": 7_380_000_000, "kv": gguf._kv_shape(m, "g")}
    assert [cap for _, cap in d["kv"][:6]] == [1536] * 5 + [None]
    assert gguf.suggest_gpu_layers(d, 8192, 9300) == -1
    assert gguf._kv_shape({"g.block_count": 4}, "g") is None


def test_parse_json_thinking_and_cut_replies():
    assert parse_json('<think>{"a": 0} hm</think>\n{"a": 1}') == {"a": 1}
    assert parse_json('<think>\n{"a": 1}') == {"a": 1}               # template opened the block, model never closed it
    cut = '{"points": [{"text": "x", "quote": "y]}"}, {"text": "half'
    with pytest.raises(ValueError):
        parse_json(cut)
    assert parse_json(cut, allow_cut=True) == {"points": [{"text": "x", "quote": "y]}"}]}


class CutLLM(LLM):
    def __init__(self, is_local):
        self.is_local, self.n = is_local, 0

    def complete(self, *a):
        self.n += 1
        return '{"points": [{"text": "x"}, {"te' if self.n == 1 else '{"points": []}'


def test_cut_reply_is_kept_locally_and_retried_remotely():
    a, b = CutLLM(True), CutLLM(False)
    assert a.complete_json("s", "u")["points"] == [{"text": "x"}] and (a.n, a.cut_replies) == (1, 1)
    assert b.complete_json("s", "u")["points"] == [] and (b.n, b.cut_replies) == (2, 0)


@pytest.fixture
def fake_llama(monkeypatch):
    """llama_cpp stand-in. fail_above = most GPU layers that still 'fit'."""
    state = types.SimpleNamespace(fail_above=10 ** 6, loads=[], calls=[], log="", checked=[], likes=5, freed=0,
                                  reply='{"points": ["peļņa\n"]}'.encode())

    class Llama:
        def __init__(self, model_path, n_ctx, n_gpu_layers, **kw):
            state.loads.append(n_gpu_layers)
            if n_gpu_layers < 0 or n_gpu_layers > state.fail_above:
                if state.log:
                    runtime._LOG.append(state.log)
                raise ValueError("Failed to load model from file")
            self.metadata = {"tokenizer.chat_template": "T"}
            self._model, self._ctx = types.SimpleNamespace(vocab=None), types.SimpleNamespace(ctx=None)

        def close(self): state.closed = getattr(state, "closed", 0) + 1
        def reset(self): state.written = -1
        def n_vocab(self): return 5000
        def eval(self, tokens): state.written += 1
        def token_bos(self): return -1
        def token_eos(self): return 0
        def detokenize(self, toks, **kw): return bytes(toks)
        def tokenize(self, b, **kw): return list(b)

    class Formatter:
        def __init__(self, template, eos_token, bos_token): pass

        def __call__(self, messages, **kw):
            state.template_args = kw
            return types.SimpleNamespace(prompt=messages[0]["content"])

    class Data(ctypes.Structure):
        _fields_ = [("id", ctypes.c_int32), ("logit", ctypes.c_float), ("p", ctypes.c_float)]

    class Table(ctypes.Structure):
        _fields_ = [("data", ctypes.POINTER(Data)), ("size", ctypes.c_size_t), ("selected", ctypes.c_int64), ("sorted", ctypes.c_bool)]

    def logits(ctx, i):
        """The model wants token 7 most of all, which the grammar never allows, then the next byte of the reply."""
        values = np.full(5000, -50, np.float32)
        values[7], values[(state.reply + b"\0")[state.written]] = 9, state.likes
        state.keep = values
        return values.ctypes.data_as(ctypes.POINTER(ctypes.c_float))

    def apply(checker, table):
        table = table._obj
        state.checked.append(table.size)
        for k in range(table.size):
            if table.data[k].id != (state.reply + b"\0")[state.written]:
                table.data[k].logit = float("-inf")

    mod = types.ModuleType("llama_cpp"); mod.Llama = Llama
    mod.LlamaGrammar = types.SimpleNamespace(from_json_schema=lambda j, verbose: types.SimpleNamespace(_grammar=j))
    mod.llama_sampler_init_grammar = lambda vocab, text, root: state.calls.append(json.loads(text)) or 1
    mod.llama_sampler_apply, mod.llama_get_logits_ith = apply, logits
    mod.llama_sampler_accept = lambda checker, token: None
    mod.llama_sampler_free = lambda checker: setattr(state, "freed", state.freed + 1)
    mod.llama_token_data_p, mod.llama_token_data_array = ctypes.POINTER(Data), Table
    mod.llama_vocab_is_eog = lambda vocab, t: t == 0
    mod.llama_chat_format = types.ModuleType("llama_cpp.llama_chat_format")
    mod.llama_chat_format.Jinja2ChatFormatter = Formatter
    monkeypatch.setitem(sys.modules, "llama_cpp", mod)
    monkeypatch.setitem(sys.modules, "llama_cpp.llama_chat_format", mod.llama_chat_format)
    monkeypatch.setattr(runtime, "import_llama", lambda: mod)
    monkeypatch.setattr(runtime, "arch_supported", lambda a: None)
    monkeypatch.setattr(gguf, "detect_gpu", lambda: {"name": "GPU", "totalMiB": 10240, "freeMiB": 9000})
    monkeypatch.setattr(local, "_CACHE", {})
    monkeypatch.setattr(gguf, "suggest_gpu_layers", lambda *a: 40)
    return state


def test_automatic_layers_back_off_until_it_loads(fake_llama, tmp_path):
    fake_llama.fail_above = 25
    local.LocalLLM(str(write_gguf(tmp_path / "m.gguf")))
    assert fake_llama.loads == [40, 30, 22]


def test_fixed_layers_are_respected(fake_llama, tmp_path):
    fake_llama.fail_above, fake_llama.log = 25, "ggml: failed to allocate CUDA0 buffer"
    with pytest.raises(LLMError, match="CUDA0.*lower the context size"):
        local.LocalLLM(str(write_gguf(tmp_path / "m.gguf")), 8192, 60)
    assert fake_llama.loads == [60]


def test_old_runtime_gets_a_clear_message(fake_llama, tmp_path):
    fake_llama.fail_above, fake_llama.log = -1, "error loading model: unknown model architecture: 'qwen35'"
    with pytest.raises(LLMError, match="too old.*qwen35.*install-local-model"):
        local.LocalLLM(str(write_gguf(tmp_path / "m.gguf")))
    assert len(fake_llama.loads) == 1


def test_generation_options(fake_llama, tmp_path):
    llm = local.LocalLLM(str(write_gguf(tmp_path / "m.gguf")))
    seen = []
    llm.on_tokens = lambda n, rate: seen.append(n)
    assert llm.complete_json("sys", "user", schema={"type": "object"}) == {"points": ["peļņa\n"]}
    assert fake_llama.template_args == {"enable_thinking": False}
    assert fake_llama.calls == [{"type": "object"}] and fake_llama.freed == 1
    assert set(fake_llama.checked) == {48}                           # not the whole vocabulary for every token
    assert seen == [10, 20]
    assert len(llm.complete("sys", "x" * (8192 - 5 - 8 - 500), 1000)) <= 500   # output shrinks to what is left
    with pytest.raises(LLMError, match="context"):
        llm.complete("sys", "x" * 9000, 1000)
    llm.should_stop = lambda: True
    with pytest.raises(LLMError, match="Cancelled"):
        llm.complete("sys", "user", 1000)


def test_unlikely_token_is_found_when_the_grammar_wants_it(fake_llama, tmp_path):
    fake_llama.likes = -60                                           # below everything else
    llm = local.LocalLLM(str(write_gguf(tmp_path / "m.gguf")))
    assert llm.complete_json("sys", "user", schema={"type": "object"}) == {"points": ["peļņa\n"]}
    assert set(fake_llama.checked) == {48, 2048, 5000}


def test_strings_cannot_hold_line_breaks(fake_llama, tmp_path, monkeypatch):
    seen, mod = [], sys.modules["llama_cpp"]
    monkeypatch.setattr(mod.LlamaGrammar, "from_json_schema", lambda j, verbose: types.SimpleNamespace(_grammar='char ::= [^"\\\\] | "x"\n'))
    monkeypatch.setattr(mod, "llama_sampler_init_grammar", lambda vocab, text, root: seen.append(text.decode()) or 1)
    local.LocalLLM(str(write_gguf(tmp_path / "m.gguf"))).complete("s", "u", 50)
    assert seen == ['char ::= [^"\\\\\\x7F\\x00-\\x1F] | "x"\n']


def test_other_runtime_versions_use_the_slow_loop(fake_llama, tmp_path, monkeypatch):
    llm = local.LocalLLM(str(write_gguf(tmp_path / "m.gguf")))
    monkeypatch.delattr(sys.modules["llama_cpp"], "llama_sampler_apply")
    monkeypatch.setattr(type(llm._llm), "generate", lambda self, prompt, **kw: iter(b'{"points": []}\0'), raising=False)
    assert llm.complete_json("sys", "user") == {"points": []}


def test_token_density_is_measured():
    doc = Document(title="t", blocks=[Block("paragraph", text="ā" * 400)])
    m = LLM(); assert _chars_per_token(doc, m) == 3.2
    m.count_tokens = lambda t: len(t) // 2
    assert _chars_per_token(doc, m) == pytest.approx(1.9)


def test_check_model_messages(monkeypatch, tmp_path):
    f = write_gguf(tmp_path / "m.gguf", pad=1000)
    monkeypatch.setattr(gguf, "detect_gpu", lambda: {"name": "GPU", "totalMiB": 10240, "freeMiB": 9000})
    monkeypatch.setattr(runtime, "info", lambda: {"installed": False, "version": None})
    r = check_model(str(f))
    assert r["exists"] and r["gguf"] and not r["ready"] and "install-local-model" in r["message"]
    monkeypatch.setattr(runtime, "info", lambda: {"installed": True, "version": "0.3.1"})
    monkeypatch.setattr(runtime, "arch_supported", lambda a: False)
    assert "too old" in check_model(str(f))["message"]
    monkeypatch.setattr(runtime, "arch_supported", lambda a: True)
    monkeypatch.setattr(runtime, "gpu_build", lambda: False)
    r = check_model(str(f))
    assert not r["ready"] and "only on the CPU" in r["message"]
    monkeypatch.setattr(runtime, "gpu_build", lambda: True)
    r = check_model(str(f))
    assert r["ready"] and "fits on the GPU" in r["message"] and r["layers"] == 65
    monkeypatch.setattr(gguf, "suggest_gpu_layers", lambda *a: 33)
    assert "33 of 65 layers" in check_model(str(f))["message"]
    bad = tmp_path / "bad.gguf"; bad.write_bytes(b"GGUF")
    r = check_model(str(bad))
    assert r["exists"] and not r["gguf"] and not r["ready"]


# ── somebody else holds the graphics memory ──────────────────────────────────────────────────────
GEMMA = {"layers": 48, "sizeBytes": 7_380_000_000, "kv": [(8192, None if i % 6 == 5 else 1536) for i in range(48)]}


SUGGEST = gguf.suggest_gpu_layers


def card(monkeypatch, free, users=()):
    monkeypatch.setattr(gguf, "detect_gpu", lambda: {"name": "GPU", "totalMiB": 10240, "freeMiB": free})
    monkeypatch.setattr(gguf, "gpu_users", lambda most=3: list(users)[:most])


def test_who_takes_the_graphics_memory(monkeypatch):
    card(monkeypatch, 2700, [("Some Game", 5222), ("Browser", 700)])
    says = gguf.crowded(GEMMA, 8192, gguf.detect_gpu())
    assert says == "Other programs hold 7.4 of 10 GB of graphics memory, so the AI is slow. Most of it: Some Game (5.1 GB), Browser (0.7 GB). Close what you do not need."
    card(monkeypatch, 2700)
    assert "Most of it" not in gguf.crowded(GEMMA, 8192, gguf.detect_gpu())
    for free, own in ((8900, 0), (8000, 0), (1500, 7400)):       # enough, nearly enough, or it is Klade itself
        card(monkeypatch, free)
        assert gguf.crowded(GEMMA, 8192, gguf.detect_gpu(), own) == "", (free, own)
    card(monkeypatch, 2700)
    assert gguf.crowded({**GEMMA, "sizeBytes": 40_000_000_000}, 8192, gguf.detect_gpu()) == ""         # it would never fit, so nobody is to blame
    assert gguf.crowded(GEMMA, 8192, None) == "" and gguf.crowded({**GEMMA, "layers": None}, 8192, gguf.detect_gpu()) == ""


def test_the_programs_are_read_from_what_windows_says(monkeypatch):
    real = gguf.gpu_users
    for system, told, wanted in (("win32", f"11|5476083302|game|Some Game\r\n12|300000000,5|chrome|\r\n12b|299999999|chrome|\r\n{os.getpid()}|7000000000|python|Python\r\n13|1000|x|y\r\nnonsense", [("Some Game", 5222), ("chrome", 572)]),
                                 ("linux", f"11, 5222, /usr/bin/game\n{os.getpid()}, 7000, python\n", [("game", 5222)]), ("win32", "a|b|c|d", []), ("win32", "", [])):
        gguf._users_seen[:] = 0.0, []
        monkeypatch.setattr(gguf.sys, "platform", system)
        monkeypatch.setattr(gguf, "_run", lambda cmd, timeout=3, told=told: types.SimpleNamespace(stdout=told, returncode=0))
        assert [(n, round(v)) for n, v in real()] == wanted
    gguf._users_seen[:] = 0.0, []


def test_the_real_question_never_fails():
    gguf._users_seen[:] = 0.0, []
    assert all(isinstance(n, str) and v >= 200 for n, v in gguf.gpu_users())
    if sys.platform == "win32":                                 # the words of the question are right: no error comes back
        r = gguf._run(["powershell", "-NoProfile", "-NonInteractive", "-Command", gguf._USERS], timeout=60)
        if r.stderr.strip():
            warnings.warn(f"PowerShell says: {r.stderr[:300]}", stacklevel=1)
        assert all(x.count("|") >= 3 for x in r.stdout.splitlines() if x.strip()), r.stdout


def test_a_slow_model_is_loaded_again_when_there_is_room(fake_llama, monkeypatch, tmp_path):
    path = str(write_gguf(tmp_path / "m.gguf"))
    monkeypatch.setattr(gguf, "describe_model", lambda p: {**GEMMA, "arch": "gemma", "name": "G", "trainCtx": None})
    monkeypatch.setattr(gguf, "suggest_gpu_layers", lambda *a: 47 if SUGGEST(*a) < 0 else SUGGEST(*a))       # the stand-in knows no "all"
    card(monkeypatch, 2700, [("Some Game", 5222)])
    slow = local.LocalLLM(path)
    assert "Some Game (5.1 GB)" in slow.slow and 0 < fake_llama.loads[-1] < 20 and 1000 < local.held_here() < 2700
    assert local.LocalLLM(path)._llm is slow._llm and len(fake_llama.loads) == 1                # nothing has changed
    monkeypatch.setattr(gguf, "detect_gpu", lambda: {"name": "GPU", "totalMiB": 10240, "freeMiB": 9000 - local.held_here()})        # the game is closed, Klade itself still holds its part
    quick = local.LocalLLM(path)
    assert quick.slow == "" and fake_llama.loads[-1] == 47 and fake_llama.closed == 1 and len(local._CACHE) == 1
    assert slow._awake() is quick._llm                          # a job that has the old one goes on with the new one
    assert local.LocalLLM(path)._llm is quick._llm and len(fake_llama.loads) == 2


@pytest.fixture
def fake_eyes(fake_llama, monkeypatch, tmp_path):
    """The parts of llama-cpp-python that take pictures, with the same names as in version 0.3.37."""
    state, mod = fake_llama, sys.modules["llama_cpp"]
    state.seen, state.freed_pictures, state.fits = [], 0, True

    class Handler:
        def __init__(self, clip_model_path, verbose, use_gpu):
            state.projector, state.on_gpu, self.mtmd_ctx = clip_model_path, use_gpu, "eyes"

        def _init_mtmd_context(self, model):
            if not state.fits:
                raise ValueError("Failed to load mtmd context")

        def _create_bitmap_from_bytes(self, data):
            return len(data)

    class Given(ctypes.Structure):
        _fields_ = [("text", ctypes.c_char_p), ("text_len", ctypes.c_size_t), ("add_special", ctypes.c_bool), ("parse_special", ctypes.c_bool)]

    def tokenize(eyes, chunks, given, bitmaps, n):
        given = given._obj
        assert given.text_len == len(given.text) and given.add_special
        parts = given.text.split(b"<__media__>")
        assert len(parts) == n + 1
        for i, t in enumerate(parts):
            chunks += [("text", list(t))] if t else []
            chunks += [("image", bitmaps[i])] if i < n else []
        return 0

    def text_of(part, n):
        n._obj.value = len(part[1])
        return part[1]

    def look(eyes, ctx, part, past, seq, batch, logits, new):
        state.seen.append(part[1])
        new._obj.value = past.value + 256
        return 0
    mt = types.ModuleType("llama_cpp.mtmd_cpp")
    mt.mtmd_default_marker, mt.mtmd_input_text, mt.mtmd_input_chunks_init, mt.mtmd_tokenize = lambda: b"<__media__>", Given, list, tokenize
    mt.mtmd_bitmap_p_ctypes, mt.MTMD_INPUT_CHUNK_TYPE_TEXT = ctypes.c_int, 0
    mt.mtmd_input_chunks_size, mt.mtmd_input_chunks_get = len, lambda chunks, i: chunks[i]
    mt.mtmd_input_chunk_get_type = lambda part: 0 if part[0] == "text" else 1
    mt.mtmd_input_chunk_get_n_tokens = lambda part: len(part[1]) if part[0] == "text" else 256
    mt.mtmd_input_chunk_get_tokens_text, mt.mtmd_helper_eval_chunk_single = text_of, look
    mt.mtmd_input_chunks_free, mt.mtmd_bitmap_free = lambda chunks: None, lambda b: setattr(state, "freed_pictures", state.freed_pictures + 1)
    mod.mtmd_cpp, mod.llama_chat_format.MTMDChatHandler = mt, Handler
    mod.llama_pos, mod.llama_seq_id = ctypes.c_int32, ctypes.c_int32
    monkeypatch.setitem(sys.modules, "llama_cpp.mtmd_cpp", mt)
    (tmp_path / "mmproj-m.gguf").write_bytes(b"GGUF")
    llm = local.LocalLLM(str(write_gguf(tmp_path / "m.gguf")))
    llm._llm.n_tokens, llm._llm.n_batch, llm._llm._ctx.kv_cache_clear = 0, 512, lambda: None
    llm._llm.eval = lambda tokens: setattr(state, "written", 0 if len(tokens) > 1 else state.written + 1)         # the reply begins after the last piece of text
    state.llm = llm
    return state


def _png(w, h):
    out = io.BytesIO()
    Image.new("RGB", (w, h), "navy").save(out, "PNG")
    return out.getvalue()


def test_pictures_go_into_the_model(fake_eyes):
    llm, small, big = fake_eyes.llm, _png(300, 200), _png(2000, 1500)
    with Image.open(io.BytesIO(local._shrink(big, 460))) as im:
        assert 1000 < im.width < 1200 and im.width * im.height <= 460 * 48 * 48 and local._shrink(small, 460) is small
    assert llm.blind == "" and llm.complete_json("sys", "what is <__media__> this", schema={"type": "object"}, images=[small, big]) == {"points": ["peļņa\n"]}
    assert fake_eyes.seen == [len(small), len(local._shrink(big, 0.9 * 512))] and fake_eyes.freed_pictures == 2 and fake_eyes.projector.endswith("mmproj-m.gguf") and fake_eyes.on_gpu is False
    with pytest.raises(LLMError, match="Attach fewer"):
        llm.complete("sys", "x", 500, images=[small] * 40)
    assert fake_eyes.freed_pictures == 42 and llm.complete_json("sys", "no picture") == {"points": ["peļņa\n"]}


def test_a_wrong_file_for_pictures_is_reported(fake_eyes, tmp_path):
    fake_eyes.fits = False
    with pytest.raises(LLMError, match="mmproj-m.gguf does not fit this model"):
        fake_eyes.llm.complete("sys", "x", 500, images=[_png(9, 9)])
    del sys.modules["llama_cpp"].llama_chat_format.MTMDChatHandler
    with pytest.raises(LLMError, match="too old for pictures"):
        fake_eyes.llm.complete("sys", "x", 500, images=[_png(9, 9)])
    (tmp_path / "mmproj-m.gguf").unlink()
    assert "let-ai-see-pictures" in local.LocalLLM(str(tmp_path / "m.gguf")).blind


def test_the_file_for_pictures_of_another_model_is_left_alone(tmp_path):
    names = ("EuroLLM-9B-Instruct-2512.Q5_K_M.gguf", "Huihui-gemma-4-12B-it-qat-q4_0-abliterated-Q4_K.gguf", "Huihui-Qwen3.8-27B-abliterated-UD-Q3_K_XL.gguf", "mmproj-gemma-4-12B-it-f16.gguf")
    euro, gemma, qwen, eyes = (tmp_path / n for n in names)
    for f in (euro, gemma, qwen, eyes):
        f.write_bytes(b"GGUF")
    assert local.find_projector(gemma) == eyes and local.find_projector(euro) is None and local.find_projector(qwen) is None
    (tmp_path / "mmproj-model-f16.gguf").write_bytes(b"GGUF")                 # says nothing about its model
    assert local.find_projector(euro).name == "mmproj-model-f16.gguf" and local.find_projector(gemma) == eyes


def test_only_one_model_is_in_memory(fake_llama, tmp_path):
    one, two = (local.LocalLLM(str(write_gguf(tmp_path / n))) for n in ("a.gguf", "b.gguf"))
    assert fake_llama.closed == 1 and len(fake_llama.loads) == 2 and len(local._CACHE) == 1                    # the first one is closed although it is still held
    assert two.complete_json("s", "u") == {"points": ["peļņa\n"]} and len(fake_llama.loads) == 2
    assert one.complete_json("s", "u") == {"points": ["peļņa\n"]} and len(fake_llama.loads) == 3 and fake_llama.closed == 2        # and comes back when it is needed
    assert one.count_tokens("abc") == 3 and len(fake_llama.loads) == 3


def test_a_model_is_not_taken_away_while_it_writes(fake_llama, tmp_path):
    import threading
    first, second, seen = local.LocalLLM(str(write_gguf(tmp_path / "a.gguf"))), [], []
    other = str(write_gguf(tmp_path / "b.gguf"))
    late = threading.Thread(target=lambda: second.append(local.LocalLLM(other)))

    def busy(n, rate):
        if not seen:
            late.start()
            late.join(0.3)
        seen.append((n, len(second)))
    first.on_tokens = busy
    assert first.complete_json("s", "u") == {"points": ["peļņa\n"]} and seen and not any(x for _, x in seen)
    late.join(5)
    assert len(second) == 1 and fake_llama.closed == 1
