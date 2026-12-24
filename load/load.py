"""Sends messages at a fixed pace, like real customers who don't wait for each other, and reports how long they waited.

python -m load.load http://localhost:8045 --rate 20 --seconds 60 --mix cheap
mix: real (as in the test questions) or cheap (only what needs no model, to load the gateway itself)
"""
import argparse
import asyncio
import json
import random
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import httpx
import numpy as np

from evals.data import questions
from evals.grade import grade


async def send(a):
    r = random.Random(a.seed)
    qs = questions("test")
    if a.mix == "cheap":
        rows = json.loads((Path(__file__).resolve().parent.parent / "evals/runs/test-rows.json").read_text(encoding="utf-8"))["router and saved replies"]
        ok = {x["id"] for x in rows if x["route"] == "ready"}
        qs = [q for q in qs if q["id"] in ok]
    out, tasks = [], []
    # a connection for each message, as from different customers: reused ones stay with the copies that were there first
    async with httpx.AsyncClient(timeout=60, limits=httpx.Limits(max_connections=None, max_keepalive_connections=0)) as http:
        async def go(q):
            t = time.perf_counter()
            try:
                x = await http.post(a.url + "/api/ask", json=dict(text=q["text"], customer=q["customer"]))
                d = x.json() if x.status_code == 200 else {}
            except httpx.HTTPError as e:
                d = dict(error=type(e).__name__)
                x = None
            out.append(dict(at=t - t0, seconds=time.perf_counter() - t, route=d.get("route", "failed"), gpu=d.get("gpu", 0), version=d.get("version"),
                            busy=x is not None and x.status_code == 503, grade=grade(q, d["answer"], d["route"] == "person") if "route" in d else "failed"))
        t0, due = time.perf_counter(), 0.0
        while due < a.seconds:  # by the clock, so a slow timer does not lower the rate
            await asyncio.sleep(max(0, due - (time.perf_counter() - t0)))
            tasks.append(asyncio.create_task(go(r.choice(qs))))
            due += r.expovariate(a.rate)
        await asyncio.gather(*tasks)
    return out


def part(a):
    return asyncio.run(send(a))


def main(a):
    n = max(1, round(a.rate / 60))  # one process can't send fast enough on its own
    if n == 1:
        out = part(a)
    else:
        with ProcessPoolExecutor(n) as pool:
            out = sum(pool.map(part, [argparse.Namespace(**{**vars(a), "rate": a.rate / n, "seed": a.seed * 100 + i}) for i in range(n)]), [])
    s = np.array([x["seconds"] for x in out if not x["busy"]])  # waiting time of everybody who was let in
    res = dict(rate=a.rate, seconds=a.seconds, mix=a.mix, sent=len(out), sent_per_second=round(len(out) / a.seconds, 1), turned_away=sum(x["busy"] for x in out), failed=sum(x["route"] == "failed" and not x["busy"] for x in out), answered_per_second=round(sum(x["route"] != "failed" for x in out) / a.seconds, 1), right=float(np.mean([x["grade"] == "right" for x in out])),
               p50=float(np.percentile(s, 50)), p95=float(np.percentile(s, 95)), p99=float(np.percentile(s, 99)), routes=dict(Counter(x["route"] for x in out)),
               by_10s=[dict(at=i, p95=round(float(np.percentile([x["seconds"] for x in out if i <= x["at"] < i + 10 and not x["busy"]] or [0], 95)), 3)) for i in range(0, a.seconds, 10)])
    print(json.dumps(res))
    if a.out:
        p = Path(__file__).resolve().parent.parent / "evals/results" / f"{a.out}.json"
        p.write_text(json.dumps(res, indent=1), encoding="utf-8")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("url")
    p.add_argument("--rate", type=float, default=2)
    p.add_argument("--seconds", type=int, default=60)
    p.add_argument("--mix", default="real", choices=["real", "cheap"])
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--out")
    main(p.parse_args())
