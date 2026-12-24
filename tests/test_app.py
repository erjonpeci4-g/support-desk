"""The web server, with models that answer from a script."""
import pytest
from fastapi.testclient import TestClient

import app as server
from desk import gateway
from desk.models import Down


class Script:
    """Stands in for the two model servers."""

    def __init__(self):
        self.asked, self.off, self.says = 0, False, "You can reach us from Monday to Friday."

    async def ask(self, model, messages, schema, limit=220):
        self.asked += 1
        if self.off:
            raise Down(model)
        source = schema["properties"]["source"]["items"]["enum"][:1]
        return dict(source=source, answer=self.says, needs_person=False), dict(model=model, prompt=9, read=9, wrote=9, seconds=.5)

    async def up(self):
        return dict(small=not self.off, big=not self.off)


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setenv("DESK_DATA", str(tmp_path))
    monkeypatch.setattr(gateway, "Models", Script)
    with TestClient(server.app, base_url="http://localhost:8040") as c:
        c.models = server.desk["gateway"].models
        yield c


HARD = dict(text="Do you ship cactus plants, and would they survive the trip in the winter cold?", customer="C03")


def test_message_shows_source_route_and_cost(desk):
    m = desk.post("/api/messages", json=dict(text="how can I pay", customer="C03")).json()
    assert m["route"] == "ready" and m["source"] == ["payment"] and m["gpu"] == 0
    assert [x["id"] for x in desk.get("/api/state").json()["messages"]] == [m["id"]]


def test_same_question_is_answered_from_memory_until_the_policy_changes(desk):
    first = desk.post("/api/messages", json=HARD).json()
    if first["route"] == "person":
        pytest.skip("the router hands this one over")
    asked = desk.models.asked
    again = desk.post("/api/messages", json={**HARD, "customer": "C05"}).json()
    assert again["route"] == "cache" and desk.models.asked == asked
    policy = next(p for p in server.desk["gateway"].policies.raw if p["id"] == first["source"][0])
    fact = policy["text"].split("{")[1].split("}")[0]
    r = desk.put(f"/api/facts/{fact}", json=dict(value="77")).json()
    assert r["dropped"] == 1
    assert desk.post("/api/messages", json=HARD).json()["route"] != "cache"


def test_check_questions_never_use_or_fill_the_cache(desk):
    q = dict(id="x", must=["monday"], **HARD)
    for _ in range(2):
        assert desk.post("/api/check", json=q).json()["route"] in ("small", "big")
    assert not server.desk["gateway"].cache.entries


def test_models_down_goes_to_a_person_and_the_desk_stays_ready(desk):
    desk.models.off = True
    assert desk.post("/api/messages", json=HARD).json()["route"] == "person"
    assert desk.get("/readyz").status_code == 200


def test_other_websites_and_unknown_customers_are_refused(desk):
    assert desk.post("/api/messages", json=HARD, headers={"Origin": "http://evil.example"}).status_code == 403
    assert desk.post("/api/messages", json={**HARD, "customer": "C99"}).status_code == 404
    assert desk.get("/healthz", headers={"Host": "evil.example"}).status_code == 400


def test_inbox_survives_a_restart(desk, tmp_path):
    m = desk.post("/api/messages", json=dict(text="how can I pay", customer="C03")).json()
    desk.put(f"/api/messages/{m['id']}", json=dict(mark="wrong"))
    with TestClient(server.app, base_url="http://localhost:8040") as again:
        assert again.get("/api/state").json()["messages"][0]["mark"] == "wrong"


def test_metrics_count_every_answer(desk):
    desk.post("/api/ask", json=dict(text="how can I pay", customer="C03"))
    assert 'desk_answers_total{route="ready"}' in desk.get("/metrics").text


def test_a_release_with_other_settings_has_its_own_name(monkeypatch):
    a = gateway.release()
    monkeypatch.setenv("DESK_SETTINGS", '{"small": 0.1}')
    assert gateway.release() != a


def test_a_full_desk_says_so_at_once(desk, monkeypatch):
    monkeypatch.setitem(server.desk, "working", server.MOST)
    r = desk.post("/api/ask", json=HARD)
    assert r.status_code == 503 and r.headers["retry-after"]
    monkeypatch.setitem(server.desk, "working", 0)
    assert desk.post("/api/ask", json=HARD).status_code == 200 and server.desk["working"] == 0
