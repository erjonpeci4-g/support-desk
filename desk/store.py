"""What has to survive a restart, and be the same in every copy of the gateway: the inbox, the policy facts and the cache.

On one computer that is a file. In the cluster it is Valkey (the open Redis): every copy keeps the cache in its own memory for speed
and reads what the others added or dropped, in one short round trip before each answer.
"""
import asyncio
import json
import os
from pathlib import Path

from desk.cache import pack, unpack
from desk.gateway import release

KEEP = 400


class Files:
    def __init__(self, gateway, folder):
        self.g, self.path = gateway, Path(folder) / "desk.json"
        self.messages = {}
        if self.path.exists():
            d = json.loads(self.path.read_text(encoding="utf-8"))
            self.messages = d["messages"]
            gateway.policies.facts, gateway.policies.versions = d["facts"], d["versions"]
            for e in d["cache"]:
                gateway.cache.put(unpack(json.dumps(e)))

    async def sync(self):
        pass

    async def save(self, m=None):
        if m:
            self.messages[m["id"]] = m
            while len(self.messages) > KEEP:
                del self.messages[next(iter(self.messages))]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        d = dict(messages=self.messages, facts=self.g.policies.facts, versions=self.g.policies.versions, cache=[json.loads(pack(e)) for e in self.g.cache.entries.values()])
        self.path.with_suffix(".tmp").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        self.path.with_suffix(".tmp").replace(self.path)

    async def policy_changed(self):
        await self.save()

    async def all(self):
        return list(self.messages.values())

    async def clear(self):
        self.messages = {}
        await self.save()


class Shared:
    def __init__(self, gateway, url):
        import redis.asyncio as redis
        self.g, self.db, self.at, self.rev = gateway, redis.from_url(url, decode_responses=True, socket_timeout=2), "0", "0"
        self.stream = f"cache:{release()}"
        self.lock, self.reads, self.last = asyncio.Lock(), 0, (0, None)
        gateway.share = self.put

    async def put(self, e):
        await self.db.xadd(self.stream, dict(e=pack(e)), maxlen=2000)

    async def sync(self):
        """Runs before each answer. Messages that wait at the same time share one read, but only one that began after they came in:
        a read already under way could have missed a policy change made just before."""
        need = self.reads + 1
        async with self.lock:
            if self.last[0] < need:
                self.reads += 1
                try:
                    await self.read()
                    self.last = self.reads, None
                except Exception as e:
                    self.last = self.reads, e
            if self.last[1]:
                raise self.last[1]

    async def read(self):
        """New answers from the other copies, and the policy facts if somebody changed them."""
        p = self.db.pipeline(transaction=False)
        p.get("policies:rev")
        p.xread({self.stream: self.at}, count=500)
        rev, new = await p.execute()
        if rev and rev != self.rev:
            d = json.loads(await self.db.get("policies"))
            self.g.policies.facts, self.g.policies.versions, self.rev = d["facts"], d["versions"], rev
            self.g.cache.drop_stale(self.g.policies.versions)
        for _, items in new or []:
            for id, x in items:
                self.at = id
                e = unpack(x["e"])
                if e["id"] not in self.g.cache.entries and self.g.cache.fresh(e, self.g.policies.versions):
                    self.g.cache.put(e)

    async def save(self, m=None):
        if m:
            p = self.db.pipeline()
            p.hset("messages", m["id"], json.dumps(m, ensure_ascii=False))
            p.lpush("message-ids", m["id"]) if m.get("new", True) else None
            await p.execute()

    async def policy_changed(self):
        p = self.db.pipeline()
        p.set("policies", json.dumps(dict(facts=self.g.policies.facts, versions=self.g.policies.versions)))
        p.incr("policies:rev")
        self.rev = str((await p.execute())[1])

    async def all(self):
        ids = await self.db.lrange("message-ids", 0, KEEP - 1)
        return [json.loads(x) for x in (await self.db.hmget("messages", ids[::-1]) if ids else []) if x]

    async def clear(self):
        await self.db.delete("messages", "message-ids")


def store(gateway, folder):
    url = os.environ.get("DESK_REDIS")
    return Shared(gateway, url) if url else Files(gateway, folder)
