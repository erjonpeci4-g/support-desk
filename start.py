"""Sets everything up and opens Support Desk. Run it again any time; only the first start is slow.

python start.py

First start: installs the Python packages (about 150 MB), downloads the program that runs the models (llama.cpp, 31 MB)
and the models from Hugging Face (4.5 GB), then opens the page. After that nothing leaves your computer.
No Docker and no Kubernetes needed. A graphics card with 6 GB of memory is best; without one it works, but slowly.
"""
import platform
import shutil
import socket
import subprocess
import sys
import tarfile
import threading
import time
import urllib.request
import venv
import webbrowser
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENV = HERE / ".venv-app"
PY = ENV / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
URL = "http://127.0.0.1:8040"
HF = "https://huggingface.co"
MODELS = {"bge-small-tokenizer.json": f"{HF}/BAAI/bge-small-en-v1.5/resolve/main/tokenizer.json",
          "bge-small.onnx": f"{HF}/BAAI/bge-small-en-v1.5/resolve/main/onnx/model.onnx",
          "qwen3.5-2b-q4.gguf": f"{HF}/unsloth/Qwen3.5-2B-GGUF/resolve/main/Qwen3.5-2B-Q4_K_M.gguf",
          "qwen3.5-4b-q4.gguf": f"{HF}/ggml-org/Qwen3.5-4B-GGUF/resolve/main/Qwen3.5-4B-Q4_K_M.gguf"}
LLAMA = "https://github.com/ggml-org/llama.cpp/releases/download/b13602/llama-b13602-bin-"
KINDS = {"win32": "win-vulkan-x64.zip", "linux": "ubuntu-vulkan-x64.tar.gz", "darwin": "macos-arm64.tar.gz"}

# Python tries IPv6 first and waits long where that is broken, so IPv4 addresses go to the front
_all = socket.getaddrinfo
socket.getaddrinfo = lambda *a, **k: sorted(_all(*a, **k), key=lambda x: x[0] != socket.AF_INET)


def get(url):
    try:
        return urllib.request.urlopen(url, timeout=3).read()
    except OSError:
        return None


def packages():
    done, wanted = ENV / "installed.txt", (HERE / "requirements.txt").read_text()
    if PY.exists() and done.exists() and done.read_text() == wanted:
        return
    print("Installing the Python packages (a minute or two, only the first time)...")
    if not PY.exists():
        venv.create(ENV, with_pip=True)
    if subprocess.run([PY, "-m", "pip", "--version"], capture_output=True).returncode:
        subprocess.run([PY, "-m", "ensurepip"], check=True, capture_output=True)
    subprocess.run([PY, "-m", "pip", "install", "-q", "--disable-pip-version-check", "-r", HERE / "requirements.txt"], check=True)
    done.write_text(wanted)


def download(url, path):
    """Goes on where it stopped if the connection breaks."""
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    part, last, tries = path.with_name(path.name + ".part"), 0, 0
    while True:
        have = part.stat().st_size if part.exists() else 0
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"Range": f"bytes={have}-"}), timeout=60) as r, open(part, "ab" if r.status == 206 else "wb") as f:
                have = have if r.status == 206 else 0
                size = have + int(r.headers.get("Content-Length", 0))
                while chunk := r.read(1 << 20):
                    f.write(chunk)
                    have += len(chunk)
                    if size > 50e6 and time.time() - last > 3:
                        print(f"  {path.name}: {have / 1e9:.2f} of {size / 1e9:.2f} GB", flush=True)
                        last = time.time()
            if have >= size:
                return part.replace(path)
        except OSError:
            if tries >= 20:
                raise
        tries += 1
        time.sleep(2)


def llama():
    folder = HERE / "tools/llama"
    if any((folder / n).exists() for n in ("llama-server.exe", "llama-server")):
        return
    kind = KINDS.get(sys.platform)
    if not kind or (sys.platform != "darwin" and platform.machine().lower() not in ("amd64", "x86_64")):
        sys.exit("This runs on Windows, Linux (both x64) and Macs with an Apple chip.")
    print("Downloading the program that runs the models (llama.cpp)...")
    pack = HERE / "tools" / kind
    download(LLAMA + kind, pack)
    tmp = HERE / "tools/unpacked"
    shutil.rmtree(tmp, ignore_errors=True)
    if kind.endswith("zip"):
        zipfile.ZipFile(pack).extractall(tmp)
    else:
        tarfile.open(pack).extractall(tmp, filter="data")
    next(tmp.rglob("llama-server*")).parent.replace(folder)
    shutil.rmtree(tmp, ignore_errors=True)
    pack.unlink()


def open_page():
    while get(URL + "/healthz") is None:
        time.sleep(1)
    print(f"Ready: {URL}  (press Ctrl+C here to stop)")
    webbrowser.open(URL)


if __name__ == "__main__":
    if sys.version_info < (3, 11):
        sys.exit("This needs Python 3.11 or newer: https://www.python.org/downloads")
    if get(URL + "/healthz") is not None:
        print(f"Already running: {URL}")
        webbrowser.open(URL)
        sys.exit()
    try:
        packages()
        llama()
        for name, url in MODELS.items():
            if not (HERE / "models" / name).exists():
                print(f"Downloading {name} (only the first time)...")
            download(url, HERE / "models" / name)
        print("Starting the two models...")
        threading.Thread(target=open_page, daemon=True).start()
        subprocess.run([PY, "-X", "utf8", "run.py"], cwd=HERE)
    except subprocess.CalledProcessError as e:
        sys.exit(f"This step failed: {' '.join(map(str, e.cmd))}")
    except OSError as e:
        sys.exit(f"Something went wrong: {e}. Check your internet connection and run this again.")
    except KeyboardInterrupt:
        pass
