from fastapi.testclient import TestClient

from friis.api.main import app

client = TestClient(app)


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_query_fails_closed_until_the_agent_graph_exists():
    response = client.post("/query", json={"question": "Is the Global Growth Fund within limits?"})
    assert response.status_code == 200
    body = response.json()
    assert body["route"] == "escalation"
    assert body["confidence"] == 0.0
    assert body["escalation"] == {
        "required": True,
        "triggers": ["E9"],
        "assigned_to": "Human analyst",
    }


def test_query_rejects_empty_question():
    assert client.post("/query", json={"question": ""}).status_code == 422
