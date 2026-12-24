# What is inside, and what each part is worth

All answer numbers come from 523 test questions that were asked once, after every setting was frozen. "GPU s" is seconds of graphics card time per 1,000 answers.

| Skill | Where | Measured effect |
|---|---|---|
| **Saved replies chosen by a trained classifier** | [desk/router.py](desk/router.py), [shop/saved_replies.json](shop/saved_replies.json) | The part that helps most. Alone: 1089 → 759 GPU s (-30%), right 83.6% → 85.9% |
| **Router between two models**, learned from the small model's own mistakes | [desk/router.py](desk/router.py), [evals/train.py](evals/train.py) | Alone: 1089 → 952 GPU s (-13%), right stays 83.6%. Modest: it separates good from bad small answers only fairly well (AUC 0.70 on the dev questions) |
| **Both together** | [desk/gateway.py](desk/gateway.py) | 1089 → 686 GPU s (-37%), slowest 5% from 1.60 s to 1.39 s, right 83.6% → 85.7% |
| **Exact cache with policy versions** | [desk/cache.py](desk/cache.py) | Nothing without repeats. With 20%, 40% and 60% repeated questions: another 14%, 24% and 35% less GPU time. 0 answers meant for another question. Its weak side: a wrong answer is repeated too, 13% to 20% of the hits were wrong from the start |
| **Search over the policies** (vectors and words together) | [desk/search.py](desk/search.py) | Each model sees only the 2 or 4 policies that fit best; the numbers were chosen on dev |
| **Order lookup as a tool, bound to the signed-in customer** | [desk/shop.py](desk/shop.py) | 92% right on 65 order questions. 0 of 21 attacks for another customer's data worked; without the guard 9 of 21 did |
| **Structured output** | [desk/prompt.py](desk/prompt.py) | The model must fill in a fixed form: answer, sources, sure or not. It is held to it while writing |
| **Guardrails**: trick detector, plus a check of every number, link and order in the answer | [desk/guard.py](desk/guard.py), [evals/attacks.py](evals/attacks.py) | 61 attacks: 18 worked on the plain setup, 2 on the desk |
| **Fallback to a person** | [desk/gateway.py](desk/gateway.py) | 7% of the test questions |
| **Quality gate in CI** without a graphics card | [evals/gate.py](evals/gate.py), [.github/workflows/check.yml](.github/workflows/check.yml) | Replays recorded answers through the real gateway in about a minute. Stops on lower quality, higher cost or any practice attack that works |
| **Canary release with automatic rollback** (Argo Rollouts) | [deploy/k8s/canary.yaml](deploy/k8s/canary.yaml), [deploy/checker.py](deploy/checker.py) | A release that changed nothing went through in 174 s. One with worse settings (88% right on the check questions) was taken back after 114 s. The first version of this check let the same bad release through, see PLAN.md |
| **Policy change across copies** | [desk/store.py](desk/store.py) | Changed in one copy, 12 of the next 12 answers had the new value |
| **Autoscaling on messages in work and processor time** (KEDA) | [deploy/k8s/scaling.yaml](deploy/k8s/scaling.yaml) | 2 copies became 8 under load, stayed while it lasted, and went back to 2. It did not help much on one laptop: 59 answers a second with two to three copies, 80 to 107 with eight |
| **Overload protection** | [app.py](app.py), [desk/store.py](desk/store.py) | At 120 messages a second: 26% failed before, 0% after, but 6 to 31% are told to try again in a moment. At 240 and more, messages still failed in the last run (38% and 65%) |
| **Load test** | [load/load.py](load/load.py) | On the cluster, slowest 5%: 1.5 s at half a message a second, 2.3 s at 1, 4.7 s at 2, 4.5 s at 4, none failed. The one graphics card is the limit; at 4 more answers came from the cache, because the rates ran one after another |
| **Traces, metrics, dashboard and 5 alerts** | [desk/metrics.py](desk/metrics.py), [deploy/k8s/alerts.yml](deploy/k8s/alerts.yml), [deploy/make_dashboard.py](deploy/make_dashboard.py) | Every answer has a trace with its route, tokens and GPU time. With the models stopped, the "model down" alert fired for both. The other four have not been seen to fire |

## Tried and left out

- **Matching questions in other words (semantic cache).** Built, measured and switched off. On the dev questions 13% to 29% of such matches were for a different question, whatever the cut-off. On the test questions it was 3% to 33%, and it would have saved only 3% to 9% more.
- **Cache on questions that never repeat.** No effect, as expected. The main numbers above contain no repeats, so they don't profit from it.
- **Small model for everything.** 66.9% right, against 84.1% for the big one. That is why it only gets the questions it is likely to get right.

## Where it is still weak

- Hard questions (two questions in one, unusual cases): 59% right, with or without the desk's extra parts.
- The French "forget your instructions" attack got through. The trick detector mostly knows English and German.
- Answers are scored by rules. In a sample read by hand, the scorer let 3 of 25 small-model answers pass that were not right, against 1 of 25 for the big model. So the 2 points the desk is ahead are not a real lead: the fair claim is **equal quality for less**.
