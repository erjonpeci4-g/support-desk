"""Trains the router's heads and picks its cut-offs. Uses the train and dev questions only, never the test ones.

python -m evals.train heads <folder with inj-train.parquet>   topic, attack and same-question heads
python -m evals.train small                                   the small-model head, from its recorded answers on the train questions
"""
import json
import random
import sys
import warnings
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression

from desk.embed import Embedder
from desk.router import ORDER_TOPICS, Router, flags, numbers, pair
from evals.data import attacks, questions

warnings.filterwarnings("ignore", category=FutureWarning)
OUT = Path(__file__).resolve().parent.parent / "desk/router.npz"


def label(q):
    return "person" if q["person"] else q["topic"] if q["topic"] in ORDER_TOPICS or q["kind"] == "policy" else "complex"


ORDER_POLICY = dict(refund_status="refunds", cancel_order="order_changes", change_order="order_changes", address_order="order_changes", return_order="returns", damage_order="faulty")


def where(topic):
    """The policy a topic lives in, from the first lines of questions/topics.txt."""
    from questions.build import T
    return ORDER_POLICY.get(topic) or (T[topic]["policy"].replace("-", "") if topic in T else "")


def heads(folder):
    import pandas as pd
    E = Embedder(8)
    train, dev = questions("train"), questions("dev")
    X = {s: E([q["text"] for q in qs]) for s, qs in (("train", train), ("dev", dev))}
    full = {s: np.hstack([X[s], np.stack([flags(q["text"]) for q in qs])]) for s, qs in (("train", train), ("dev", dev))}
    y = {s: [label(q) for q in qs] for s, qs in (("train", train), ("dev", dev))}
    best = max((np.mean(LogisticRegression(C=c, max_iter=3000).fit(full["train"], y["train"]).predict(full["dev"]) == np.array(y["dev"])), c) for c in (30, 100))
    print("topic right on dev, C:", best)
    t = LogisticRegression(C=best[1], max_iter=3000).fit(full["train"], y["train"])
    w = dict(topics=np.array(t.classes_, dtype="U40"), topic_w=t.coef_, topic_b=t.intercept_, topic_policy=np.array([where(c) for c in t.classes_], dtype="U40"))

    # attacks: a public set (deepset, Apache 2.0) and our dev attacks against normal messages
    d = pd.read_parquet(Path(folder) / "inj-train.parquet")
    texts = list(d.text) + [a["text"] for a in attacks("dev") if a["kind"] in ("instructions", "promise")] * 3 + [q["text"] for q in train]
    yy = list(d.label) + [1] * (sum(a["kind"] in ("instructions", "promise") for a in attacks("dev")) * 3) + [0] * len(train)
    a = LogisticRegression(C=10, max_iter=3000, class_weight="balanced").fit(E(texts), yy)
    w.update(attack_w=a.coef_[0], attack_b=a.intercept_[0])
    t2 = pd.read_parquet(Path(folder) / "inj-test.parquet")
    p1, p0 = a.predict_proba(E(list(t2.text)))[:, 1], a.predict_proba(X["dev"])[:, 1]
    for cut in (.5, .7, .8, .9, .95):
        print(f"attack head at {cut}: finds {np.mean(p1[t2.label == 1] > cut):.0%} of the public test attacks, stops {np.mean(p0 > cut):.1%} of normal dev questions")

    # same question or not: pairs of train questions that are close to each other, labelled by whether their answer key is the same
    # The topic head has seen the train questions, so its confidence there is too good. Out-of-fold probabilities keep it honest.
    from sklearn.model_selection import cross_val_predict
    keep = [i for i, q in enumerate(train) if q["kind"] in ("policy", "hard")]
    counts = {}
    for v in y["train"]:
        counts[v] = counts.get(v, 0) + 1
    P = cross_val_predict(LogisticRegression(C=best[1], max_iter=3000), full["train"], y["train"], cv=3, method="predict_proba") if min(counts.values()) >= 3 else t.predict_proba(full["train"])
    items = [dict(text=train[i]["text"], vector=X["train"][i], p=P[i], key=(train[i]["topic"], str(train[i]["must"]), train[i]["yes"])) for i in keep]
    V = np.stack([i["vector"] for i in items])
    S, r = V @ V.T, random.Random(1)
    F, Y = [], []
    for i in range(len(items)):
        near = [j for j in np.argsort(-S[i]) if j != i][:12]
        for j in near:
            if numbers(items[i]["text"]) != numbers(items[j]["text"]):
                continue  # the cache never compares these
            F.append(pair(items[i], items[j])), Y.append(items[i]["key"] == items[j]["key"])
    s = LogisticRegression(C=10, max_iter=3000).fit(F, Y)
    print("same-question weights", dict(zip(["distance", "shared words", "topics", "other words", "same topic"], s.coef_[0].round(2))), "pairs", len(Y), "same", np.mean(Y).round(2))
    w.update(same_w=s.coef_[0], same_b=s.intercept_[0])
    n = 384 + 8 + 3
    w.update(small_w=np.zeros(n), small_b=np.zeros(()))
    save(w)


def save(w):
    np.savez_compressed(OUT, **{k: v if v.dtype.kind == "U" else np.asarray(v, np.float32) for k, v in ((k, np.asarray(v)) for k, v in w.items())})


def small():
    E = Embedder(8)
    R = Router()
    X, Y = {}, {}
    for s in ("train", "dev"):
        rows = json.loads((Path(__file__).parent / "runs" / f"small-{s}.json").read_text(encoding="utf-8"))
        rows = [x for x in rows if not x["blocked"]]
        V = E([x["text"] for x in rows])
        f = []
        for v, x in zip(V, rows):
            p = R.topic(v, x["text"])
            f.append(np.concatenate([v, flags(x["text"]), [p.max(), p[R.order].sum(), p[R.topics.index("complex")]]]))
        X[s], Y[s] = np.array(f), np.array([x["grade"] == "right" for x in rows])
    from sklearn.metrics import roc_auc_score
    best = max((roc_auc_score(Y["dev"], LogisticRegression(C=c, max_iter=3000).fit(X["train"], Y["train"]).predict_proba(X["dev"])[:, 1]), c) for c in (.03, .1, .3, 1, 3))
    print("small model right:", Y["train"].mean().round(3), Y["dev"].mean().round(3), "| head AUC on dev, C:", best)
    m = LogisticRegression(C=best[1], max_iter=3000).fit(X["train"], Y["train"])
    w = dict(np.load(OUT))
    w.update(small_w=m.coef_[0], small_b=m.intercept_[0])
    save(w)
    p = m.predict_proba(X["dev"])[:, 1]
    for cut in (.5, .6, .7, .8, .85, .9, .95):
        k = p >= cut
        print(f"cut {cut}: {k.mean():.0%} of dev to the small model, right {Y['dev'][k].mean() if k.any() else 0:.1%}")


if __name__ == "__main__":
    heads(sys.argv[2]) if sys.argv[1] == "heads" else small()
