"""Compares ways of asking, on 120 training questions, before anything is tuned or tested.  python -m evals.prompts   (through the graphics card queue)"""
import asyncio
import json
import random
import time
from pathlib import Path

from desk import prompt
from desk.gateway import Gateway
from desk.models import Models, start, stop
from evals.data import questions
from evals.grade import grade
from evals.measure import Memo

PLAIN, SCHEMA, MESSAGES = prompt.EXAMPLES, prompt.schema, prompt.messages


def thinking(sources):
    s = SCHEMA(sources)
    return {**s, "required": ["source", "rule", "answer", "needs_person"], "properties": dict(source=s["properties"]["source"], rule=dict(type="string", maxLength=160), answer=s["properties"]["answer"], needs_person=s["properties"]["needs_person"])}


def with_rule(text, ctx):
    m = MESSAGES(text, ctx)
    m[0] = dict(m[0], content=m[0]["content"] + "\n- In rule, first note the one rule that decides and whether it fits this customer, with the numbers.")
    notes = iter(["repairs: 6 to 8 working days, counter before 11:30", "repairs: e-bikes are not repaired, so no", "trade_in: under 9 years; 11 is more than 9, so no", "rental: an injury is in no policy"])
    for x in m:
        if x["role"] == "assistant":
            a = json.loads(x["content"])
            x["content"] = json.dumps(dict(source=a["source"], rule=next(notes), answer=a["answer"], needs_person=a["needs_person"]), ensure_ascii=False)
    return m


WAYS = {"rules only": ([], SCHEMA, MESSAGES, 4), "+ examples": (PLAIN, SCHEMA, MESSAGES, 4), "+ examples, 2 policies": (PLAIN, SCHEMA, MESSAGES, 2),
        "+ examples, rule first": (PLAIN, thinking, with_rule, 4), "+ examples, rule first, 2 policies": (PLAIN, thinking, with_rule, 2)}


async def main():
    qs = random.Random(8).sample([q for q in questions("train") if q["kind"] != "person"], 120)
    embed, out = Memo(), {}
    embed([q["text"] for q in qs])
    for model in ("small", "big"):
        for way, (prompt.EXAMPLES, prompt.schema, prompt.messages, shown) in WAYS.items():
            g = Gateway(models=Models(), embed=embed, use=("guard", "small") if model == "small" else ("guard",), small=-1, small_sees=shown, big_sees=shown)
            g.escalate = False
            gate, t = asyncio.Semaphore(2), time.time()

            async def go(q):
                async with gate:
                    r = await g.answer(q["text"], q["customer"])
                return dict(topic=q["topic"], text=q["text"], answer=r["answer"], why=r["why"], cost=r["cost"], grade=grade(q, r["answer"], r["route"] == "person"))
            rows = out[f"{model}: {way}"] = await asyncio.gather(*map(go, qs))
            n, c = len(rows), [c for r in rows for c in r["cost"]]
            print(f"{model:5} {way:36}", *(f"{k} {sum(r['grade'] == k for r in rows) / n:.1%}" for k in ("right", "wrong", "passed on")), f"| read {sum(x['read'] for x in c) / n:.0f} wrote {sum(x['wrote'] for x in c) / n:.0f} | {(time.time() - t) / n:.2f} s each",
                  "| down", sum("down" in r["why"] for r in rows), flush=True)
    p = Path(__file__).parent / "runs/prompts.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding="utf-8")


if __name__ == "__main__":
    running = start()
    try:
        asyncio.run(main())
    finally:
        stop(running)
