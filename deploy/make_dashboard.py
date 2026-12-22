"""Writes the Grafana dashboard (deploy/k8s/dashboard.json).  python -m deploy.make_dashboard"""
import json
from pathlib import Path

ROUTES = dict(ready=("Saved reply", "#8ab8ff"), cache=("Remembered", "#5794f2"), small=("Small model", "#fade2a"), big=("Big model", "#ff9830"), person=("Person", "#e02f44"))
panels, x, y = [], 0, 0


def panel(title, kind, w, h, targets, unit="short", about="", stack=False, limits=None, **options):
    global x, y
    if x + w > 24:
        x, y = 0, y + h
    steps = [dict(color=c, value=v) for v, c in limits] if limits else [dict(color="green", value=None)]
    p = dict(id=len(panels) + 1, title=title, description=about, type=kind, gridPos=dict(x=x, y=y, w=w, h=h), datasource=dict(type="prometheus", uid="prom"),
             targets=[dict(refId=chr(65 + i), expr=e, legendFormat=n) for i, (e, n) in enumerate(targets)], options=options,
             fieldConfig=dict(defaults=dict(unit=unit, min=0, thresholds=dict(mode="absolute", steps=steps), color=dict(mode="thresholds" if kind == "stat" else "palette-classic"),
                                            custom=dict(fillOpacity=60 if stack else 5, lineWidth=0 if stack else 2, stacking=dict(mode="normal" if stack else "none"), showPoints="never") if kind == "timeseries" else {}),
                              overrides=[dict(matcher=dict(id="byName", options=n), properties=[dict(id="color", value=dict(mode="fixed", fixedColor=c))]) for n, c in ROUTES.values()] if kind == "timeseries" else []))
    panels.append(p)
    x += w


W = "[2m]"
right = lambda by="": f'sum{by}(rate(desk_check_questions_total{{result="right"}}{W})) / sum{by}(rate(desk_check_questions_total{W}))'
panel("Check questions right", "stat", 6, 5, [(right(), "")], "percentunit", "Questions with known answers, asked all the time.", limits=[(None, "red"), (.85, "orange"), (.9, "green")])
panel("Slowest 1 in 20 waits", "stat", 6, 5, [(f"histogram_quantile(0.95, sum by (le) (rate(desk_answer_seconds_bucket{W})))", "")], "s", limits=[(None, "green"), (4, "orange"), (8, "red")])
panel("Graphics card seconds per 1,000 answers", "stat", 6, 5, [(f"1000 * sum(rate(desk_gpu_seconds_total{W})) / sum(rate(desk_answers_total{W}))", "")], "s")
panel("Handed to a person", "stat", 6, 5, [(f'sum(rate(desk_answers_total{{route="person"}}{W})) / sum(rate(desk_answers_total{W}))', "")], "percentunit", limits=[(None, "green"), (.25, "orange"), (.4, "red")])
panel("Who answers", "timeseries", 12, 8, [(f'sum(rate(desk_answers_total{{route="{r}"}}{W}))', n) for r, (n, _) in ROUTES.items()], "reqps", stack=True)
panel("Quality by release", "timeseries", 12, 8, [(right(" by (hash)"), "{{hash}}")], "percentunit", "During a canary both releases show. Below 85% the new one is taken back.")
panel("Waiting time by answer", "timeseries", 12, 8, [(f'histogram_quantile(0.95, sum by (le) (rate(desk_answer_seconds_bucket{{route="{r}"}}{W})))', n) for r, (n, _) in ROUTES.items()], "s", "95th percentile")
panel("Cache", "timeseries", 12, 8, [(f"sum by (result) (rate(desk_cache_total{W}))", "{{result}}"), (f"sum(rate(desk_cache_dropped_total{W}))", "dropped by a policy change")], "reqps")
panel("Copies, and messages in work", "timeseries", 12, 8, [("count(desk_release)", "copies"), ("sum(desk_in_flight)", "messages in work"), ("sum(desk_at_model)", "of them at a model")], about="Copies are added when messages wait for the gateway, not when they wait for a model.")
panel("Work of each model", "timeseries", 12, 8, [(f"sum by (model) (rate(desk_gpu_seconds_total{W}))", "{{model}}")], "percentunit", "Share of the time each model works for the desk")
panel("Stopped by a check", "timeseries", 12, 8, [(f"sum by (where) (rate(desk_guard_total{W}))", "{{where}}"), (f"sum(rate(desk_model_errors_total{W}))", "failed model calls")], "reqps")
panel("Alerts", "alertlist", 12, 8, [], viewMode="list", stateFilter=dict(firing=True, pending=True), alertInstanceLabelFilter="", datasource="Prometheus")
d = dict(uid="support-desk", title="Support Desk", timezone="browser", refresh="5s", time={"from": "now-15m", "to": "now"}, schemaVersion=41, panels=panels, tags=["support-desk"])
Path(__file__).with_name("k8s").joinpath("dashboard.json").write_text(json.dumps(d, indent=1), encoding="utf-8")
print(len(panels), "panels")
