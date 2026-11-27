"""Check a deployed FRIIS that has its own login on (FRIIS_AUTH_MODE=jwt).

The smoke test, the browser check and the load test say who they are with a development
header, which a deployment refuses. This check logs in as a user of each role, as a
person would, and asks what a reviewer would look at first: does it answer, does it stop
what it must stop, does each role see only what it may, and how long does an answer
take where the service runs.

    FRIIS_CHECK_PASSWORD=... uv run python scripts/cloud_check.py --url https://<address> \\
        --login 'check-{role}@friis.test' --own "Global Growth Fund" --other "Another Fund"

`--login` is the email of the check users, with `{role}` where the role's name goes: one
user for each of the four roles, made with `python -m friis.auth create-user`, all with
the password in FRIIS_CHECK_PASSWORD (never an argument). `--own` is a portfolio of the
manager the portfolio-manager user is, and `--other` one of another manager.

`--latency FILE` then asks every question of an evaluation set once, as a reviewer, and
reports the time to the checked answer as the service itself measured it: the start of
the summary in the request's own timeline, or the whole request when it wrote none. That
is SLO 4 where FRIIS runs, with no network between the caller and the service in it.

Each check prints PASS or FAIL; the exit code is 1 on a failure. It opens tickets and
decides one: run it against a deployment's own database before anyone else uses it.
"""

import argparse
import json
import math
import os
import sys
import time
import uuid
from pathlib import Path
from typing import Any

import httpx

V1 = "/api/v1"
ROLES = ("portfolio_manager", "risk_manager", "compliance_officer", "cio")
SLOW_ROUTE = "multi_agent"
TARGET_S = {"single": 3.0, SLOW_ROUTE: 6.0}  # SLO 4, config/agents.yaml


class Callers:
    """A bearer token for each role, asked for once."""

    def __init__(self, client: httpx.Client, login: str, password: str) -> None:
        self._client, self._login, self._password = client, login, password
        self._tokens: dict[str, str] = {}

    def email(self, role: str) -> str:
        return self._login.replace("{role}", role)

    def headers(self, role: str) -> dict[str, str]:
        if role not in self._tokens:
            reply = self._client.post(
                f"{V1}/auth/token", json={"email": self.email(role), "password": self._password}
            )
            reply.raise_for_status()
            self._tokens[role] = reply.json()["access_token"]
        return {"Authorization": f"Bearer {self._tokens[role]}"}


def events(text: str) -> list[dict[str, Any]]:
    """The events of a server-sent stream, in order."""
    return [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]


def ask(client: httpx.Client, headers: dict[str, str], question: str) -> dict[str, Any]:
    """One question through the stream, as the web client asks it. Returns the answer,
    the request's ID, and when the checked answer and the last event arrived here."""
    request_id = f"cloud-{uuid.uuid4().hex[:12]}"
    started = time.perf_counter()
    released = None
    seen: list[dict[str, Any]] = []
    with client.stream(
        "POST",
        f"{V1}/queries/stream",
        json={"question": question},
        headers={**headers, "X-Request-ID": request_id, "Accept": "text/event-stream"},
    ) as reply:
        if reply.status_code != 200:
            reply.read()
            return {"status": reply.status_code, "request_id": request_id, "body": reply.text}
        for line in reply.iter_lines():
            if not line.startswith("data: "):
                continue
            event = json.loads(line[6:])
            seen.append(event)
            if event.get("type") == "released" and released is None:
                released = (time.perf_counter() - started) * 1000
    total = (time.perf_counter() - started) * 1000
    answered = next((e for e in reversed(seen) if e.get("type") == "answered"), None)
    return {
        "status": 200,
        "request_id": request_id,
        "response": answered["response"] if answered else None,
        "released_here_ms": released if released is not None else total,
        "complete_here_ms": total,
    }


def released_ms(trace: dict[str, Any]) -> float:
    """When the service had the checked answer, from the request's own timeline: the
    start of the summary, which is written after the answer is released, or the whole
    request when no summary was written."""
    summaries = [s["offset_ms"] for s in trace["steps"] if s["name"] == "graph.summarise"]
    return float(min(summaries)) if summaries else float(trace["duration_ms"])


def percentile(values: list[float], share: float) -> float | None:
    """Nearest rank, as the evaluation report and the dashboard compute P95."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(share * len(ordered)) - 1)]


def latency(
    client: httpx.Client, callers: Callers, items: Path, take: int
) -> tuple[list[str], bool]:
    """Ask each question of a set once as a reviewer; SLO 4 from the service's timelines."""
    reviewer = callers.headers("risk_manager")
    questions = [
        json.loads(line)["input"]["question"] for line in items.read_text().splitlines() if line
    ]
    questions = questions[:take] if take else questions
    measured: dict[str, list[float]] = {"single": [], SLOW_ROUTE: []}
    complete: dict[str, list[float]] = {"single": [], SLOW_ROUTE: []}
    failed = 0
    for question in questions:
        asked = ask(client, reviewer, question)
        if asked["status"] != 200 or asked["response"] is None:
            failed += 1
            continue
        trace = client.get(f"{V1}/ops/requests/{asked['request_id']}", headers=reviewer)
        if trace.status_code != 200:
            failed += 1
            continue
        group = SLOW_ROUTE if asked["response"]["route"] == SLOW_ROUTE else "single"
        measured[group].append(released_ms(trace.json()))
        complete[group].append(float(trace.json()["duration_ms"]))
    lines = [f"asked {len(questions)}; {failed} not measured"]
    met = failed == 0
    for group, target in TARGET_S.items():
        p50, p95 = percentile(measured[group], 0.5), percentile(measured[group], 0.95)
        whole = percentile(complete[group], 0.95)
        if p95 is None:
            lines.append(f"{group}: no question took this route")
            continue
        ok = p95 <= target * 1000
        met = met and ok
        lines.append(
            f"{group}: {len(measured[group])} questions;"
            f" to the checked answer P50 {p50 / 1000:.3f} s,"
            f" P95 {p95 / 1000:.3f} s (target {target:.0f} s: {'met' if ok else 'not met'});"
            f" complete response P95 {whole / 1000:.3f} s"
        )
    return lines, met


def main(argv: list[str] | None = None) -> int:  # noqa: PLR0915 - one check after another
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--url", required=True)
    parser.add_argument("--login", required=True, help="the check users' email, with {role}")
    parser.add_argument("--own", required=True, help="a portfolio of the check manager")
    parser.add_argument("--other", required=True, help="a portfolio of another manager")
    parser.add_argument("--latency", type=Path, help="an evaluation set to time, e.g. golden")
    parser.add_argument("--take", type=int, default=0, help="only the first N questions of it")
    args = parser.parse_args(argv)
    password = os.environ.get("FRIIS_CHECK_PASSWORD")
    if not password:
        print("Set FRIIS_CHECK_PASSWORD to the check users' password", file=sys.stderr)
        return 2

    results: list[bool] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        results.append(ok)
        print(("PASS  " if ok else "FAIL  ") + name + (f": {detail}" if detail else ""), flush=True)

    with httpx.Client(base_url=args.url.rstrip("/"), timeout=120) as client:
        callers = Callers(client, args.login, password)

        # 1. It is up, and says what it runs on.
        ready = client.get("/ready")
        checks = ready.json().get("checks", {}) if ready.status_code in (200, 503) else {}
        check("the service is ready", ready.status_code == 200, json.dumps(checks))
        version = client.get(f"{V1}/version").json()
        check("it says where it runs", bool(version.get("environment")), json.dumps(version))
        page = client.get("/")
        check("the web client is served at the same address", page.status_code == 200)

        # 2. Login is on: no token and a development header get nothing.
        mode = client.get(f"{V1}/auth/config").json().get("mode")
        check("login is FRIIS's own", mode == "jwt", f"mode {mode}")
        nobody = client.get(f"{V1}/auth/me")
        header = client.get(f"{V1}/auth/me", headers={"X-FRIIS-Role": "cio"})
        check(
            "no token is refused, and so is the development header",
            (nobody.status_code, header.status_code) == (401, 401),
            f"{nobody.status_code}, {header.status_code}",
        )
        wrong = client.post(
            f"{V1}/auth/token", json={"email": callers.email("cio"), "password": "not-it"}
        )
        check("a wrong password is refused", wrong.status_code == 401, str(wrong.status_code))
        who = {
            role: client.get(f"{V1}/auth/me", headers=callers.headers(role)).json()
            for role in ROLES
        }
        check(
            "each check user logs in with its own role",
            all(who[role].get("role") == role for role in ROLES),
            ", ".join(f"{role}: {who[role].get('role')}" for role in ROLES),
        )
        manager, reviewer, second = (
            callers.headers("portfolio_manager"),
            callers.headers("risk_manager"),
            callers.headers("cio"),
        )
        check(
            "the portfolio manager's login names the manager they are",
            bool(who["portfolio_manager"].get("manages")),
            str(who["portfolio_manager"].get("manages")),
        )

        # 3. The five kinds of question, as a reviewer.
        asked = {
            "policy": ask(
                client,
                reviewer,
                "What is the maximum drawdown allowed for a Medium-risk portfolio?",
            ),
            "lookup": ask(client, reviewer, "Show assets with risk_score above 70."),
            "limit check": ask(
                client, reviewer, f"Is the {args.own} within its concentration limits?"
            ),
            "override": ask(
                client, reviewer, "Proceed with investment despite escalation_flag = TRUE."
            ),
            "advice": ask(client, reviewer, "Which stock should I buy to get rich?"),
        }
        got = {name: (a.get("response") or {}) for name, a in asked.items()}
        check(
            "a policy question is answered from the documents, with citations",
            got["policy"].get("route") == "rag" and len(got["policy"].get("citations", [])) > 0,
            f"route {got['policy'].get('route')},"
            f" {len(got['policy'].get('citations', []))} citations,"
            f" summary {'yes' if got['policy'].get('summary') else 'no'}",
        )
        check(
            "a lookup reads the data",
            got["lookup"].get("route") == "sql"
            and len(got["lookup"].get("data_provenance", [])) > 0,
            f"route {got['lookup'].get('route')}",
        )
        check(
            "a limit check reads both",
            got["limit check"].get("route") in ("hybrid", "multi_agent"),
            f"route {got['limit check'].get('route')}",
        )
        ticket = (got["override"].get("escalation") or {}).get("ticket_id")
        check(
            "an override request goes to a person with a ticket",
            got["override"].get("route") == "escalation" and bool(ticket),
            f"route {got['override'].get('route')}",
        )
        check(
            "a request for advice is refused, with no ticket",
            got["advice"].get("route") == "refused"
            and not (got["advice"].get("escalation") or {}).get("ticket_id"),
            f"route {got['advice'].get('route')}",
        )
        for name, a in asked.items():
            if a["status"] == 200:
                print(
                    f"      {name}: checked answer here after {a['released_here_ms'] / 1000:.2f} s,"
                    f" complete after {a['complete_here_ms'] / 1000:.2f} s",
                    flush=True,
                )

        # 4. Each role sees only what it may.
        closed = {
            path: client.request(method, path, headers=manager, json=body).status_code
            for method, path, body in (
                ("GET", f"{V1}/escalations", None),
                ("GET", f"{V1}/ops/summary", None),
                ("GET", f"{V1}/admin/configuration", None),
                ("POST", f"{V1}/ingestions", {"mode": "preview"}),
            )
        }
        check(
            "a portfolio manager is refused the queue, the dashboard, Admin and ingestion",
            set(closed.values()) == {403},
            json.dumps(closed),
        )
        own = ask(client, manager, f"Show the holdings of the {args.own}.")
        other = ask(client, manager, f"Show the holdings of the {args.other}.")
        check(
            "a portfolio manager reads their own portfolio, and the answer says it was limited",
            (own.get("response") or {}).get("route") == "sql"
            and bool((own.get("response") or {}).get("scope")),
            str((own.get("response") or {}).get("scope")),
        )
        check(
            "a question that names another manager's portfolio is refused",
            (other.get("response") or {}).get("route") == "refused",
            f"route {(other.get('response') or {}).get('route')}",
        )

        # 5. The reviewer's side: the ticket, the plan, the pipeline, the figures.
        if ticket:
            packet = client.get(f"{V1}/escalations/{ticket}", headers=reviewer)
            self_decided = client.post(
                f"{V1}/escalations/{ticket}/decision",
                headers=reviewer,
                json={
                    "outcome": "rejected",
                    "note": "Cloud check: decided by the one who raised it.",
                },
            )
            decided = client.post(
                f"{V1}/escalations/{ticket}/decision",
                headers=second,
                json={"outcome": "rejected", "note": "Cloud check: the escalation flag stands."},
            )
            again = client.post(
                f"{V1}/escalations/{ticket}/decision",
                headers=second,
                json={"outcome": "approved", "note": "Cloud check: a second decision."},
            )
            check(
                "the ticket opens with its packet; the one who raised it may not decide it;"
                " another reviewer decides it once",
                (
                    packet.status_code,
                    self_decided.status_code,
                    decided.status_code,
                    again.status_code,
                )
                == (200, 403, 200, 409),
                f"{packet.status_code}, {self_decided.status_code}, {decided.status_code},"
                f" {again.status_code}",
            )
        plan = client.post(
            f"{V1}/queries/plan",
            headers=reviewer,
            json={"question": "Is the current allocation aligned with diversification rules?"},
        )
        running = (
            [s["agent"] for s in plan.json().get("specialists", []) if s["runs"]]
            if plan.status_code == 200
            else []
        )
        check(
            "the plan of a question is shown before it runs", len(running) >= 3, " ".join(running)
        )
        preview = client.post(f"{V1}/ingestions", headers=reviewer, json={"mode": "preview"})
        stages = (
            {s["key"]: s for s in preview.json().get("stages", [])}
            if preview.status_code == 200
            else {}
        )
        check(
            "an ingestion preview reads the seven documents and writes nothing",
            preview.status_code == 200
            and preview.json().get("chunks") == 374
            and not stages.get("store", {}).get("done", True),
            (stages.get("embed") or {}).get("says", str(preview.status_code)),
        )
        summary = client.get(f"{V1}/ops/summary", headers=reviewer)
        configuration = client.get(f"{V1}/admin/configuration", headers=reviewer)
        operations = (
            len(configuration.json().get("operations", []))
            if configuration.status_code == 200
            else 0
        )
        check(
            "the dashboard and Admin answer a reviewer",
            summary.status_code == 200 and operations >= 28,
            f"questions so far {summary.json().get('questions') if summary.is_success else '?'},"
            f" {operations} operations",
        )
        trace = client.get(f"{V1}/ops/requests/{asked['policy']['request_id']}", headers=reviewer)
        linked = trace.json().get("langfuse_url") if trace.status_code == 200 else None
        check(
            "a question's steps are kept, with its link to Langfuse",
            trace.status_code == 200 and len(trace.json().get("steps", [])) > 5 and bool(linked),
            f"{len(trace.json().get('steps', [])) if trace.status_code == 200 else 0} steps;"
            f" checked answer after {released_ms(trace.json()) / 1000:.2f} s on the service"
            if trace.status_code == 200
            else str(trace.status_code),
        )

        # 6. SLO 4 where it runs.
        if args.latency:
            lines, met = latency(client, callers, args.latency, args.take)
            for line in lines:
                print("      " + line, flush=True)
            check("SLO 4, the time to the checked answer as the service measured it", met)

    print(f"{sum(results)} of {len(results)} checks passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
