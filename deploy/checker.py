"""Asks questions with known answers, one after the other, to every address given. The answers are graded and counted by the desk itself.

python -m deploy.checker http://desk-stable http://desk-canary
"""
import json
import random
import sys
import time
import urllib.request
from pathlib import Path

CHECKS = json.loads((Path(__file__).resolve().parent.parent / "questions/checks.json").read_text(encoding="utf-8"))


def ask(url, q):
    r = urllib.request.Request(url + "/api/check", json.dumps(q).encode(), {"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=60).read())


if __name__ == "__main__":
    while CHECKS:
        for q in random.sample(CHECKS, len(CHECKS)):
            for url in sys.argv[1:]:
                try:
                    r = ask(url, q)
                    print(url.split("-")[-1], r["version"], r["route"], r["grade"], flush=True)
                except OSError as e:
                    print(url, e, flush=True)
            time.sleep(.5)
