import pytest
from fastapi.testclient import TestClient

from spendbreaker.api import create_app
from spendbreaker.guard import Guard, Policy

AGENT, ADMIN = {"x-api-key": "agent-test"}, {"x-api-key": "admin-test"}


@pytest.fixture
def client():
    return TestClient(create_app(Guard({"A": 100, "B": 100}, Policy()), "agent-test", "admin-test"))


def test_agent_can_ask_and_is_trimmed(client):
    r = client.post("/v1/changes", json={"campaign": "A", "budget": 500}, headers=AGENT).json()
    assert r["status"] == "trimmed" and r["budget"] == 120


def test_no_key_no_entry(client):
    assert client.post("/v1/changes", json={"campaign": "A", "budget": 1}).status_code == 401


def test_agent_cannot_override_its_own_guard(client):
    body = {"campaign": "A", "budget": 9000, "person": "bot", "reason": "I would like more budget"}
    assert client.post("/v1/override", json=body, headers=AGENT).status_code == 401
    assert client.post("/v1/override", json=body | {"person": "Priya"}, headers=ADMIN).status_code == 200
    assert client.get("/v1/log", headers=ADMIN).json()[-1]["status"] == "override"


def test_agent_cannot_feed_fake_results(client):
    hour = {"spend": 1, "clicks": 1, "reported": 1, "orders": 1}
    assert client.post("/v1/hours", json={"A": hour, "B": hour}, headers=AGENT).status_code == 401
    assert client.post("/v1/hours", json={"A": hour, "B": hour}, headers=ADMIN).json()["hour"] == 1
    assert client.post("/v1/hours", json={"A": hour}, headers=ADMIN).status_code == 422


def test_unknown_campaign_and_shared_keys(client):
    assert client.post("/v1/changes", json={"campaign": "Z", "budget": 1}, headers=AGENT).status_code == 404
    with pytest.raises(ValueError):
        create_app(Guard({"A": 1}), "same", "same")
