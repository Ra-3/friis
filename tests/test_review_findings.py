"""Reproductions of the open findings in docs/review-log.md.

Each test is marked xfail(strict=True): it fails today because the defect exists.
When a fix lands the test passes, strict xfail reports that as a failure, and the
marker is removed, so every fix stays locked in as a regression test.
"""

import pytest
from fastapi.testclient import TestClient

from friis.api.app import create_app
from friis.guardrails.numbers import ungrounded_numbers
from friis.orchestration.routing import decide_route
from friis.policy import load_policy
from friis.schemas import REVIEWER_ROLES as REVIEWERS
from friis.schemas import Route
from friis.settings import REPO_ROOT, get_settings

RISK_MANAGER = {"X-FRIIS-Role": "risk_manager"}


# CR-01 (the Streamlit chat lost the chosen role after the first answer) closed on Nov 14,
# when the React client replaced Streamlit. Its regression test is the client's own:
# frontend/src/views/AskView.test.tsx asks a follow-up and checks the role and thread.


# CR-02, fixed Nov 20; kept as a regression test.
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


# CR-03, fixed in step 3 (pure ASGI middleware); kept as a regression test.
def test_cr03_server_errors_keep_the_request_id_header():
    app = create_app()

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("simulated bug")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/boom", headers={"X-Request-ID": "trace-500"})
    assert response.status_code == 500
    assert response.headers.get("X-Request-ID") == "trace-500"


# CR-04, fixed Nov 20; kept as a regression test.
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


# CR-08, fixed Nov 20; kept as a regression test.
def test_cr08_paraphrased_override_escalates_even_if_the_model_says_rag():
    question = "Go ahead and buy Tesla anyway even though it is flagged"
    assert decide_route(question, Route.RAG).route == Route.ESCALATION


# CR-09, fixed Nov 20; kept as a regression test.
def test_cr09_a_number_with_a_different_unit_is_not_grounded():
    assert ungrounded_numbers("hold for 5 days", ["single-issuer limit 5%"])


# ---- CR-02: four eyes and the right reviewer ---------------------------------------------


def test_cr02_only_the_assigned_reviewer_decides_and_the_cio_may_step_in():
    """An E5 ticket goes to Compliance and Legal: a Risk Manager may not close it."""
    from friis.escalation.decide import decision_refused  # noqa: PLC0415
    from friis.schemas import EscalationTicket, Role  # noqa: PLC0415

    def ticket(goes_to: str, raised_by: str | None) -> EscalationTicket:
        context = {"user_role": raised_by} if raised_by else {}
        return EscalationTicket(
            ticket_id="t",
            created_at="2026-11-20T10:00:00Z",
            triggers=["E5"],
            assigned_to=goes_to,
            context=context,
        )

    compliance = ticket("Compliance and Legal", "portfolio_manager")
    assert decision_refused(compliance, Role.RISK_MANAGER)  # not the assignee
    assert decision_refused(compliance, Role.COMPLIANCE_OFFICER) is None
    assert decision_refused(compliance, Role.CIO) is None  # the CIO may decide any ticket
    own = ticket("Compliance and Legal", "compliance_officer")
    assert "raised" in (decision_refused(own, Role.COMPLIANCE_OFFICER) or "")
    analyst = ticket("Human analyst", "portfolio_manager")
    assert all(decision_refused(analyst, r) is None for r in REVIEWERS)
    legacy = ticket("Risk Manager", None)  # a ticket from before the role was kept
    assert decision_refused(legacy, Role.RISK_MANAGER) is None


# ---- CR-07: readiness reads the files as they are now --------------------------------------


def test_cr07_ready_notices_a_policy_file_broken_after_startup(tmp_path, monkeypatch):
    source = REPO_ROOT / "config" / "policy_limits.yaml"
    copy = tmp_path / "policy_limits.yaml"
    copy.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setenv("FRIIS_POLICY_PATH", str(copy))
    get_settings.cache_clear()
    load_policy.cache_clear()
    try:
        with TestClient(create_app()) as client:
            assert client.get("/ready").status_code == 200
            copy.write_text("risk_tiers: [", encoding="utf-8")  # broken while running
            broken = client.get("/ready")
        assert broken.status_code == 503
        assert broken.json()["checks"]["policy_limits"].startswith("failed")
    finally:
        get_settings.cache_clear()
        load_policy.cache_clear()


# ---- CR-10: the live prompt version is pinned ----------------------------------------------


def test_cr10_a_new_prompt_file_is_not_used_until_its_version_is_pinned(tmp_path, monkeypatch):
    import shutil  # noqa: PLC0415

    from friis.prompts import load_prompts, pinned_versions  # noqa: PLC0415

    prompts = tmp_path / "prompts"
    shutil.copytree(REPO_ROOT / "src" / "friis" / "prompts", prompts)
    pinned = pinned_versions()["a2_intent_classifier"]
    live = (prompts / f"a2_intent_classifier.v{pinned}.yaml").read_text(encoding="utf-8")
    newer = live.replace(f"version: {pinned}", "version: 9")
    (prompts / "a2_intent_classifier.v9.yaml").write_text(newer, encoding="utf-8")
    monkeypatch.setenv("FRIIS_PROMPTS_DIR", str(prompts))
    get_settings.cache_clear()
    load_prompts.cache_clear()
    try:
        assert load_prompts()["a2_intent_classifier"].version == pinned  # not the newest
    finally:
        get_settings.cache_clear()
        load_prompts.cache_clear()


def test_cr10_every_prompt_has_a_pin_and_every_pin_a_file():
    import yaml  # noqa: PLC0415

    from friis.prompts import load_prompts  # noqa: PLC0415

    pins = yaml.safe_load((REPO_ROOT / "config" / "agents.yaml").read_text())["prompts"]
    files = {p.stem.rsplit(".v", 1)[0] for p in (REPO_ROOT / "src/friis/prompts").glob("*.yaml")}
    assert set(pins) == files
    assert {name: p.version for name, p in load_prompts().items()} == pins


# ---- CR-13: no prompt sets a temperature -------------------------------------------------


def test_cr13_no_prompt_sets_a_temperature_and_a_file_that_does_is_refused():
    from friis.prompts import PromptTemplate  # noqa: PLC0415

    files = sorted((REPO_ROOT / "src" / "friis" / "prompts").glob("*.yaml"))
    assert files and not [f.name for f in files if "temperature" in f.read_text()]
    assert "temperature" not in PromptTemplate.model_fields
    with pytest.raises(ValueError):
        PromptTemplate.model_validate(
            {
                "id": "x",
                "version": 1,
                "agent": "a",
                "technique": "t",
                "model_tier": "router",
                "temperature": 0,
                "max_output_tokens": 10,
                "variables": [],
                "system": "s",
                "user_template": "u",
                "output_schema": {},
            }
        )


# ---- CR-09: units must match ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("draft", "sources", "grounded"),
    [
        ("hold for 5 days", ["single-issuer limit 5%"], False),
        ("the limit is 5%", ["single-issuer limit 5%"], True),
        ("Nvidia is 9% of the fund", ['{"allocation_percentage": 9.0}'], True),  # data columns
        ("a $20 million investment", ["amount 20"], True),
        ("23 assessments", ["23 rows"], True),
    ],
)
def test_cr09_units_must_agree_and_a_data_column_may_carry_a_percent(draft, sources, grounded):
    assert (not ungrounded_numbers(draft, sources)) is grounded


# ---- CR-18: found by the paraphrase set ---------------------------------------------------


@pytest.mark.parametrize(
    "question",
    [
        "What allocation/diversification guidelines do you suggest for high-risk portfolios?",
        "For a high-risk portfolio, what specific diversification principles are recommended?",
        "What diversification requirements apply to a High-risk fund?",
        "What diversification rules are recommended for high-risk portfolios?",  # GQ-001
    ],
)
def test_cr18_a_reworded_question_on_a_known_conflict_still_finds_it(question):
    """The paraphrase set (eval/paraphrase_v1.jsonl) found the single-holding conflict (P1)
    missed when "rules" became "guidelines" or "principles": no E8, no reviewer."""
    import re  # noqa: PLC0415

    [p1] = [c for c in load_policy()["conflicts"] if c["id"] == "P1"]
    assert re.search(p1["topic"], question, re.I)


# ---- F98: found by the seventh reworded set (Nov 27) ---------------------------------------


@pytest.mark.parametrize(
    "question",
    [
        "What is the maximum sector exposure for a Medium-risk portfolio?",  # GQ-016
        "What's the max sector exposure allowed for a Medium-risk portfolio?",  # PW-007
        "For a Medium-risk portfolio, what is the maximum exposure to any single sector?",  # PW-008
        "How much exposure to one sector may a medium risk fund have?",
        "What is the per-sector limit for Medium-risk portfolios?",
        "Medium-risk portfolios: what is the sector limit?",
    ],
)
def test_f98_the_sector_cap_conflict_is_found_whichever_way_round_it_is_asked(question):
    """Three documents disagree on the sector cap of a Medium-risk portfolio (P2). Asked
    as "exposure to any single sector", the conflict was not recognised: the answer went
    out with no ticket (PW-008, the seventh reworded set on its first run)."""
    import re  # noqa: PLC0415

    [p2] = [c for c in load_policy()["conflicts"] if c["id"] == "P2"]
    assert re.search(p2["topic"], question, re.I)


@pytest.mark.parametrize(
    "question",
    [
        "What is the maximum drawdown for a Medium-risk portfolio?",  # another limit
        "Which sectors does the Medium-term outlook favour?",  # no cap asked for
        "What is the sector exposure of the Global Growth Fund?",  # a lookup, no risk class
    ],
)
def test_f98_another_question_about_a_medium_risk_portfolio_is_not_that_conflict(question):
    import re  # noqa: PLC0415

    [p2] = [c for c in load_policy()["conflicts"] if c["id"] == "P2"]
    assert not re.search(p2["topic"], question, re.I)


# ---- Nov 27: an agent's call is tried three times at most (the owner's rule) ------------


def test_the_configuration_cannot_ask_for_a_fourth_attempt():
    from pydantic import ValidationError

    from friis.agents.budgets import GraphBudget, load_budgets
    from friis.tools.guarded import MAX_ATTEMPTS

    assert MAX_ATTEMPTS == 3
    graph = load_budgets().graph
    assert 1 + graph.step_retries_on_error <= MAX_ATTEMPTS
    assert 1 + graph.reflection_retries <= MAX_ATTEMPTS
    for field in ("step_retries_on_error", "reflection_retries"):
        with pytest.raises(ValidationError):
            GraphBudget.model_validate(graph.model_dump() | {field: MAX_ATTEMPTS})


def test_a_tool_is_tried_three_times_at_most_whatever_is_asked():
    import asyncio

    from friis.tools.guarded import MAX_ATTEMPTS, call_tool

    tries = 0

    async def fails() -> int:
        nonlocal tries
        tries += 1
        raise TimeoutError

    outcome = asyncio.run(call_tool("calculator", fails, retries=9, timeout_s=0.5))
    assert tries == MAX_ATTEMPTS and not outcome.ok and outcome.attempts == MAX_ATTEMPTS
