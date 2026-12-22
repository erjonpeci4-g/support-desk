"""Prints a few answers of one model, to read them by eye.  python -m evals.look small 25"""
import asyncio, random, sys
from desk.gateway import Gateway
from desk.models import start, stop
from evals.data import questions
from evals.grade import grade

async def main(model, n):
    g = Gateway(use=("small",) if model == "small" else (), small=-1); g.escalate = False
    for q in random.Random(2).sample(questions("dev"), n):
        r = await g.answer(q["text"], q["customer"])
        print(f"{grade(q, r['answer'], r['route']=='person'):9} {r['seconds']:.2f}s {[(c['read'],c['wrote'],c['seconds']) for c in r['cost']]} [{q['topic']}] {q['text']}\n      -> {r['answer']} {r['source']} | {r['why']} | want {q['must']} {q['yes']} {q['person']}")

if __name__ == "__main__":
    s = start([sys.argv[1]])
    try: asyncio.run(main(sys.argv[1], int(sys.argv[2])))
    finally: stop(s)
