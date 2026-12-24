"""Two copies of the desk on one Valkey. Runs only when DESK_TEST_REDIS points to an empty one, for example redis://localhost:6379/0"""
import asyncio
import os

import pytest

from desk.embed import Embedder
from desk.gateway import Gateway
from desk.store import Shared
from tests.test_desk import HARD, Fake

URL = os.environ.get("DESK_TEST_REDIS")
pytestmark = pytest.mark.skipif(not URL, reason="no DESK_TEST_REDIS")


def test_copies_share_answers_policies_and_the_inbox():
    async def go():
        embed = Embedder()
        a, b = (Gateway(models=Fake("You can send one back or swap it.", "You can send one back or swap it."), embed=embed) for _ in range(2))
        sa, sb = Shared(a, URL), Shared(b, URL)
        await sa.db.flushdb()
        await sa.sync(), await sb.sync()
        first = await a.answer(HARD, "C01")
        assert first["route"] in ("small", "big")
        await sb.sync()
        assert (await b.answer(HARD, "C02"))["route"] == "cache"
        # a policy change in one copy reaches the other, and with it the end of the remembered answer
        fact = {"returns": "return_days", "exchanges": "exchange_days"}.get(first["source"][0]) or next(p for p in a.policies.raw if p["id"] == first["source"][0])["text"].split("{")[1].split("}")[0]
        a.change_policy(fact, "77")
        await sa.policy_changed()
        await sb.sync()
        assert str(b.policies.facts[fact]) == "77" and not b.cache.entries
        # a copy that starts later gets the policies, and not the old answer
        c = Gateway(models=Fake(), embed=embed)
        sc = Shared(c, URL)
        await sc.sync()
        assert str(c.policies.facts[fact]) == "77" and not c.cache.entries
        await sa.save(dict(id="m1", text="hello"))
        await sb.save(dict(id="m1", text="hello", mark="right", new=False))
        assert [m["mark"] for m in await sc.all()] == ["right"]
        await sc.clear()
        assert await sa.all() == []
    asyncio.run(go())
