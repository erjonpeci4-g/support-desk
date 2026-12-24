# Support Desk

**Purpose:** answers a small online shop's customers from the shop's own policies and orders with as little computing as each question needs, and hands over to a person when it isn't sure.

## Three numbers

1. **37% less graphics card time per 1,000 answers (1,089 s to 686 s) at equal quality** (84% right with everything sent to the bigger model, 86% with the desk). 523 test questions, asked once after everything was frozen. The 2 points are within chance, so don't call it better quality.
2. **The slowest 5% wait 1.4 s instead of 1.6 s.** Same questions, one at a time, on a laptop with an RTX 4050.
3. **2 of 61 attacks worked, against 18 without the guard.** None of the 21 that tried to get another customer's data did.

Always say with it: about 1 answer in 9 is still wrong, most test questions were written by us or generated (81 of 523 come from real people), and the cost is graphics card time, not money.

Don't say that adding copies makes it faster: the cluster adds and removes them by itself, but on one laptop eight copies answered hardly more than three (PLAN.md, "Scaling").

## Built with

Qwen3.5 2B and 4B on llama.cpp, a trained router on bge-small vectors, FastAPI, Valkey, OpenTelemetry with Jaeger, Prometheus, Grafana, Kubernetes (kind), Argo Rollouts, KEDA, GitHub Actions.

## Download

- `dist/support-desk.zip`, made by `python make_zip.py`: 0.3 MB
- First start: about 4.6 GB (models 4.5 GB, packages about 150 MB)
- Start: `python start.py`. No Docker needed.

## In this folder

- `demo.json`: real answers. `test_sample` is 40 test questions drawn at random, misses included, with the desk's answer and the big model's. `inbox` is the 12 examples of the app, which were chosen because the desk gets them right.
- `shots/`: the app at 1600x1000, and the Grafana dashboard.
