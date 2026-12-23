"""Asks both models every question and records the answers. Needs the graphics card, so run it through the queue.

python -m evals.record sees           dev questions with 2 and with 4 policies; keeps the better number for each model in desk/settings.json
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
SETTINGS = RUNS.parent.parent / "desk/settings.json"


async def one_model(split, model, rec, embed, at_once, **changes):
    """Every question straight to one model, with the same search, orders and answer checks as in the real desk."""
    qs = questions(split)
    g = Gateway(models=rec, embed=embed, use=("small",) if model == "small" else (), small=-1, **changes)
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


async def sees(rec):
    """How many policies each model should see, decided on the dev questions: the most right answers, and the fewer policies if equal."""
    out = json.loads(SETTINGS.read_text())
    for model in ("small", "big"):
        tried = {}
        for n in (2, 4):
            print(f"{model}, {n} policies:", end=" ")
            tried[n] = await one_model("dev", model, rec, None, 4, **{f"{model}_sees": n})
            rec.save()
        out[f"{model}_sees"] = max(tried, key=lambda n: (sum(x["grade"] == "right" for x in tried[n]), -n))
        (RUNS / f"{model}-dev.json").write_text(json.dumps(tried[out[f"{model}_sees"]], ensure_ascii=False, indent=0), encoding="utf-8")
    SETTINGS.write_text(json.dumps(out))
    print(out, flush=True)


async def main(splits, live=True, which=("small", "big")):
    embed = None
    if "sees" in splits:
        return await sees(Recorded("dev", Models()))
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
