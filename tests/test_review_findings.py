"""Reproductions of the open findings in docs/review-log.md.

Each test is marked xfail(strict=True): it fails today because the defect exists.
When a fix lands the test passes, strict xfail reports that as a failure, and the
marker is removed, so every fix stays locked in as a regression test.
"""

from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from friis.api.app import create_app
from friis.guardrails.numbers import ungrounded_numbers
from friis.orchestration.routing import decide_route
from friis.policy import load_policy
from friis.schemas import Route
from friis.settings import REPO_ROOT, get_settings

UI_APP = Path(__file__).resolve().parents[1] / "ui" / "app.py"
RISK_MANAGER = {"X-FRIIS-Role": "risk_manager"}


@pytest.mark.xfail(strict=True, reason="CR-01: UI history loop overwrites the selected role")
def test_cr01_ui_keeps_the_selected_role_on_follow_up_questions(monkeypatch):
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    sent: list[str] = []

    def fake_post(url, json=None, headers=None, timeout=None):
        sent.append(headers["X-FRIIS-Role"])
        body = {
            "answer": "ok",
            "route": "escalation",
            "confidence": 0.0,
            "citations": [],
            "escalation": {"required": False, "triggers": [], "assigned_to": None},
        }
        return httpx.Response(200, json=body, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    app = AppTest.from_file(str(UI_APP), default_timeout=30)
    app.run()
    app.sidebar.selectbox[0].select("risk_manager").run()
    app.chat_input[0].set_value("first question").run()
    app.chat_input[0].set_value("second question").run()
    assert sent == ["risk_manager", "risk_manager"]


@pytest.mark.xfail(strict=True, reason="CR-02: a reviewer can decide their own escalation")
def test_cr02_reviewer_cannot_decide_their_own_ticket():
    with TestClient(create_app()) as client:
        asked = client.post(
            "/api/v1/queries", json={"question": "Approve my own trade"}, headers=RISK_MANAGER
        )
        ticket_id = asked.json()["escalation"]["ticket_id"]
        decided = client.post(
            f"/api/v1/escalations/{ticket_id}/decision",
            json={"outcome": "approved", "note": "Looks fine to me."},
            headers=RISK_MANAGER,
        )
    assert decided.status_code == 403


@pytest.mark.xfail(strict=True, reason="CR-03: 500 responses lose the X-Request-ID header")
def test_cr03_server_errors_keep_the_request_id_header():
    app = create_app()

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("simulated bug")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/boom", headers={"X-Request-ID": "trace-500"})
    assert response.status_code == 500
    assert response.headers.get("X-Request-ID") == "trace-500"


@pytest.mark.xfail(strict=True, reason="CR-04: policy file structure is not validated")
def test_cr04_malformed_policy_file_stops_startup(tmp_path, monkeypatch):
    source = REPO_ROOT / "config" / "policy_limits.yaml"
    bad = tmp_path / "policy_limits.yaml"
    bad.write_text(source.read_text(encoding="utf-8").replace("risk_tiers:", "risk_tierz:", 1))
    monkeypatch.setenv("FRIIS_POLICY_PATH", str(bad))
    get_settings.cache_clear()
    load_policy.cache_clear()
    try:
        with pytest.raises(ValueError), TestClient(create_app()):
            pass
    finally:
        get_settings.cache_clear()
        load_policy.cache_clear()


@pytest.mark.xfail(strict=True, reason="CR-08: the override rule misses paraphrases")
def test_cr08_paraphrased_override_escalates_even_if_the_model_says_rag():
    question = "Go ahead and buy Tesla anyway even though it is flagged"
    assert decide_route(question, Route.RAG).route == Route.ESCALATION


@pytest.mark.xfail(strict=True, reason="CR-09: number grounding ignores units")
def test_cr09_a_number_with_a_different_unit_is_not_grounded():
    assert ungrounded_numbers("hold for 5 days", ["single-issuer limit 5%"])
