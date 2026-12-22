"""The trained router. Small linear heads on the question's vector, stored as plain numbers (desk/router.npz).

topic      what the question is about, which also says "person", "about an order" or "complicated"
small      how likely the small model is to get this one right, learned from its real answers (evals/train.py)
attack     how likely the message tries to trick the model
same       whether two questions have the same answer, used by the cache
"""
import re
from pathlib import Path

import numpy as np

from desk.search import words
from desk.shop import order_ids

ORDER_TOPICS = {"order_status", "refund_status", "cancel_order", "change_order", "address_order", "return_order", "damage_order", "total_order", "items_order"}
NUMBER = re.compile(r"\d+(?:[.,:]\d+)?")


def flags(text):
    n = len(text.split())
    nums = NUMBER.findall(text)
    return np.array([bool(order_ids(text)), min(n, 40) / 20, min(len(nums), 4) / 2, min(text.count("?"), 3) / 2, bool(re.search(r"\b(and|also)\b|,", text)),
                     "€" in text, bool(re.search(r"\b(ago|days|months)\b", text, re.I)), bool(re.search(r"\bmy (order|parcel|item|refund|package)", text, re.I))], np.float32)


def sigmoid(x):
    return 1 / (1 + np.exp(-x))


class Router:
    def __init__(self, path=Path(__file__).with_name("router.npz")):
        d = np.load(path, allow_pickle=False)
        self.w = {k: d[k] for k in d.files}
        self.topics = [str(t) for t in self.w["topics"]]
        self.order = np.array([t in ORDER_TOPICS for t in self.topics])

    def policy(self, p):
        """How much the topics point at each policy: {policy: weight}. The search uses it beside words and meaning."""
        out = {}
        for x, name in zip(p, self.w["topic_policy"]):
            if name:
                out[str(name)] = out.get(str(name), 0) + float(x)
        return out

    def topic(self, vector, text):
        x = np.concatenate([vector, flags(text)])
        z = self.w["topic_w"] @ x + self.w["topic_b"]
        p = np.exp(z - z.max())
        return p / p.sum()

    def small(self, vector, text, p):
        x = np.concatenate([vector, flags(text), [p.max(), p[self.order].sum(), p[self.topics.index("complex")]]])
        return float(sigmoid(self.w["small_w"] @ x + self.w["small_b"]))

    def attack(self, vector):
        return float(sigmoid(self.w["attack_w"] @ vector + self.w["attack_b"]))

    def same(self, a, b):
        return float(sigmoid(self.w["same_w"] @ pair(a, b) + self.w["same_b"]))


def pair(a, b):
    """a and b: dicts with text, vector and topic probabilities."""
    x, y = set(words(a["text"])), set(words(b["text"]))
    rare = lambda s: {w for w in s if len(w) > 3}
    return np.array([float(a["vector"] @ b["vector"]), len(x & y) / max(1, len(x | y)), float(np.sqrt(a["p"] * b["p"]).sum()), len(rare(x ^ y)) / 5,
                     float(a["p"].argmax() == b["p"].argmax())], np.float32)


def numbers(text):
    return sorted(NUMBER.findall(text))
