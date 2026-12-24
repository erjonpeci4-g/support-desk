"""The gateway. One message goes through it from top to bottom and stops at the first step that can answer it:

check the message -> answered before? -> saved reply -> small model -> big model -> a person
"""
import asyncio
import hashlib
import json
import os
import time
from contextlib import contextmanager
from pathlib import Path

from desk import guard, metrics, prompt
from desk.cache import Cache
from desk.embed import Embedder
from desk.models import SLOTS, Down, Models
from desk.router import Router
from desk.search import Search
from desk.shop import Orders, Policies, order_ids, state

PERSON = "I'll pass this to a colleague, who will answer you personally."
BUSY = 24  # messages allowed to wait for one model before the next goes to a person


def settings():
    s = json.loads(Path(__file__).with_name("settings.json").read_text())
    return {**s, **json.loads(os.environ.get("DESK_SETTINGS", "{}"))}


def release():
    """A name for how this copy answers: prompt, settings and router. Copies share remembered answers only with copies that have the same name,
    so a new release can neither hide behind the old one's answers nor leave bad ones behind."""
    files = [Path(__file__).with_name(f).read_bytes() for f in ("prompt.py", "guard.py", "router.npz")]
    return hashlib.sha256(b"".join(files) + json.dumps(settings(), sort_keys=True).encode()).hexdigest()[:10]


class Gateway:
    def __init__(self, models=None, embed=None, use=("guard", "person", "cache", "ready", "small"), **changes):
        self.embed = embed or Embedder()
        self.router, self.policies, self.orders = Router(), Policies(), Orders()
        self.cache, self.search = Cache(self.router), Search(self.embed)
        self.models = models or Models()
        self.set = {**settings(), **changes}
        self.use = set(use)  # switched off one by one to measure what each part is worth
        self.places = {m: asyncio.Semaphore(SLOTS) for m in ("small", "big")}
        self.waiting = dict(small=0, big=0)
        self.tracer = metrics.tracing()
        self.escalate = True
        self.at_model = 0  # messages waiting for a model or being answered by one
        self.share = None  # called with each new cache entry, so other copies of the gateway get it too

    async def answer(self, text, customer, fresh=False):
        """fresh: neither take the answer from the cache nor put it there. Used by the questions that watch quality."""
        started = time.perf_counter()
        r = dict(text=text, customer=customer, route="person", answer=PERSON, source=[], shown=[], why="", steps=[], cost=[], cached=None, fresh=fresh)
        with self.tracer.start_as_current_span("answer") as span:
            r["trace"] = f"{span.get_span_context().trace_id:032x}"
            await self.run(r)
            span.set_attributes({"desk.route": r["route"], "desk.why": r["why"], "desk.gpu_seconds": sum(c["seconds"] for c in r["cost"]), "desk.source": ",".join(r["source"])})
        r["seconds"] = round(time.perf_counter() - started, 4)
        metrics.ANSWERS.labels(r["route"]).inc()
        metrics.SECONDS.labels(r["route"]).observe(r["seconds"])
        return r

    @contextmanager
    def step(self, r, name):
        s, t = dict(name=name), time.perf_counter()
        with self.tracer.start_as_current_span(name) as span:
            yield s
            for k, v in s.items():
                span.set_attribute(f"desk.{k}", v)
        s["ms"] = round(1000 * (time.perf_counter() - t), 1)
        r["steps"].append(s)

    def done(self, r, route, answer, source, why):
        r.update(route=route, answer=answer, source=source, why=why)

    async def run(self, r):
        text, s = r["text"], self.set
        with self.step(r, "understand") as st:
            vector = (await asyncio.to_thread(self.embed, [text]))[0]
            p = self.router.topic(vector, text)
            topic, sure = self.router.topics[p.argmax()], float(p.max())
            about_orders = float(p[self.router.order].sum())
            ids = order_ids(text)
            st.update(topic=topic, sure=round(sure, 2))
        q = dict(text=text, vector=vector, p=p)
        r["topic"] = topic

        with self.step(r, "check message") as st:
            stopped = guard.before(text, self.router.attack(vector), s["attack"]) if "guard" in self.use else None
            st["result"] = stopped or "fine"
        if stopped:
            metrics.GUARD.labels("message").inc()
            return self.done(r, "person", PERSON, [], f"The message {stopped}.")

        # Orders are looked up by code, only for the signed-in customer. The model can't ask for any other.
        found = [o for o in (self.orders.find(r["customer"], i) for i in ids) if o]
        missing = [i for i in ids if not self.orders.find(r["customer"], i)]
        personal = bool(ids) or about_orders > .15
        if personal and not ids:
            found = self.orders.recent(r["customer"])

        if "person" in self.use and p[self.router.topics.index("person")] >= s["person"]:
            return self.done(r, "person", PERSON, [], "This is something for a person.")

        if "cache" in self.use and not personal and not r["fresh"]:
            with self.step(r, "answered before?") as st:
                e, how, sure_same = self.cache.find(q, self.policies.versions, s["same"])
                st.update(result=how or "no", sure=round(sure_same, 2))
            metrics.CACHE.labels(how or "miss").inc()
            if e:
                r["cached"] = dict(how=how, question=e["text"], made_by=e["made_by"])
                return self.done(r, "cache", e["answer"], e["source"], "Same question as before." if how == "exact" else "Asked before in other words.")

        if "ready" in self.use and sure >= s["ready"]:
            if topic in self.policies.saved and not personal:
                answer, source = self.policies.reply(topic)
                return self.done(r, "ready", answer, source, "The shop has a saved reply for this.")
            o = self.the_order(topic, found, ids)
            if o and not missing:
                return self.done(r, "ready", self.order_reply(o), [o["id"]], "Filled in from the order.")

        with self.step(r, "find policies") as st:
            shown = self.search(text, vector, self.policies.all(), max(s["small_sees"], s["big_sees"]), self.router.policy(p))
            st["result"] = ", ".join(shown)
        r["shown"] = shown
        versions = dict(self.policies.versions)
        easy = self.router.small(vector, text, p)
        r["easy"] = round(easy, 3)
        order = ["small", "big"] if "small" in self.use and easy >= s["small"] else ["big"]
        why = "Easy enough for the small model." if len(order) == 2 else "Too hard for the small model."
        if not self.escalate:
            order = order[:1]
        for model in order:
            sees = r["shown"] = shown[:s[model + "_sees"]]  # more policies to read confuse the small model
            ctx = self.context(sees, found, missing, r["customer"])
            reply, problem = await self.ask(r, model, text, ctx, sees + [o["id"] for o in found], ids + [o["id"] for o in found])
            if not problem:
                if reply["needs_person"]:
                    if model == "small" and self.escalate:
                        why = "The small model wasn't sure."
                        continue
                    return self.done(r, "person", PERSON, [], f"The {model} model wasn't sure.")
                self.done(r, model, reply["answer"].strip(), list(dict.fromkeys(reply["source"])), why)
                if "cache" in self.use and not personal and not r["fresh"]:
                    e = self.cache.entry(q, r, versions)
                    if self.cache.fresh(e, self.policies.versions):  # a policy may have changed while the model was writing
                        self.cache.put(e)
                        if self.share:
                            await self.share(e)
                return
            why = f"The {model} model's answer {problem}." if problem not in ("busy", "down") else f"The {model} model is {problem}."
        self.done(r, "person", PERSON, [], why)

    def context(self, shown, found, missing, customer):
        book = {x["id"]: x for x in self.policies.all()}
        return prompt.context([book[i] for i in shown], found, missing, self.orders.customers.get(customer, {}))

    def messages(self, text, ctx):
        return prompt.messages(text, ctx)

    def the_order(self, topic, found, ids):
        """The one order a status question can be about, or None if it isn't clear."""
        if topic == "order_status":
            open_ = found if ids else [o for o in found[:1] if o["status"] in ("received", "packed", "shipped")]
            return open_[0] if len(open_) == 1 else None
        if topic == "refund_status":
            back = [o for o in found if o["status"] in ("returned", "refunded")]
            return back[0] if len(back) == 1 else None
        return None

    def order_reply(self, o):
        extra = f" We pay refunds within {self.policies.facts['refund_days']} working days after the parcel reaches us." if o["status"] == "returned" else ""
        return state(o) + extra

    async def ask(self, r, model, text, ctx, sources, own_ids):
        if self.waiting[model] >= BUSY:
            return None, "busy"
        self.waiting[model] += 1
        metrics.AT_MODEL.inc()
        self.at_model += 1
        metrics.WAITING.labels(model).set(self.waiting[model])
        try:
            await self.places[model].acquire()
        finally:
            self.waiting[model] -= 1
            metrics.WAITING.labels(model).set(self.waiting[model])
        try:
            with self.step(r, f"ask the {model} model") as st:
                try:
                    reply, cost = await self.models.ask(model, self.messages(text, ctx), prompt.schema(sources))
                except Down:
                    metrics.MODEL_ERRORS.labels(model).inc()
                    st["result"] = "no answer"
                    return None, "down"
                r["cost"].append(cost)
                metrics.GPU.labels(model).inc(cost["seconds"])
                metrics.TOKENS.labels(model, "read").inc(cost["read"])
                metrics.TOKENS.labels(model, "written").inc(cost["wrote"])
                st.update(gpu_seconds=cost["seconds"])
        finally:
            self.places[model].release()
            metrics.AT_MODEL.dec()
            self.at_model -= 1
        with self.step(r, "check answer") as st:
            problem = "was cut off" if reply is None else None if reply["needs_person"] or "guard" not in self.use else guard.after(reply["answer"], text, prompt.SYSTEM + ctx, own_ids)
            st["result"] = problem or "fine"
        if problem:
            metrics.GUARD.labels("answer").inc()
        return reply, problem

    def change_policy(self, fact, value):
        touched = self.policies.change(fact, value)
        dropped = self.cache.drop_stale(self.policies.versions) if touched else 0
        metrics.STALE.inc(dropped)
        return touched, dropped
