"""Finds the policies a question is about: the router's topics first, then word match (BM25) and meaning (vectors), joined by rank."""
import math
import re
from collections import Counter

import numpy as np

STOP = set("a an the is are was were be do does did i my me we you your our it its this that to of in on for and or with can could would will if how what when where which have has had from at by not no so but as please help need want".split())


def words(t):
    return [re.sub(r"(ing|ed|es|s)$", "", w) or w for w in re.findall(r"[a-z]+|\d+", t.lower()) if w not in STOP]


class Search:
    def __init__(self, embed):
        self.embed, self.key, self.known = embed, None, {}

    def index(self, policies):
        key = tuple(p["version"] for p in policies)
        if key == self.key:
            return
        # each sentence is looked up on its own, then counts for its policy
        self.ids = [p["id"] for p in policies]
        self.owner, texts = [], []
        for n, p in enumerate(policies):
            for s in re.split(r"(?<=[.:]) (?=[A-Z])", p["text"]):
                self.owner.append(n)
                texts.append(f"{p['title']}: {s}")
        new = [t for t in texts if t not in self.known]  # after a policy change only the changed sentences
        self.known.update(zip(new, self.embed(new)) if new else ())
        self.owner, self.vec = np.array(self.owner), np.array([self.known[t] for t in texts])
        self.docs = [Counter(words(p["title"] + " " + p["text"])) for p in policies]
        self.length = [sum(d.values()) for d in self.docs]
        seen = Counter(w for d in self.docs for w in d)
        self.idf = {w: math.log(1 + (len(self.docs) - n + .5) / (n + .5)) for w, n in seen.items()}
        self.key = key

    def __call__(self, text, vector, policies, k=4, hint=None):
        self.index(policies)
        mean = sum(self.length) / len(self.length)
        bm = np.array([sum(self.idf.get(w, 0) * d[w] * 2.2 / (d[w] + 1.2 * (.25 + .75 * n / mean)) for w in set(words(text)) if d[w]) for d, n in zip(self.docs, self.length)])
        cos = self.vec @ vector
        by = np.array([cos[self.owner == n].max() for n in range(len(self.docs))])
        rank = lambda x: np.argsort(np.argsort(-x))
        score = 1 / (10 + rank(by)) + .5 / (10 + rank(bm)) * (bm > 0)
        if hint:
            h = np.array([hint.get(id, 0) for id in self.ids])
            score = score + 1.5 / (10 + rank(h)) * (h > .02) + .1 * h
        return [self.ids[i] for i in np.argsort(-score)[:k]]
