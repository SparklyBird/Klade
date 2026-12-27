"""Installs llama-cpp-python with GPU support, no compiler and no CUDA Toolkit needed.

    python -m app.tools.install_runtime            best option for this computer
    python -m app.tools.install_runtime vulkan     force one: cuda, vulkan or cpu
"""
import subprocess
import sys

from ..llm import gguf

INDEX = "https://abetlen.github.io/llama-cpp-python/whl/"
DEPS = ["numpy", "typing-extensions", "diskcache", "jinja2"]
# Windows wheels do not contain NVIDIA's libraries. Linux wheels use the system's.
NVIDIA = ["nvidia-cublas-cu12", "nvidia-cuda-runtime-cu12"] if sys.platform == "win32" else []
OPTIONS = {"cuda": [("NVIDIA CUDA 12.5", "cu125", NVIDIA), ("NVIDIA CUDA 12.4", "cu124", NVIDIA)],
           "vulkan": [("Vulkan (GPU)", "vulkan", [])],
           "cpu": [("CPU only", "cpu", [])]}
CHECK = ("from app.llm import runtime; m = runtime.import_llama(); "
         "print(runtime.info()['version'], bool(m.llama_supports_gpu_offload()))")


def pip(*args) -> bool:
    return subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", *args]).returncode == 0


def check() -> tuple:
    """(works, version, gpu, reason), tested in a fresh process so half-loaded DLLs cannot interfere."""
    try:
        r = subprocess.run([sys.executable, "-c", CHECK], capture_output=True, text=True, timeout=180)
    except subprocess.TimeoutExpired:
        return False, None, False, "it did not answer"
    out = r.stdout.split()
    if r.returncode == 0 and len(out) >= 2:
        return True, out[-2], out[-1] == "True", ""
    return False, None, False, (r.stderr.strip().splitlines() or ["unknown error"])[-1][:300]


def main(argv) -> int:
    want = argv[0].lower() if argv else ""
    if want and want not in OPTIONS:
        print(f"Unknown option '{want}'. Use cuda, vulkan or cpu.")
        return 2
    print("Close Klade first if it is running.")
    gpu = gguf.detect_gpu()
    print(f"Graphics card: {gpu['name']}, {gpu['totalMiB'] / 1024:.0f} GB" if gpu else "No NVIDIA graphics card found.")
    order = [want] if want else (["cuda", "vulkan", "cpu"] if gpu else ["cpu"])
    if not pip("-q", *DEPS):
        print("Package install failed. Check the internet connection and run this again.")
        return 1
    for label, tag, extra in [o for k in order for o in OPTIONS[k]]:
        print(f"\nInstalling: {label}")
        if extra:
            print("This downloads about 0.6 GB of NVIDIA libraries the first time.")
            if not pip("--only-binary=:all:", *extra):
                continue
        # Only the project's own wheel index: PyPI has the source package, which would need a compiler.
        if not pip("--upgrade", "--force-reinstall", "--no-deps", "--only-binary=:all:",
                   "--index-url", INDEX + tag, "llama-cpp-python"):
            print(f"No ready-made package found for Python {sys.version_info.major}.{sys.version_info.minor}.")
            continue
        ok, version, on_gpu, why = check()
        if not ok or (tag != "cpu" and not on_gpu):
            print(f"Installed, but it does not work here: {why or 'the GPU was not recognised'}")
            continue
        print(f"\nReady. llama-cpp-python {version}, {label}.")
        if tag == "cpu" and gpu:
            print("Your graphics card is not used, so a large model will be slow.")
        print("Next: drag your .gguf file onto test-model.bat, or start Klade and paste its path in Settings.")
        return 0
    print("\nNo ready-made package worked. See 'Local models' in README.md for building it yourself.")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
