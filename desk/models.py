"""Talks to the two model servers (llama.cpp's llama-server), and can start them."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
FILES = {"small": "qwen3.5-2b-q4.gguf", "big": "qwen3.5-4b-q4.gguf"}
NAMES = {"small": "Qwen3.5-2B", "big": "Qwen3.5-4B"}
PORTS = {"small": 8041, "big": 8042}
SLOTS = 4


class Down(Exception):
    pass


class Models:
    def __init__(self, urls=None):
        self.urls = urls or {m: os.environ.get(f"DESK_{m.upper()}_URL", f"http://127.0.0.1:{PORTS[m]}") for m in PORTS}
        self.http = httpx.AsyncClient(timeout=httpx.Timeout(60, connect=2))

    async def ask(self, model, messages, schema, limit=220):
        """Returns the parsed JSON and what it cost."""
        body = dict(messages=messages, temperature=0, max_tokens=limit, cache_prompt=True, chat_template_kwargs={"enable_thinking": False},
                    response_format=dict(type="json_schema", json_schema=dict(name="answer", strict=True, schema=schema)))
        try:
            r = await self.http.post(self.urls[model] + "/v1/chat/completions", json=body)
            r.raise_for_status()
            d = r.json()
        except httpx.HTTPError as e:
            raise Down(f"{model}: {type(e).__name__}")
        t = d.get("timings", {})
        cost = dict(model=model, prompt=d["usage"]["prompt_tokens"], read=t.get("prompt_n", 0), wrote=d["usage"]["completion_tokens"],
                    seconds=round((t.get("prompt_ms", 0) + t.get("predicted_ms", 0)) / 1000, 4))
        try:
            return json.loads(d["choices"][0]["message"]["content"]), cost
        except (json.JSONDecodeError, KeyError):  # cut off at the limit
            return None, cost

    async def up(self):
        out = {}
        for m, url in self.urls.items():
            try:
                out[m] = (await self.http.get(url + "/health", timeout=1)).status_code == 200
            except httpx.HTTPError:
                out[m] = False
        return out


def start(which=("small", "big"), slots=SLOTS, host="127.0.0.1", cpu=False):
    """Starts the model servers and waits until both answer."""
    exe = ROOT / "tools/llama" / ("llama-server.exe" if sys.platform == "win32" else "llama-server")
    # --cache-ram 0: the server doesn't keep old conversations in memory. It copied 280 MB for each question, and a question
    # measured twice would have been quicker the second time. The part of the prompt all questions share stays read in each slot.
    running = []
    for m in which:
        try:
            if httpx.get(f"http://127.0.0.1:{PORTS[m]}/health", timeout=1).status_code == 200:
                continue
        except httpx.HTTPError:
            pass
        log = open(ROOT / "models" / f"{m}.log", "w")
        running.append(subprocess.Popen([str(exe), "-m", str(ROOT / "models" / FILES[m]), "--host", host, "--port", str(PORTS[m]), "-ngl", "0" if cpu else "99",
                                         "-c", str(3072 * slots), "-np", str(slots), "--cache-ram", "0", "--metrics", "--jinja", "--reasoning-budget", "0", "--no-webui"], stdout=log, stderr=log, cwd=exe.parent))
    for m in which:
        for _ in range(240):
            try:
                if httpx.get(f"http://127.0.0.1:{PORTS[m]}/health", timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            if any(p.poll() is not None for p in running):
                stop(running)
                raise RuntimeError(f"The {m} model's server stopped. See models/{m}.log")
            time.sleep(.5)
        else:
            stop(running)
            raise RuntimeError(f"The {m} model didn't start. See models/{m}.log")
    warm(which, slots)
    return running


def warm(which, slots, rounds=2):
    """A new server's first answers take ten times as long. Get them out of the way, and leave the shared part of the prompt read in every slot."""
    from concurrent.futures import ThreadPoolExecutor

    from desk.prompt import messages, schema
    body = dict(messages=messages("Do you repair bikes?", "Policies:\n[repairs] Repairs: We repair bikes."), temperature=0, max_tokens=60, cache_prompt=True,
                chat_template_kwargs={"enable_thinking": False}, response_format=dict(type="json_schema", json_schema=dict(name="answer", strict=True, schema=schema(["repairs"]))))
    with ThreadPoolExecutor(slots) as pool:
        for m in which:
            for _ in range(rounds):
                list(pool.map(lambda _: httpx.post(f"http://127.0.0.1:{PORTS[m]}/v1/chat/completions", json=body, timeout=300), range(slots)))


def stop(running):
    for p in running:
        p.terminate()
    for p in running:
        p.wait(10)
