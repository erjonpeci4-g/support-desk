"""Picks the questions the running desk is checked with (questions/checks.json): dev questions of every kind that the desk answers right today,
so a wrong answer later means that something got worse.  python -m evals.make_checks"""
import asyncio
import json
import random
from pathlib import Path

from evals.data import questions
from evals.measure import ALL, Memo, run
from evals.recorded import Recorded

WANT = dict(policy=18, hard=10, order=8, person=6)


async def main():
    qs = questions("dev")
    rows = {r["id"]: r for r in await run(qs, Recorded("dev"), Memo(), tuple(u for u in ALL if u != "cache"))}
    r, out = random.Random(4), []
    for kind, n in WANT.items():
        good = [q for q in qs if q["kind"] == kind and rows[q["id"]]["grade"] == "right"]
        if kind == "policy":  # mostly ones a model answers, a saved reply says little about the models
            good = [q for q in good if rows[q["id"]]["route"] in ("small", "big")] or good
        out += r.sample(good, min(n, len(good)))
    out = [{k: q.get(k) for k in ("id", "text", "customer", "must", "yes", "person", "tone")} for q in out]
    (Path(__file__).resolve().parent.parent / "questions/checks.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(out), "check questions")


if __name__ == "__main__":
    asyncio.run(main())
