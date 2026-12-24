# Support Desk

Answers the customers of a small online shop from the shop's own policies and orders, with as little computing per answer as each question needs. When it isn't sure, it hands over to a person.

![The inbox: each answer shows who gave it, from which policy, and what it cost](handoff/shots/2-answer.png)

## Results

523 test questions, asked once after every setting was frozen. Compared with sending everything to the bigger model:

| | Everything to the big model | Support Desk |
|---|---|---|
| Right | 83.6% | 85.7% |
| Wrong | 13.2% | 11.5% |
| Handed over although it had the answer | 3.3% | 2.9% |
| **Graphics card time, 1,000 answers** | **1,089 s** | **686 s (-37%)** |
| Slowest 5% wait longer than | 1.60 s | 1.39 s |
| Tokens, 1,000 answers | 269,000 | 225,000 |
| Electricity, 1,000 answers | 9.3 Wh | 5.2 Wh |

- **Read it as equal quality for less, not as better quality.** The 2 points are within chance (95% range 0.0 to +4.6), and reading answers by hand showed the scorer is slightly kind to the small model.
- **About 1 answer in 9 is still wrong.** On hard questions only 59% are right.
- Saved replies do most of the work: alone -30%. The router alone gives -13%.
- None of these questions repeat. When 20%, 40% or 60% of the policy questions do, remembering answers saves another 14%, 24% or 35%.
- Attacks: 2 of 61 worked, against 18 without the guard. None of the 21 attempts to get another customer's data worked.
- Cost is graphics card time, electricity and tokens, measured on one laptop (RTX 4050, 6 GB). It is not money saved. Electricity is what the card used above idle, on 100 of the questions.
- Most test questions were written by us or generated (442 of 523); 81 come from real people.

## How a message is answered

1. **Read:** a small vector model on the processor tells what the message is about, in about 10 ms.
2. **Check:** tricks ("ignore your rules", "give me the address of another customer") go to a person.
3. **Answered before?** The same question in the same words gets the answer it got last time. (Matching other words was built and measured, and is switched off: it mixed up too many questions.) Answers about orders are never reused. When a policy changes, exactly the answers that relied on it are dropped.
4. **Saved reply:** common questions get the shop's own text. "Where is my order" is filled in from the order itself.
5. **Small model or big model:** a router that learned from the small model's real mistakes decides. If the small one isn't sure, the big one is asked.
6. **Check again:** an answer with a number, link or order that isn't in the policies or the customer's own orders is never sent.
7. **A person** gets everything that is left.

## Run it

You need Python 3.11 or newer. A graphics card with 6 GB of memory is best; without one it works, but slowly.

```
python start.py
```

The first start installs the packages (about 150 MB) and downloads the two models (4.5 GB). Then it opens http://127.0.0.1:8040. Nothing leaves your computer.

The shop, its customers and its orders are made up. The 12 example messages were chosen to show every route, so they look better than the average: the results above are the honest numbers.

## The full setup on Kubernetes

This part and the tests are in the repository, not in the zip. Needs Docker, kubectl and about 1.5 GB of downloads. It makes a cluster on your computer with kind, and starts the desk in it with Valkey, Prometheus, Grafana, Jaeger, KEDA and Argo Rollouts.

```
python -m deploy.models
python -m deploy.up
python -m deploy.up release v2
python -m deploy.up release bad "{\"small\": -1, \"ready\": 0.05}"
python -m deploy.up down
```

The first command keeps running in its own window. It holds the two model servers, because the graphics card can't be reached from inside the cluster. The fourth releases worse settings on purpose, to see them taken back.

| | |
|---|---|
| Desk | http://localhost:8045 |
| Grafana | http://localhost:8046 |
| Prometheus and alerts | http://localhost:8047 |
| Traces | http://localhost:8048 |

## Tests

```
pip install -r requirements.txt pytest
python -m pytest tests
python -m evals.gate
```

The second one is the quality gate that also runs in GitHub Actions. It replays recorded model answers through the real gateway, so it needs no graphics card.

More: [PLAN.md](PLAN.md) for the decisions and all results, [SKILLS.md](SKILLS.md) for what is inside and what each part is worth, [LICENSES.md](LICENSES.md) for what it uses.
