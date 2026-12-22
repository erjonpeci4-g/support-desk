"""Asks both models every question and records the answers. Needs the graphics card, so run it through the queue.

python -m evals.record train dev      four at a time, to learn from
python -m evals.record test           one at a time, so the seconds are clean
Add --big or --small to ask only that model.
"""
import asyncio
import json
import sys
import time
from pathlib import Path

from desk.gateway import Gateway
from desk.models import Models, start, stop
from evals.data import questions
from evals.grade import grade
from evals.recorded import Recorded

RUNS = Path(__file__).resolve().parent / "runs"


async def one_model(split, model, rec, embed, at_once):
    """Every question straight to one model, with the same search, orders and answer checks as in the real desk."""
    qs = questions(split)
    g = Gateway(models=rec, embed=embed, use=("small",) if model == "small" else (), small=-1)
    g.escalate = False
    gate = asyncio.Semaphore(at_once)

    async def go(q):
        async with gate:
            r = await g.answer(q["text"], q["customer"])
        passed = r["route"] == "person"
        return dict(id=q["id"], text=q["text"], source=q["source"], kind=q["kind"], topic=q["topic"], answer=r["answer"], why=r["why"], shown=r["shown"], used=r["source"],
                    cost=r["cost"], seconds=r["seconds"], blocked=False, passed=passed, grade=grade(q, r["answer"], passed))
    rows = await asyncio.gather(*map(go, qs))
    RUNS.mkdir(exist_ok=True)
    (RUNS / f"{model}-{split}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=0), encoding="utf-8")
    n = len(rows)
    print(split, model, {k: round(sum(x["grade"] == k for x in rows) / n, 3) for k in ("right", "wrong", "passed on")}, "GPU s per answer", round(sum(c["seconds"] for x in rows for c in x["cost"]) / n, 3), flush=True)
    return rows


async def main(splits, live=True, which=("small", "big")):
    embed = None
    for split in splits:
        rec = Recorded(split, Models() if live else None)
        for model in which:
            t = time.time()
            g = await one_model(split, model, rec, embed, 1 if split == "test" else 4)
            print(f"   {time.time() - t:.0f} s, {rec.asked} asked", flush=True)
            rec.save()


if __name__ == "__main__":
    replay = "--replay" in sys.argv
    splits = [a for a in sys.argv[1:] if a[0] != "-"]
    which = [m for m in ("small", "big") if f"--{m}" in sys.argv] or ["small", "big"]
    running = [] if replay else start(which)
    try:
        asyncio.run(main(splits, not replay, which))
    finally:
        stop(running)
