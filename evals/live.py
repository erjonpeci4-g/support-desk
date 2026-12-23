"""The real thing instead of replayed answers: the same messages through both setups, one at a time, with the clock and the power meter running.

python -m evals.live        needs the graphics card, so run it through the queue
"""
import asyncio
import json
import random
import threading
import time
from pathlib import Path

import numpy as np
import pynvml

from desk.embed import Embedder
from desk.gateway import Gateway
from desk.models import start, stop
from evals.data import questions
from evals.grade import grade
from evals.measure import ALL

N = 100


class Meter(threading.Thread):
    """Reads the card's power ten times a second."""

    def __init__(self):
        super().__init__(daemon=True)
        pynvml.nvmlInit()
        self.h, self.rows, self.on = pynvml.nvmlDeviceGetHandleByIndex(0), [], True
        self.start()

    def run(self):
        while self.on:
            w = pynvml.nvmlDeviceGetPowerUsage(self.h) / 1000
            if w < 200:  # this laptop's card can't draw more than about 100 W; the driver sometimes reports nonsense while it wakes up
                self.rows.append((time.perf_counter(), w))
            time.sleep(.1)

    def between(self, a, b):
        t, w = np.array(self.rows).T
        k = (t >= a) & (t <= b)
        return float(np.trapezoid(w[k], t[k])), float(w[k].mean())


async def one(name, use, qs, meter):
    g = Gateway(use=use)
    for m in ("small", "big"):  # the first request of a server is slow, that is not what we measure
        await g.models.ask(m, g.messages("hello", "Policies:"), dict(type="object", properties=dict(answer=dict(type="string", maxLength=20)), required=["answer"]))
    rows, a = [], time.perf_counter()
    for q in qs:
        t = time.perf_counter()
        r = await g.answer(q["text"], q["customer"])
        rows.append(dict(seconds=time.perf_counter() - t, gpu=sum(c["seconds"] for c in r["cost"]), grade=grade(q, r["answer"], r["route"] == "person"), route=r["route"]))
    b = time.perf_counter()
    joules, watts = meter.between(a, b)
    s = [x["seconds"] for x in rows]
    res = dict(n=len(rows), right=np.mean([x["grade"] == "right" for x in rows]), p50=np.percentile(s, 50), p95=np.percentile(s, 95), gpu_seconds_per_1000=1000 * np.mean([x["gpu"] for x in rows]),
               took=b - a, mean_watts=watts, joules=joules)
    print(name, {k: round(float(v), 3) for k, v in res.items()}, flush=True)
    return {k: float(v) for k, v in res.items()}


async def main():
    qs = random.Random(5).sample(questions("test"), N)
    e = Embedder(2)
    e(["warm up"])
    took = []
    for q in qs:
        t = time.perf_counter()
        e([q["text"]])
        took.append(time.perf_counter() - t)
    running = start()
    meter = Meter()
    await asyncio.sleep(8)  # both models loaded, nobody asking
    now = time.perf_counter()
    idle = meter.between(now - 6, now)[1]
    res = dict(embed_seconds=float(np.median(took)), idle_watts=idle)
    print(res, flush=True)
    res["big"] = await one("big model for everything", ("guard",), qs, meter)
    stop(running)  # fresh servers, so the second setup gains nothing from what the first one read
    running = start()
    res["everything"] = await one("the desk", ALL, qs, meter)
    stop(running)
    for k in ("big", "everything"):  # what the answers add on top of the idle card
        r = res[k]
        r["wh_per_1000"] = 1000 / r["n"] * (r["joules"] - idle * r["took"]) / 3600
    print({k: round(res[k]["wh_per_1000"], 1) for k in ("big", "everything")}, "Wh per 1,000 answers above idle")
    out = Path(__file__).parent / "results"
    out.mkdir(exist_ok=True)
    (out / "live.json").write_text(json.dumps(res, indent=1), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
