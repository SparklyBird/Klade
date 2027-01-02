"""GGUF header reader and GPU-layer estimate for local models.

Pure Python, no llama-cpp-python needed. Reads only metadata (never the weights), so it is fast
even on a 15 GB file.
"""
from __future__ import annotations

import struct
import subprocess
import sys
from pathlib import Path

_FIXED = {0: ("<B", 1), 1: ("<b", 1), 2: ("<H", 2), 3: ("<h", 2), 4: ("<I", 4), 5: ("<i", 4),
          6: ("<f", 4), 7: ("<?", 1), 10: ("<Q", 8), 11: ("<q", 8), 12: ("<d", 8)}
_STRING, _ARRAY = 8, 9
_MAX_STR = 1 << 20          # strings above 1 MiB are skipped, not loaded
_KEEP_STR = 1 << 17         # only keep short strings (chat template is ~ 10 KB)
_MAX_KEYS = 100_000

# llama.cpp general.file_type -> label (only the common ones; unknown ids show as "type N")
_FILE_TYPES = {0: "F32", 1: "F16", 2: "Q4_0", 3: "Q4_1", 7: "Q8_0", 8: "Q5_0", 9: "Q5_1", 10: "Q2_K",
               11: "Q3_K_S", 12: "Q3_K_M", 13: "Q3_K_L", 14: "Q4_K_S", 15: "Q4_K_M", 16: "Q5_K_S",
               17: "Q5_K_M", 18: "Q6_K", 19: "IQ2_XXS", 20: "IQ2_XS", 21: "Q2_K_S", 22: "IQ3_XS",
               23: "IQ3_XXS", 24: "IQ1_S", 25: "IQ4_NL", 26: "IQ3_S", 27: "IQ3_M", 28: "IQ2_S",
               29: "IQ2_M", 30: "IQ4_XS", 31: "IQ1_M", 32: "BF16"}

GIB = 1024 ** 3
MIB = 1024 ** 2


class GGUFError(ValueError):
    pass


def _read(f, fmt, size):
    b = f.read(size)
    if len(b) != size:
        raise GGUFError("File ends inside the header (truncated or not a GGUF file).")
    return struct.unpack(fmt, b)[0]


def _read_str(f, keep=True):
    n = _read(f, "<Q", 8)
    if n > _MAX_STR:
        f.seek(n, 1)
        return None
    b = f.read(n)
    if len(b) != n:
        raise GGUFError("File ends inside the header (truncated or not a GGUF file).")
    return b.decode("utf-8", "replace") if keep and n <= _KEEP_STR else None


def _read_value(f, t, keep=True):
    if t in _FIXED:
        fmt, size = _FIXED[t]
        return _read(f, fmt, size)
    if t == _STRING:
        return _read_str(f, keep)
    if t == _ARRAY:
        et = _read(f, "<I", 4)
        n = _read(f, "<Q", 8)
        if et in _FIXED:
            fmt, size = _FIXED[et]
            if n <= 1024:   # per-layer settings; vocabulary-sized arrays are skipped
                return [_read(f, fmt, size) for _ in range(n)]
            f.seek(size * n, 1)
        elif et == _STRING:
            for _ in range(n):
                ln = _read(f, "<Q", 8)
                f.seek(ln, 1)
        else:
            raise GGUFError(f"Unsupported array element type {et}.")
        return None   # arrays (vocab, merges, scores) are skipped
    raise GGUFError(f"Unsupported value type {t}.")


def read_gguf_metadata(path) -> dict:
    """Returns scalars, short strings and per-layer arrays. Vocabulary arrays are skipped."""
    meta: dict = {}
    with open(path, "rb", buffering=1 << 20) as f:
        if f.read(4) != b"GGUF":
            raise GGUFError("Not a GGUF file (missing 'GGUF' header).")
        version = _read(f, "<I", 4)
        if version not in (2, 3):
            raise GGUFError(f"Unsupported GGUF version {version}.")
        n_tensors = _read(f, "<Q", 8)
        n_kv = _read(f, "<Q", 8)
        if n_kv > _MAX_KEYS:
            raise GGUFError("Header looks corrupt (too many metadata keys).")
        meta["_version"], meta["_tensors"] = version, n_tensors
        for _ in range(n_kv):
            key = _read_str(f)
            t = _read(f, "<I", 4)
            val = _read_value(f, t)
            if key is not None and val is not None:
                meta[key] = val
    return meta


def _kv_shape(m: dict, arch: str):
    """[(bytes per token of context, token limit or None)] per layer, or None when the header lacks the numbers.
    Hybrid models (Qwen3.5+) cache only every Nth layer. Sliding-window models (Gemma) cap most layers."""
    def get(k):
        return m.get(f"{arch}.{k}")

    def at(v, i):
        return v[i] if isinstance(v, list) and i < len(v) else None if isinstance(v, list) else v
    n, heads, kv_heads = get("block_count"), get("attention.head_count"), get("attention.head_count_kv")
    kv_heads = kv_heads or heads
    key = get("attention.key_length") or (get("embedding_length") // at(heads, 0) if get("embedding_length") and at(heads, 0) else 0)
    if not n or not kv_heads or not key:
        return None
    interval, window = get("full_attention_interval"), get("attention.sliding_window")
    pattern = get("attention.sliding_window_pattern")
    own = n - (get("attention.shared_kv_layers") or 0)   # later layers reuse earlier caches
    out = []
    for i in range(n):
        if i >= own or (interval and (i + 1) % interval):
            out.append((0, None))
            continue
        sliding = bool(window and (at(pattern, i) if isinstance(pattern, list) else pattern and (i + 1) % pattern))
        k = (get("attention.key_length_swa") or key) if sliding else key
        out.append((2 * (at(kv_heads, i) or 0) * k * 2, window + 512 if sliding else None))   # f16 keys + values
    return out


def kv_bytes(desc: dict, n_ctx: int) -> float:
    if not desc.get("kv"):
        return desc["layers"] * 0.05 * GIB * n_ctx / 8192   # typical 8B-30B layer
    return sum(b * min(n_ctx, cap or n_ctx) for b, cap in desc["kv"])


def describe_model(path) -> dict:
    """Short, UI-ready summary: architecture, layers, quantization, context, thinking-template flag."""
    p = Path(path)
    size = p.stat().st_size
    m = read_gguf_metadata(p)
    arch = str(m.get("general.architecture") or "unknown")

    def num(suffix):
        v = m.get(f"{arch}.{suffix}")
        return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None

    tpl = m.get("tokenizer.chat_template")
    ft = m.get("general.file_type")
    return {
        "arch": arch,
        "name": m.get("general.name") or p.stem,
        "sizeLabel": m.get("general.size_label"),
        "quant": _FILE_TYPES.get(ft, f"type {ft}") if isinstance(ft, int) else None,
        "layers": num("block_count"),
        "trainCtx": num("context_length"),
        "kv": _kv_shape(m, arch),
        "sizeBytes": size,
        "thinkingTemplate": bool(isinstance(tpl, str) and "<think>" in tpl),
    }


# ---------- hardware ----------

def _run(cmd, timeout=3):
    kw = {}
    if sys.platform == "win32":
        kw["creationflags"] = 0x08000000   # CREATE_NO_WINDOW
    return subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace", timeout=timeout, **kw)


def detect_gpu() -> dict | None:
    """First NVIDIA GPU via nvidia-smi: {name, totalMiB, freeMiB}. None if not available."""
    try:
        r = _run(["nvidia-smi", "--query-gpu=name,memory.total,memory.free", "--format=csv,noheader,nounits"])
        if r.returncode != 0 or not r.stdout.strip():
            return None
        name, total, free = [x.strip() for x in r.stdout.strip().splitlines()[0].split(",")]
        return {"name": name, "totalMiB": int(float(total)), "freeMiB": int(float(free))}
    except Exception:
        return None


# ---------- GPU layer suggestion ----------

def suggest_gpu_layers(desc: dict, n_ctx: int, free_vram_mib: int | None) -> int:
    """How many layers fit in free VRAM. -1 = all of them (also when there is nothing to measure).

    Deliberately cautious: Windows does not fail when VRAM runs out, it pages to system RAM and crawls.
    """
    n_layers, size = desc.get("layers"), desc["sizeBytes"]
    if not n_layers or free_vram_mib is None:
        return -1
    per_layer = size / (n_layers + 1) + kv_bytes(desc, n_ctx) / n_layers   # +1: output layer
    reserve = (0.6 + 0.15 * n_ctx / 8192) * GIB   # compute buffers, and some room for other programs
    fit = int((free_vram_mib * MIB - reserve) // per_layer)
    return -1 if fit > n_layers else max(0, fit)
