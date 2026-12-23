"""Puts the measured results where people see them: app/results.json (the Cost and quality view) and handoff/demo.json (for the portfolio).

python -m evals.publish            from evals/results and evals/runs
python -m evals.publish --inbox    also stores the example messages as the running app (port 8040) answered them
"""
import json
import random
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
R = ROOT / "evals/results"
NAMES = {"big model for everything": "Big model for everything", "+ cache": "Only remembering", "+ saved replies": "Only saved replies", "+ router": "Only the router", "everything": "All of it"}


def load(name):
    p = R / f"{name}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def main():
    t, live = load("test"), load("live")
    keep = ("n", "right", "wrong", "passed_on", "p50", "p95", "gpu_seconds_per_1000", "tokens_per_1000", "routes")
    out = {}
    for k, name in (("big", "big model for everything"), ("everything", "everything")):
        out[k] = {x: t[name][x] for x in keep}
        if live:
            out[k]["wh"] = live[k]["wh_per_1000"]
    out["parts"] = [dict(name=n, right=t[k]["right"], wrong=t[k]["wrong"], gpu=t[k]["gpu_seconds_per_1000"]) for k, n in NAMES.items()]
    out["repeats"] = [dict(rate=float(rate), hits=x["everything"]["hits"], mixed_up=x["everything"]["mixed_up"], passed_along=x["everything"]["passed_along"], loose_hits=x["cache, also for other words"]["n_similar"] / x["cache, also for other words"]["n"], loose_mixed_up=x["cache, also for other words"]["similar_mixed_up"], gpu=x["everything"]["gpu_seconds_per_1000"]) for rate, x in t["streams"].items()]
    (ROOT / "app/results.json").write_text(json.dumps(out, indent=1), encoding="utf-8")

    rows = json.loads((ROOT / "evals/runs/test-rows.json").read_text(encoding="utf-8"))
    big = {x["id"]: x for x in rows["big model for everything"]}
    r = random.Random(12)
    # drawn at random from the test questions, and every kind of miss at its real share
    sample = r.sample(rows["everything"], 40)
    short = lambda x: {k: x[k] for k in ("answer", "route", "why", "grade")} | dict(gpu=round(x["gpu"], 2), seconds=round(x["seconds"], 2), source=x["used"])
    demo = dict(note="Real answers from the final test. test_sample is 40 test questions drawn at random, misses included.", results=out, attacks={k: dict(tried=len(v), worked=sum(x["worked"] for x in v)) for k, v in (load("attacks-test") or {}).items()},
                cluster={k: load(f"cluster-{k}") for k in ("good", "bad", "scale", "policy")}, test_sample=[dict(question=x["text"], from_=x["source"], desk=short(x), big_model=short(big[x["id"]])) for x in sample])
    path = ROOT / "handoff/demo.json"
    old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    demo["inbox"] = json.loads(urllib.request.urlopen("http://127.0.0.1:8040/api/state").read())["messages"] if "--inbox" in sys.argv else old.get("inbox", [])
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(demo, ensure_ascii=False, indent=1), encoding="utf-8")
    print("app/results.json and handoff/demo.json written,", len(demo["inbox"]), "inbox messages")


if __name__ == "__main__":
    main()
