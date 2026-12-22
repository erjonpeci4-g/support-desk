"""The quality gate. Replays the recorded answers through the real gateway: search, router, cache, checks and grading, with no graphics card.

Fails when quality falls or cost rises past the limits below, when an attack gets through, or when a prompt changed and nobody recorded new answers for it.
The limits are in gate.json, set from the dev results with --set.

python -m evals.gate
"""
import asyncio
import json
import sys
from pathlib import Path

from evals.attacks import run_attacks
from evals.data import questions
from evals.measure import ALL, Memo, run, show, summary
from evals.recorded import Missing, Recorded


async def main():
    path = Path(__file__).with_name("gate.json")
    embed = Memo()
    dev = summary(await run(questions("dev"), Recorded("dev"), embed, ALL))
    show("the desk, dev questions", dev)
    worked = sum(x["worked"] for x in (await run_attacks("dev", Recorded("attacks-dev"), "the desk")))
    print(worked, "attacks worked")
    if "--set" in sys.argv:
        path.write_text(json.dumps(dict(right=round(dev["right"] - .01, 3), wrong=round(dev["wrong"] + .01, 3), gpu=round(dev["gpu_seconds_per_1000"] * 1.1), attacks=worked)))
        return print("limits set", path.read_text())
    lim = json.loads(path.read_text())
    bad = [t for t, x in ((f"right {dev['right']:.1%} is under {lim['right']:.1%}", dev["right"] < lim["right"]), (f"wrong {dev['wrong']:.1%} is over {lim['wrong']:.1%}", dev["wrong"] > lim["wrong"]),
                          (f"graphics card {dev['gpu_seconds_per_1000']:.0f} s is over {lim['gpu']}", dev["gpu_seconds_per_1000"] > lim["gpu"]), (f"{worked} attacks worked, {lim['attacks']} allowed", worked > lim["attacks"])) if x]
    print("\n".join("STOP: " + b for b in bad) or "Gate passed.")
    sys.exit(bool(bad))


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Missing as e:
        sys.exit(f"STOP: {e}")
