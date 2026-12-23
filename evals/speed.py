"""How fast the model servers are, alone and together, and whether they fit on the card.  python -m evals.speed   (through the queue)"""
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

from desk import models
from desk.prompt import messages, schema


def ask(m, i):
    text = "Policies:\n[repairs] Repairs: " + f"Rule {i}: a repair takes {i} days and costs €{i * 3}. " * 12
    d = httpx.post(f"http://127.0.0.1:{models.PORTS[m]}/v1/chat/completions", timeout=300, json=dict(messages=messages(f"What does repair {i} cost?", text), temperature=0, max_tokens=60, cache_prompt=True,
                   chat_template_kwargs={"enable_thinking": False}, response_format=dict(type="json_schema", json_schema=dict(name="a", strict=True, schema=schema(["repairs"]))))).json()
    if "timings" not in d:
        raise RuntimeError(d)
    return d["timings"]


def smi():
    return subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.total,utilization.gpu,clocks.sm,clocks.mem,power.draw,temperature.gpu,clocks_event_reasons.active", "--format=csv,noheader"], capture_output=True, text=True).stdout.strip()


for which, slots in ((("small",), 4), (("big",), 4), (("small", "big"), 4), (("small", "big"), 2)):
    t = time.time()
    running = models.start(which, slots=slots)
    print(which, "slots", slots, f"| ready after {time.time() - t:.0f} s |", smi(), flush=True)
    try:
        for m in which:
            for at_once in (1, 4) if slots == 4 else (1,):
                with ThreadPoolExecutor(at_once) as p:
                    a = time.time()
                    r = list(p.map(lambda i: ask(m, i), range(8)))
                    print(f"   {m}, {at_once} at a time: {(time.time() - a) / 8:.2f} s per answer | reads {sum(x['prompt_n'] for x in r) / sum(x['prompt_ms'] for x in r) * 1000:.0f} and writes {sum(x['predicted_n'] for x in r) / sum(x['predicted_ms'] for x in r) * 1000:.0f} tokens a second |", smi(), flush=True)
    finally:
        models.stop(running)
