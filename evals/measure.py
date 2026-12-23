"""Measures the desk from the recorded answers.

python -m evals.measure tune     picks the cut-offs on the dev questions and writes desk/settings.json
python -m evals.measure test     the final numbers on the test questions, with those settings
"""
import asyncio
import itertools
import json
import random
import sys
from collections import Counter
from pathlib import Path

import numpy as np

from desk.embed import Embedder
from desk.gateway import Gateway, settings
from desk.shop import order_ids
from evals.data import questions
from evals.grade import grade
from evals.recorded import Recorded

HERE = Path(__file__).resolve().parent
ALL = ("guard", "person", "cache", "ready", "small")
SETUPS = {"big model for everything": ("guard",), "+ router": ("guard", "person", "small"), "+ saved replies": ("guard", "person", "ready"),
          "+ cache": ("guard", "cache"), "router and saved replies": ("guard", "person", "ready", "small"), "everything": ALL}


class Memo:
    """Vectors of questions seen before, so trying many settings is quick. The time it saves is added back below."""

    def __init__(self):
        self.e, self.d = Embedder(4), {}

    def __call__(self, texts):
        new = [t for t in texts if t not in self.d]
        if new:
            self.d.update(zip(new, self.e(new)))
        return np.stack([self.d[t] for t in texts])


EMBED_SECONDS = 0.008  # what one question's vector takes; measured in evals/results/live.json


def hit(q, first, r):
    """A remembered answer can be wrong for two reasons, and only the first is the cache's fault:
    'mixed up' = it was right for the question it was written for, and is wrong for this one. 'passed along' = it was wrong from the start."""
    if not r["cached"] or grade(q, r["answer"], False) != "wrong":
        return "right" if r["cached"] else None
    return "mixed up" if grade(first[r["cached"]["question"]], r["answer"], False) == "right" else "passed along"


async def run(qs, rec, embed, use, **changes):
    g = Gateway(models=rec, embed=embed, use=use, **changes)
    out, first = [], {}
    for q in qs:
        r = await g.answer(q["text"], q["customer"])
        gpu = sum(c["seconds"] for c in r["cost"])
        first.setdefault(q["text"], q)
        out.append(dict(id=q["id"], source=q["source"], kind=q["kind"], topic=q["topic"], text=q["text"], route=r["route"], answer=r["answer"], used=r["source"], why=r["why"], cached=r["cached"], easy=r.get("easy"),
                        grade=grade(q, r["answer"], r["route"] == "person"), gpu=gpu, seconds=r["seconds"] + gpu + EMBED_SECONDS,
                        hit=hit(q, first, r), tokens=sum(c["read"] + c["wrote"] for c in r["cost"]), by={c["model"]: c["seconds"] for c in r["cost"]}))
    return out


def summary(rows):
    n = len(rows)
    g = Counter(x["grade"] for x in rows)
    return dict(n=n, right=g["right"] / n, wrong=g["wrong"] / n, passed_on=g["passed on"] / n, gpu_seconds_per_1000=1000 * sum(x["gpu"] for x in rows) / n,
                p50=float(np.percentile([x["seconds"] for x in rows], 50)), p95=float(np.percentile([x["seconds"] for x in rows], 95)),
                tokens_per_1000=1000 * sum(x["tokens"] for x in rows) / n, routes={k: v / n for k, v in Counter(x["route"] for x in rows).most_common()})


def show(name, s):
    print(f"{name:28} right {s['right']:.1%} wrong {s['wrong']:.1%} passed on {s['passed_on']:.1%} | GPU {s['gpu_seconds_per_1000']:6.0f} s/1000 | p50 {s['p50']:.2f} p95 {s['p95']:.2f} | " +
          " ".join(f"{k} {v:.0%}" for k, v in s["routes"].items()), flush=True)


def interval(a, b, key, n=2000):
    """95% range of the difference between two setups, resampling the same questions."""
    x, y = np.array([key(r) for r in a], float), np.array([key(r) for r in b], float)
    r = np.random.default_rng(0)
    d = [(x[i] - y[i]).mean() for i in (r.integers(0, len(x), len(x)) for _ in range(n))]
    return [float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))]


def stream(qs, repeat, seed, n=120):
    """A day of messages. A policy question is, with this chance, one that was already asked: half the time word for word, half in other words.
    Otherwise it is about something nobody asked yet. Order questions and questions for a person are never repeats."""
    r = random.Random(seed)
    qs = r.sample(qs, len(qs))
    by = {}
    for q in qs:
        by.setdefault(q["key"], []).append(q)
    out, asked = [], []
    for q in qs:
        if len(out) == n:
            break
        if q["kind"] in ("order", "person") or order_ids(q["text"]):
            out.append(q)
            continue
        if asked and r.random() < repeat:
            old = r.choice(asked)
            other = [x for x in by[old["key"]] if x["text"] != old["text"]]
            out.append({**(r.choice(other) if other and r.random() < .5 else old), "again": True})
        elif q["key"] not in {a["key"] for a in asked}:
            out.append(q)
            asked.append(q)
    return out


LOOSE = .8  # the level with the fewest mix-ups on dev that still finds something. Not used in the desk, only measured.


async def streams(qs, rec, embed, rates=(0, .2, .4, .6), seeds=20, **changes):
    res = {}
    for rate in rates:
        row = {}
        for name, use, more in (("big model for everything", ("guard",), {}), ("cache only", ("guard", "cache"), {}), ("cache, also for other words", ("guard", "cache"), dict(same=LOOSE)),
                                ("without cache", ("guard", "person", "ready", "small"), {}), ("everything", ALL, {})):
            rows = [x for s in range(seeds) for x in await run(stream(qs, rate, s), rec, embed, use, **changes, **more)]
            hits = [x for x in rows if x["route"] == "cache"]
            sim = [x for x in hits if x["cached"]["how"] == "similar"]
            part = lambda xs, kind: sum(x["hit"] == kind for x in xs) / max(1, len(xs))
            row[name] = {**summary(rows), "hits": len(hits) / len(rows), "n_hits": len(hits), "n_similar": len(sim), "mixed_up": part(hits, "mixed up"), "passed_along": part(hits, "passed along"),
                         "similar_mixed_up": part(sim, "mixed up"), "similar_passed_along": part(sim, "passed along")}
        res[rate] = row
        print(f"-- {rate:.0%} repeats")
        for k, v in row.items():
            show(k, v)
            if v["hits"]:
                print(f"{'':28} cache hits {v['hits']:.1%}, mixed up {v['mixed_up']:.1%}, wrong from the start {v['passed_along']:.1%} | in other words: {v['n_similar']}, mixed up {v['similar_mixed_up']:.1%}")
    return res


async def tune():
    qs, rec, embed = questions("dev"), Recorded("dev"), Memo()
    base = summary(await run(qs, rec, embed, ("guard",)))
    show("big model for everything", base)
    tried = []
    for person, ready, small in itertools.product((.3, .4, .5, .6), (.3, .4, .5, .6, .7, .8), (.5, .6, .7, .75, .8, .85, .9, .95, 1.01)):
        s = summary(await run(qs, rec, embed, ("guard", "person", "ready", "small"), person=person, ready=ready, small=small))
        tried.append((dict(person=person, ready=ready, small=small), s))
    ok = [t for t in tried if t[1]["wrong"] <= base["wrong"] and t[1]["right"] >= base["right"]] or sorted(tried, key=lambda t: t[1]["wrong"])[:5]
    for t in sorted(tried, key=lambda t: (-t[1]["right"], t[1]["gpu_seconds_per_1000"]))[:5]:
        show(str(list(t[0].values())), t[1])
    best = min(ok, key=lambda t: t[1]["gpu_seconds_per_1000"])
    print(len(ok), "of", len(tried), "settings are at least as good as the big model alone. Cheapest:", best[0])
    show("chosen", best[1])
    # 1.01 switches it off: that is the answer when no level is safe. The cache then only knows the same words again.
    # the cache: as many hits as possible with at most 2% wrong ones, on streams where 40% are repeats
    pick = None
    for same in (.5, .6, .7, .8, .85, .9, .93, .96, .98):
        rows = [x for s in range(12) for x in await run(stream(qs, .4, s), rec, embed, ("guard", "cache"), **{**best[0], "same": same})]
        sim = [x for x in rows if x["cached"] and x["cached"]["how"] == "similar"]
        bad = sum(x["hit"] == "mixed up" for x in sim) / max(1, len(sim))
        old = sum(x["hit"] == "passed along" for x in sim) / max(1, len(sim))
        print(f"same {same}: {len(sim) / len(rows):.1%} similar hits ({len(sim)}), {bad:.1%} mixed up, {old:.1%} wrong from the start")
        if bad > .02:
            print("     ", list({(x["cached"]["question"], x["text"]) for x in sim if x["hit"] == "mixed up"})[:8])
        if pick is None and bad <= .02:
            pick = same
    out = {**settings(), **best[0], "same": 1.01 if pick in (None, .98) else pick}
    (HERE.parent / "desk/settings.json").write_text(json.dumps(out), encoding="utf-8")
    print(out)


async def test():
    qs, rec, embed = questions("test"), Recorded("test"), Memo()
    res, rows = {}, {}
    for name, use in SETUPS.items():
        rows[name] = await run(qs, rec, embed, use)
        res[name] = summary(rows[name])
        show(name, res[name])
    a, b = rows["everything"], rows["big model for everything"]
    res["difference in right answers, 95% range"] = interval(a, b, lambda r: r["grade"] == "right")
    res["difference in wrong answers, 95% range"] = interval(a, b, lambda r: r["grade"] == "wrong")
    print("everything minus big, right:", res["difference in right answers, 95% range"], "wrong:", res["difference in wrong answers, 95% range"])
    for part in ("source", "kind"):
        for v in sorted({r[part] for r in a}):
            x, y = summary([r for r in a if r[part] == v]), summary([r for r in b if r[part] == v])
            res[f"{part}: {v}"] = dict(everything=x, big=y)
            print(f"  {part} {v:8} n {x['n']:3} right {x['right']:.1%} (big {y['right']:.1%}) wrong {x['wrong']:.1%} (big {y['wrong']:.1%})")
    res["streams"] = await streams(qs, rec, embed)
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results/test.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    (HERE / "runs/test-rows.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(dict(tune=tune, test=test)[sys.argv[1]]())
