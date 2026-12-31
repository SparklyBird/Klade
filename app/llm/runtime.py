"""Finding, loading and probing the llama-cpp-python runtime.

Windows GPU wheels need NVIDIA's cuBLAS and CUDA runtime DLLs. install-local-model.bat puts them in the
virtual environment through pip (nvidia-cublas-cu12, nvidia-cuda-runtime-cu12), so no CUDA Toolkit is
needed. They live in site-packages/nvidia/*/bin, which Windows does not search, so they are loaded here
before llama_cpp is imported.
"""
from __future__ import annotations

import collections
import ctypes
import importlib.metadata
import importlib.util
import os
import sys
from pathlib import Path

from .base import LLMError

END = ".bat" if sys.platform == "win32" else ".sh"          # of the files in the Klade folder that a person starts
INSTALL_HINT = f"Run install-local-model{END} in the Klade folder"
_DLL_ORDER = ("cudart64_", "cublasLt64_", "cublas64_")   # dependency order
_LOG: collections.deque = collections.deque(maxlen=400)   # recent llama.cpp log lines
_OFFLOADED: list = []
_log_cb = None                                            # keep a reference, C holds only a pointer


def package_dir() -> Path | None:
    try:
        spec = importlib.util.find_spec("llama_cpp")
    except (ImportError, ValueError):
        return None
    return Path(spec.origin).parent if spec and spec.origin else None


def info() -> dict:
    root = package_dir()
    if root is None:
        return {"installed": False, "version": None}
    try:
        ver = importlib.metadata.version("llama-cpp-python")
    except importlib.metadata.PackageNotFoundError:
        ver = None
    return {"installed": True, "version": ver}


def arch_supported(arch: str) -> bool | None:
    """Does the installed llama.cpp know this architecture? None = cannot tell.
    Its core library holds every supported architecture name as a C string."""
    root = package_dir()
    if root is None or not arch or arch == "unknown":
        return None
    libs = [p for p in (root / "lib").glob("*llama*") if p.suffix.lower() in (".dll", ".so", ".dylib")]
    needle = arch.encode() + b"\x00"
    try:
        return any(needle in p.read_bytes() for p in libs) if libs else None
    except OSError:
        return None


def gpu_build() -> bool:
    """Was the installed package built with a GPU backend? Reads file names only, loads nothing."""
    root = package_dir()
    names = [p.name.lower() for p in (root / "lib").glob("*")] if root else []
    return any(k in n for n in names for k in ("cuda", "vulkan", "metal", "hip", "sycl"))


def _nvidia_dirs() -> list:
    spec = importlib.util.find_spec("nvidia")
    roots = list(spec.submodule_search_locations) if spec and spec.submodule_search_locations else []
    return [d for r in roots for d in Path(r).glob("*/bin") if any(d.glob("*.dll"))]


def _preload_nvidia():
    dirs = _nvidia_dirs()
    for d in dirs:
        os.add_dll_directory(str(d))
        os.environ["PATH"] = str(d) + os.pathsep + os.environ.get("PATH", "")
    dlls = [f for d in dirs for f in d.glob("*.dll")]
    for prefix in _DLL_ORDER:
        for f in dlls:
            if f.name.lower().startswith(prefix.lower()):
                try:
                    ctypes.WinDLL(str(f))
                except OSError:
                    pass   # the import below reports the real problem


def import_llama():
    """Imports llama_cpp and returns the module, or raises LLMError with the next step to take."""
    global _log_cb
    if package_dir() is None:
        raise LLMError(f"The local model runtime is not installed. {INSTALL_HINT}.")
    if sys.platform == "win32" and "llama_cpp" not in sys.modules:
        _preload_nvidia()
    try:
        import llama_cpp
    except ImportError as e:
        raise LLMError(f"The local model runtime could not be imported ({str(e)[:160]}). {INSTALL_HINT}.") from None
    except (OSError, RuntimeError) as e:
        raise LLMError("The local model runtime is installed but its libraries do not load "
                       f"({str(e)[:200]}). {INSTALL_HINT} to repair it.") from None
    if _log_cb is None:
        @llama_cpp.llama_log_callback
        def cb(_level, text, _user):
            try:
                line = text.decode("utf-8", "replace").rstrip()
                _LOG.append(line)
                if "offloaded" in line and "layers to GPU" in line:      # hundreds of lines follow it
                    _OFFLOADED[:] = [line.split("offloaded", 1)[1].split("layers", 1)[0].strip()]
            except Exception:  # noqa: BLE001 - never raise into C
                pass
        _log_cb = cb
        llama_cpp.llama_log_set(cb, ctypes.c_void_p(0))
    return llama_cpp


def clear_log():
    _LOG.clear()
    _OFFLOADED.clear()


def last_errors(n: int = 2) -> str:
    """The most telling lines llama.cpp printed since clear_log()."""
    keys = ("error", "failed", "unable", "unknown model", "out of memory", "insufficient")
    lines = [ln for ln in _LOG if any(k in ln.lower() for k in keys)]
    return " | ".join(dict.fromkeys(ln[:180] for ln in lines[:n]))


def offloaded_layers() -> str | None:
    """'40/66' from llama.cpp's own 'offloaded 40/66 layers to GPU' line."""
    return _OFFLOADED[0] if _OFFLOADED else None
