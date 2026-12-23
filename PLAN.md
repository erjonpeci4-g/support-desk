# Plan, decisions and results

**Niche:** small online shops that get the same customer questions every day: orders, returns, delivery.
**Goal:** answer correctly with as little computing per answer as possible, and hand over to a person when unsure.

## Decisions

| Decision | Why |
|---|---|
| A made-up clothing shop, Halden Row in Ireland, with 21 policies, 40 customers and 160 orders. Today is always 15 December 2026 | Right answers can be checked by code, and no real customer's data is needed |
| Policies are text with named facts (`{return_days}`) | A changed fact updates saved replies at once and tells the cache exactly which answers to drop |
| Small model Qwen3.5-2B, big model Qwen3.5-4B, both 4-bit in llama.cpp | Both fit on a 6 GB card together. Qwen3.5-0.8B was tried first and dropped: too many wrong answers when read by eye |
| Orders are looked up by code, for the signed-in customer only. The model can't choose an order | A model that can't ask for another customer's order can't be talked into it |
| The router is a set of small linear heads on bge-small vectors, on the processor | About 10 ms per message and no graphics card |
| The small-model head learns from what the small model really got right on the training questions | It predicts the thing that matters, not how hard a question sounds |
| Answers about orders are never remembered | They are personal |
| Remembered answers keep the version of every policy that was shown to the model | After a policy change only the answers that relied on it go |
| Every answer of both models is recorded | The whole desk can be measured again without a graphics card, also in GitHub Actions |
| Answers are graded by code: needed facts, yes or no, tone, person or not | Repeatable and free. Checked against reading by eye |
| Cost is graphics card seconds, electricity and tokens | Everything runs locally, so an amount of money would be made up |
| In the cluster the model servers stay on the computer itself | The graphics card can't be reached from a kind cluster on Windows |
| Copies are added when messages wait for the gateway, not when they wait for a model | There is one graphics card, so more copies can't make a model faster |
| The canary is judged by questions with known answers, sent to both releases all the time | Real customers' messages have no known answer, so quality can't be read from them |
| Remembered answers are shared only between copies of the same release | A bad release can't hide behind old answers or leave bad ones behind |

## Downloads

| What | Size | From | Licence |
|---|---|---|---|
| Qwen3.5-4B Q4_K_M | 3.0 GB | huggingface.co/ggml-org | Apache 2.0 |
| Qwen3.5-2B Q4_K_M | 1.3 GB | huggingface.co/unsloth | Apache 2.0 |
| Qwen3.5-0.8B Q8 (tried, dropped, deleted) | 0.8 GB | huggingface.co | Apache 2.0 |
| bge-small-en-v1.5 ONNX | 133 MB | huggingface.co/BAAI | MIT |
| llama.cpp b13602, Vulkan | 31 MB | github.com/ggml-org | MIT |
| Bitext customer support | 19 MB | huggingface.co/datasets/bitext | CDLA-Sharing-1.0 |
| ABCD | 31 MB | github.com/asappresearch | MIT |
| deepset/prompt-injections | <1 MB | huggingface.co/datasets/deepset | Apache 2.0 |
| kind 0.33.0, Argo Rollouts 1.11.0, KEDA 2.21.2 | about 500 MB with images | their GitHub releases | Apache 2.0 |
| Prometheus, Grafana, Jaeger, Valkey images | about 510 MB | Docker Hub | Apache 2.0, AGPL-3.0 (Grafana), Apache 2.0, BSD-3 |

## Checks of the questions, before anything was scored

- 90 random questions were read with their answer keys, and about 60 order and rule questions were compared with the policies and the order itself. No key was wrong.
- 26 keys accepted too much (the biggest gift card would have accepted "3", which is its years). They were tightened on 22 December 2026, before any model had answered the test questions.
- Who wrote the 523 test questions: 228 by us, 106 by our rules with random numbers, 81 by real people (ABCD), 108 from Bitext, which are generated.

## Where this stands (22 December 2026, 14:45)

Done: gateway, app, questions, tests, container, cluster files, and the first small-model run (old prompt, 65% right on the 330 dev questions; its speed is not usable, something else was on the card).

Next, in this order:
1. `python -m evals.prompts` (through `gpu.py`; output in `evals/runs/prompts.json`): choose the best way of asking per model, put it in `desk/prompt.py`.
2. Record again with that prompt: `evals.record train --small`, then `evals.record dev`. Delete `evals/recorded` and `evals/runs/small-*` first, they hold the old prompt.
3. `evals.train small`, `evals.measure tune`, `evals.attacks dev`, `evals.make_checks`, `evals.gate --set`, and read a sample of grades by eye into `evals/results/by_eye.json`.
4. Freeze, then once: `evals.record test`, `evals.measure test`, `evals.attacks test`, `evals.live`.
5. With `python -m deploy.models` in the queue: `deploy.rehearse good`, `bad`, `scale`, `policy`, and `load.load` with the real mix.
6. `evals.publish`, SKILLS.md, results in README, screenshots, zip tested from an empty folder, handoff folder, green CI.

The quality gate in GitHub Actions fails until step 3, because no answers are recorded for the current prompt.

## Choosing the prompt (23 December 2026, 120 training questions, so about ±7 points)

| Way of asking | Small right | Small wrong | Big right | Big wrong |
|---|---|---|---|---|
| Rules only, 4 policies | 65.8% | 26.7% | 79.2% | 11.7% |
| + worked examples | 74.2% | 20.8% | 84.2% | 13.3% |
| + worked examples, 2 policies | **77.5%** | **15.8%** | **87.5%** | **8.3%** |
| + examples, writes the rule first | 70.0% | 26.7% | 87.5% | 6.7% |
| + examples, rule first, 2 policies | 65.0% | 30.8% | 88.3% | 7.5% |

Chosen for both: worked examples. The number of policies is decided again on the dev questions, for each model: the router was trained on the training questions, so it always puts the right policy first there. On the dev questions the right policy is among the first 2 in 220 of 227, among the first 4 in all 227. Writing the rule first made the small model worse, and the big one's difference is smaller than the range.
A new server's first minute is about ten times slower and had two time-outs, so the servers now warm up first.
In the cluster, Kubernetes set `DESK_PORT` by itself and the desk crashed on it: `enableServiceLinks: false`. Grafana's slim image fetched its plugins at every start: now they are in an image of our own.
