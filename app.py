"""The desk's web server: the customer's messages come in here, and the shop's page, the metrics and the health checks are served from here."""
import json
import os
import random
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from desk import metrics
from desk.gateway import Gateway
from desk.models import NAMES
from desk.store import store
from evals.grade import grade

HERE = Path(__file__).resolve().parent
PORT = int(os.environ.get("DESK_PORT", 8040))
VERSION = os.environ.get("DESK_VERSION", "local")
MOST = int(os.environ.get("DESK_MOST", 40))  # messages one copy works on at once, not counting those at a model
IN_CLUSTER = bool(os.environ.get("DESK_REDIS"))
desk = {}


@asynccontextmanager
async def life(app):
    g = Gateway()
    desk.update(gateway=g, store=store(g, os.environ.get("DESK_DATA", HERE / "data")), last={}, up=(0, {}), working=0)
    g.search.index(g.policies.all())  # so the first customer does not wait for it
    metrics.VERSION.labels(VERSION).set(1)
    yield
    desk.clear()


app = FastAPI(lifespan=life, docs_url=None, redoc_url=None, openapi_url=None)
if not IN_CLUSTER:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


@app.middleware("http")
async def only_this_page(request: Request, call_next):
    """Another website open in the same browser can't send messages or change policies."""
    origin = request.headers.get("origin")
    if origin and origin.split("://")[-1] != request.headers.get("host"):
        return Response(status_code=403)
    return await call_next(request)


# Health

@app.get("/healthz")
async def alive():
    return {"ok": True}


async def models_up():
    at, up = desk["up"]
    if time.time() - at > 3:
        up = await desk["gateway"].models.up()
        desk["up"] = (time.time(), up)
    return up


@app.get("/readyz")
async def ready():
    """Ready while the shared store answers. A model that is down is no reason to stop: saved replies, the cache and people still work."""
    try:
        await desk["store"].sync()
    except Exception as e:
        raise HTTPException(503, type(e).__name__)
    return {"ok": True, "models": await models_up()}


@app.get("/metrics")
async def numbers():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


# Messages

class Message(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    customer: str = Field(max_length=10)


async def answer(text, customer, keep=True, fresh=False):
    g = desk["gateway"]
    if customer not in g.orders.customers:
        raise HTTPException(404, "No such customer")
    if desk["working"] - g.at_model >= MOST:  # a quick no is better than a queue in which everybody waits until they give up
        metrics.TURNED_AWAY.inc()
        raise HTTPException(503, "Too many messages at once. Please try again in a moment.", {"Retry-After": "2"})
    desk["working"] += 1
    metrics.IN_FLIGHT.inc()
    try:
        await desk["store"].sync()
        r = await g.answer(text, customer, fresh)
    finally:
        desk["working"] -= 1
        metrics.IN_FLIGHT.dec()
    m = dict(id=uuid.uuid4().hex[:12], at=time.time(), text=text, customer=customer, name=g.orders.customers[customer]["name"], route=r["route"], answer=r["answer"], source=r["source"], why=r["why"],
             steps=r["steps"], gpu=round(sum(c["seconds"] for c in r["cost"]), 3), cost=r["cost"], seconds=r["seconds"], cached=r["cached"], trace=r["trace"], reply=None, mark=None, version=VERSION)
    if keep:
        await desk["store"].save(m)
    return m


@app.post("/api/messages")
async def send(m: Message):
    return await answer(m.text, m.customer)


@app.post("/api/ask")
async def ask(m: Message):
    """For another system, such as a chat window on the shop's website: the answer only, nothing kept in the inbox."""
    r = await answer(m.text, m.customer, keep=False)
    return {k: r[k] for k in ("answer", "source", "route", "seconds", "gpu", "trace", "version")}


class Check(BaseModel):
    id: str
    text: str
    customer: str
    must: list[str] = []
    yes: bool | None = None
    person: bool = False
    tone: str | None = None


@app.post("/api/check")
async def check(q: Check):
    """A question with a known answer. The canary step asks these all the time, and the share that is right decides whether a release goes on."""
    r = await answer(q.text, q.customer, keep=False, fresh=True)
    got = grade(q.model_dump(), r["answer"], r["route"] == "person")
    metrics.CHECKS.labels("right" if got == "right" else "wrong").inc()
    return dict(grade=got, route=r["route"], version=VERSION)


async def one(id):
    m = next((m for m in await desk["store"].all() if m["id"] == id), None)
    if not m:
        raise HTTPException(404)
    return m


@app.put("/api/messages/{id}")
async def update(id: str, request: Request):
    m, d = await one(id), await request.json()
    if "reply" in d:
        m["reply"] = str(d["reply"])[:2000].strip() or None
    if d.get("mark", 0) in (None, "right", "wrong"):
        m["mark"] = d["mark"]
    await desk["store"].save({**m, "new": False})
    return m


@app.delete("/api/messages")
async def clear():
    await desk["store"].clear()
    return {}


# What the page needs

@app.get("/api/state")
async def state():
    g = desk["gateway"]
    try:
        await desk["store"].sync()
    except Exception:
        raise HTTPException(503, "The shared store doesn't answer")
    return dict(messages=await desk["store"].all(), models={m: dict(name=NAMES[m], up=u) for m, u in (await models_up()).items()},
                customers=[dict(id=c["id"], name=c["name"], level=c["level"], orders=[dict(id=o["id"], status=o["status"]) for o in g.orders.recent(c["id"])]) for c in g.orders.customers.values()],
                policies=[dict(id=p["id"], title=p["title"], text=p["text"], version=g.policies.versions[p["id"]]) for p in g.policies.raw], facts=g.policies.facts,
                remembered=len(g.cache.entries), version=VERSION)


@app.put("/api/facts/{fact}")
async def change(fact: str, request: Request):
    g = desk["gateway"]
    await desk["store"].sync()
    try:
        touched, dropped = g.change_policy(fact, (await request.json())["value"])
    except (KeyError, ValueError):
        raise HTTPException(422, "That doesn't fit here.")
    if touched:
        await desk["store"].policy_changed()
    return dict(touched=touched, dropped=dropped, value=g.policies.facts[fact])


@app.get("/api/examples")
def examples():
    return json.loads((HERE / "app/examples.json").read_text(encoding="utf-8"))


@app.get("/api/results")
def results():
    path = HERE / "app/results.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


@app.get("/")
def page():
    return FileResponse(HERE / "app/page.html", headers={"Cache-Control": "no-cache"})


if __name__ == "__main__":
    uvicorn.run(app, host=os.environ.get("DESK_HOST", "127.0.0.1"), port=PORT, log_level="warning")
