"""Answers that can be given again.

Exact: the same words. Semantic: other words, same question, decided by a trained check and not by vector distance alone.
Only answers built from policies alone get in. Anything that touched an order never does.
Every entry remembers the version of each policy the model was shown, so changing a policy drops exactly the answers it could affect.
"""
import json
import re
import threading
import time
import uuid

import numpy as np

from desk.router import numbers


def plain(text):
    return re.sub(r"[^\w€%]+", " ", text.lower()).strip()


class Cache:
    def __init__(self, router, limit=5000):
        self.router, self.limit, self.lock = router, limit, threading.RLock()
        self.clear()

    def clear(self):
        self.entries, self.exact, self.vectors = {}, {}, {}

    def fresh(self, e, versions):
        return all(versions.get(id) == v for id, v in e["policies"].items())

    def find(self, q, versions, same):
        """Returns (entry, 'exact' or 'similar', how sure)."""
        with self.lock:
            e = self.entries.get(self.exact.get(plain(q["text"])))
            if e and self.fresh(e, versions):
                return e, "exact", 1.0
            if same is None or not self.entries:
                return None, None, 0.0
            ids = list(self.vectors)
            cos = np.stack([self.vectors[i] for i in ids]) @ q["vector"]
            best, sure = None, 0.0
            for i in np.argsort(-cos)[:5]:
                e = self.entries[ids[i]]
                if cos[i] > .6 and numbers(e["text"]) == numbers(q["text"]) and self.fresh(e, versions):
                    s = self.router.same(q, e)
                    if s > sure:
                        best, sure = e, s
            return (best, "similar", sure) if sure >= same else (None, None, sure)

    def entry(self, q, result, versions):
        return dict(id=uuid.uuid4().hex[:12], text=q["text"], vector=q["vector"], p=q["p"], answer=result["answer"], source=result["source"], made_by=result["route"],
                    policies={i: versions[i] for i in result["shown"]}, at=time.time())

    def put(self, e):
        with self.lock:
            if len(self.entries) >= self.limit:
                self.drop([next(iter(self.entries))])
            self.entries[e["id"]] = e
            self.exact[plain(e["text"])] = e["id"]
            self.vectors[e["id"]] = e["vector"]

    def drop(self, ids):
        with self.lock:
            for id in ids:
                e = self.entries.pop(id, None)
                self.vectors.pop(id, None)
                if e and self.exact.get(plain(e["text"])) == id:
                    del self.exact[plain(e["text"])]

    def drop_stale(self, versions):
        with self.lock:
            gone = [i for i, e in self.entries.items() if not self.fresh(e, versions)]
            self.drop(gone)
        return len(gone)


def pack(e):
    return json.dumps({**e, "vector": [round(float(x), 5) for x in e["vector"]], "p": [round(float(x), 5) for x in e["p"]]})


def unpack(s):
    e = json.loads(s)
    return {**e, "vector": np.array(e["vector"], np.float32), "p": np.array(e["p"], np.float32)}
