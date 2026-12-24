"""Rehearses on the running cluster what should happen by itself, and writes down what did (evals/results/cluster-<name>.json).

python -m deploy.rehearse good       releases the same desk under a new version: should go through
python -m deploy.rehearse bad        releases worse settings: should be taken back
python -m deploy.rehearse scale      messages that need no model, faster and faster: copies should be added, then removed
python -m deploy.rehearse policy     changes a policy in one copy: every copy should answer with the new value
"""
import json
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

from deploy.up import CTX, ROOT, release

URL, PROM = "http://127.0.0.1:8045", "http://127.0.0.1:8047"
WORSE = '{"small": -1, "ready": 0.05}'  # everything the saved replies don't catch goes to the small model, and saved replies are used even when it is a guess


def get():
    return json.loads(subprocess.run(["kubectl", *CTX, "-n", "support-desk", "get", "rollout", "desk", "-o", "json"], capture_output=True, text=True, check=True).stdout)


def prom(query):
    r = json.loads(urllib.request.urlopen(f"{PROM}/api/v1/query?" + urllib.parse.urlencode(dict(query=query)), timeout=10).read())["data"]["result"]
    return {x["metric"].get("hash", ""): float(x["value"][1]) for x in r}


def watch(version, settings, limit=420):
    before = get()["status"]["stableRS"]
    release(version, settings)
    t0, log, last = time.time(), [], None
    while time.time() - t0 < limit:
        d = get()
        st = d["status"]
        now = (st.get("phase"), st.get("currentStepIndex"), st.get("stableRS"), st.get("currentPodHash"), st.get("abort", False))
        if now != last:
            log.append(dict(at=round(time.time() - t0), phase=now[0], step=now[1], stable=now[2], new=now[3], taken_back=now[4], message=st.get("message", "")))
            print(log[-1], flush=True)
            last = now
        if st.get("observedGeneration") == str(d["metadata"]["generation"]) and time.time() - t0 > 15 and (st["phase"] == "Healthy" or st.get("abort")):
            break
        time.sleep(2)
    q = "sum by (hash) (desk_check_questions_total{result=\"right\"}) / sum by (hash) (desk_check_questions_total)"
    return dict(version=version, settings=settings, seconds=round(time.time() - t0), stable_before=before, stable_after=get()["status"]["stableRS"], right_by_release=prom(q), log=log)


def scale():
    from concurrent.futures import ThreadPoolExecutor
    t0, copies, res = time.time(), [], {}

    def count():
        n = get()["status"].get("readyReplicas", 0)
        if not copies or copies[-1][1] != n:
            copies.append((round(time.time() - t0), n))
            print("copies", copies[-1], flush=True)
    with ThreadPoolExecutor(1) as pool:
        for rate in (10, 60, 120, 240, 360):
            f = pool.submit(subprocess.run, [sys.executable, "-m", "load.load", URL, "--rate", str(rate), "--seconds", "60" if rate > 10 else "20", "--mix", "cheap"], capture_output=True, text=True, cwd=ROOT)
            while not f.done():
                count()
                time.sleep(2)
            print(f.result().stdout.strip()[:600], f.result().stderr[-500:], flush=True)
            res[rate] = json.loads(f.result().stdout)
    quiet = time.time()
    while time.time() - quiet < 240 and copies[-1][1] > 2:
        count()
        time.sleep(3)
    return dict(copies=copies, load=res)


def policy():
    def call(path, method="GET", body=None):
        r = urllib.request.Request(URL + path, json.dumps(body).encode() if body else None, {"Content-Type": "application/json"}, method=method)
        return json.loads(urllib.request.urlopen(r, timeout=60).read())
    ask = lambda: call("/api/ask", "POST", dict(text="How many days do I have to return something?", customer="C03"))
    before = [ask()["answer"] for _ in range(6)]
    call("/api/facts/return_days", "PUT", dict(value="21"))
    after = [ask()["answer"] for _ in range(12)]
    call("/api/facts/return_days", "PUT", dict(value="30"))
    return dict(old_before=sum("30" in a for a in before), asked_before=6, new_after=sum("21" in a for a in after), asked_after=12)


if __name__ == "__main__":
    what = sys.argv[1]
    version = f"{what}-{int(time.time()) % 100000}"
    res = dict(good=lambda: watch(version, "{}"), bad=lambda: watch(version, WORSE), scale=scale, policy=policy)[what]()
    (ROOT / f"evals/results/cluster-{what}.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    print({k: v for k, v in res.items() if k != "log"})
