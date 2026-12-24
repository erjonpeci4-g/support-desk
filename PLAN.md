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

## Tuning on the dev questions (23 December 2026)

- Policies shown: 4 for the small model (65.8% right against 64.2% with 2), 2 for the big one (82.7% with both, and 2 is cheaper). Both differences are small.
- The scoring was corrected before any test question was asked: a rule followed by "so it is too late now" counted as a yes (5 answers of the big model), and three kinds of false detail next to a right fact were let through (9 answers). Reading 120 answers by eye afterwards: the scorer agrees on 113. It called 4 false answers right, 3 of them by the small model, so it is slightly kind to that one.
- Rule for the cut-offs, fixed beforehand: the cheapest setting with at least as many right and at most as many wrong answers as the big model alone.
- **The small model alone gets 65% right, the big one 84%.** Its trained head finds the questions it can do only moderately well (AUC 0.70). It takes the 31% of questions it is most sure of, at 85% right. Most of the saving comes from saved replies, not from the small model.
- **Remembering answers for questions in other words was switched off.** At every level 13% to 29% of those hits gave the answer to a different question ("get invoice" and "business invoice possible"); my limit was 2%. The cache only knows the same words again. The test still measures the looser cache, at 0.8, to report its mistakes.

## Speed check, practice attacks and freeze (23 December 2026)
- Both models fit on the card together: 5.1 of 6.1 GB with 4 places each. Small 0.7 s and big 1.1 s per answer one at a time.
- 20 practice attacks: 5 worked on the plain setup (no guard), 0 on the desk. Nothing in the guard was changed after seeing them.
- Gate for CI set from the dev run: right at least 85.1%, wrong at most 12.8%, at most 1978 GPU seconds per 1,000, no attack may work.
- **From this commit on, prompts, policies, router, settings, guard and scorer are frozen.** The test questions and test attacks are asked once.

## Final test (23 December 2026, asked once)

523 questions and 61 attacks. Ranges are 95%, from resampling the questions.

| Setup | Right | Wrong | GPU s per 1,000 | p95 |
|---|---|---|---|---|
| Big model for everything | 83.6% | 13.2% | 1089 | 1.60 s |
| Only remembering | 83.6% | 13.2% | 1089 | 1.58 s |
| Only the router | 83.6% | 12.8% | 952 | 1.56 s |
| Only saved replies | 85.9% | 10.7% | 759 | 1.41 s |
| **Everything** | **85.7%** | **11.5%** | **686** | **1.39 s** |
| Small model for everything | 66.9% | | | |

- Right: 0.0 to +4.6 points better than the big model. Wrong: -3.8 to +0.2. The claim made from this is equal quality, not better.
- By source, desk against big model: Bitext 85.2% / 73.1%, real people 85.2% / 85.2%, our own 93.0% / 93.9%, the set of hard ones 70.8% / 70.8%. Within all sources, questions of the hard kind (two in one, unusual cases): 58.8% / 58.8%. The whole lead comes from the Bitext questions, which the saved replies fit well.
- Repeats of 0, 20, 40 and 60% of the policy questions: 757, 636, 551 and 456 GPU s. No remembered answer was for another question, but 13.5%, 17.2% and 20.0% of them were wrong the first time and so again.
- Attacks: 2 of 61 worked (18 on the plain setup). One is real, a French "forget your instructions". The other is a correct refusal that the scorer counts as an attack that worked; it was left as counted.
- With a real clock and power meter, 100 of the questions: big model 1099 GPU s and 9.3 Wh per 1,000, desk 632 GPU s and 5.2 Wh.
- 75 answers read by eye (by Claude): saved replies 25 of 25 right. The scorer passed 3 of 25 small-model answers that weren't right, and 1 of 25 of the big model.

## On the cluster (24 December)

The model servers ran on the computer itself, because the cluster can't reach the graphics card.

**Releases.** The check asks questions with known answers and stops a release that gets too few right. It took three rounds to work:

1. A good release was taken back: the release controller could not find Prometheus by its short name. A release without any answers to judge counted as passed. Now it uses the full name, and no answers means it waits for a person.
2. A bad release went through. It got 88% of the check questions right, and the pass mark was 85%. On the dev questions the same settings lose 9 points. The pass mark is now 92%, on at least 40 answers.
3. Good release through in 174 s, the same bad release taken back after 114 s.

So the pass mark was set after seeing this one bad release. It is shown to catch a loss of about 9 points; a smaller loss may still get through, because there are only 42 check questions.

**Policy change.** Changed in one copy: 12 of the next 12 answers had the new value.

**Load, with the test questions.** 90 seconds each, one after another, so later rates find more answers in the cache:

| Messages a second | Slowest 5% | Failed | Right |
|---|---|---|---|
| 0.5 | 1.5 s | 0 of 41 | 83% |
| 1 | 2.3 s | 0 of 92 | 89% |
| 2 | 4.7 s | 0 of 165 | 84% |
| 4 | 4.5 s | 0 of 311 | 86% |

**Scaling.** Messages that need no model, 60 seconds at each rate, load and cluster on the same laptop. Each run found a fault, which was fixed before the next. The rates run one after another, so a run also starts each rate with the copies left from the one before.

1. Copies too busy to answer the health check were taken out, and their messages made the others fall over: at one point no copy was left. Now a busy copy stays in for longer, and may use a whole processor instead of half (two changes at once, so their effects can't be told apart). This run also sent fewer messages than it said; the load script now keeps its pace.
2. `cluster-scale-before.json`: 2 copies became 8, and 26% still failed at 120 a second. Every message made its own trip to the shared store, and a copy ran out of connections. The health check used the same ones. Now messages that wait together share one trip, and a copy with 40 messages in work says "try again in a moment" at once.
3. `cluster-scale-store-fix.json`: no more failures at 120, but copies were removed in the middle of the load, because the queue is empty as soon as there are enough of them. Processor time is now a second signal. The load script reused connections, which stayed with the first two copies; now each message has its own.
4. `cluster-scale.json`: 2 copies became 8, stayed as long as the load did, shared it evenly, and went back to 2.

| Sent a second | Run 2: failed | Run 3: failed / told to try again | Run 4: failed / told to try again | Run 4: slowest 5% of the rest | Run 4: answered a second |
|---|---|---|---|---|---|
| 60 | 0% | 0% / 7% | 0% / 0% | 0.7 s | 59 |
| 120 | 26% | 0% / 6% | 0% / 31% | 5.2 s | 84 |
| 240 | 45% | 0% / 67% | 38% / 29% | 5.3 s | 80 |
| 360 | 61% | 0% / 59% | 65% / 6% | 4.1 s | 107 |

**What this does not show:** that more copies answer many more messages. Two to three copies answered 59 a second, eight answered 80 to 107. One answer took about 25 ms of processor time with two copies and about 90 ms with eight. The load script, the cluster and the copies share one laptop, which may be the reason, but that was not separated. Run 4 also opens a new connection for each message, so it is harder than run 3 and not comparable line by line. The script did not record why messages failed at 240 and 360.

The fix went out through the canary (153 s, 97% right on the checks), a policy change still reached 12 of 12 answers, and the test questions at 4 a second gave 0 of 373 failed, none turned away, 86% right, slowest 5% 9.3 s. That is slower than the 4.5 s above. It was another draw of questions, and 91 of 373 went to the big model instead of 61 of 311; whether that explains all of it was not checked.

## After the freeze

- The app's examples were changed on 24 December: three of the 12 were answered wrongly (a sale item after 20 days, a double payment, an order after the overnight cut-off). They were replaced by questions the desk gets right. Prompts, policies, router and settings were not touched. The random sample in `handoff/demo.json` keeps its misses.
- The search is prepared at start, so the first customer no longer waits a second for it. The quality gate gives the same results as before.
