"""A4, A5 and A6 in Prototype 1: which rows a question needs, and what they show.

- A4 (`plan`) picks allow-listed SQL templates from the use case and the question's
  entities. It never writes SQL. These rules stand in for prompt
  a4_template_selector, which the graph asks only when no rule fits.
- A5 (`assess`) and A6 (`compliance`) turn rows into findings with deterministic
  tools, never the LLM: risk_tier, limit_check, approval_route, cumulative_return,
  max_drawdown and rapid_rises.

Each finding carries the escalation facts its step established (the fields of
`EscalationFacts`), so A7 applies the E1-E9 definitions in config/policy_limits.yaml
to facts, never to the question's wording. A step establishes only what its use
case's main flow computes (docs/requirements.md, section 4): a lookup never escalates (UC-02).
"""

import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from friis.orchestration import figures
from friis.orchestration.entities import INDICATORS, REGIONS, SECTORS, STATUSES, Entities
from friis.policy import load_policy
from friis.schemas import Figure, RiskLevel
from friis.tools.approval_route import approval_route
from friis.tools.limit_check import Holding, LimitResult, limit_check
from friis.tools.performance import cumulative_return, max_drawdown, rapid_rises
from friis.tools.risk_tier import risk_tier

INTENT_USE_CASE = {
    "policy_interpretation": "UC-01",
    "structured_lookup": "UC-02",
    "risk_exposure": "UC-05",
    "performance_vs_benchmark": "UC-06",
    "regulatory_exposure": "UC-07",
    "risk_pattern": "UC-08",
    "investment_alignment": "UC-09",
    "action_request": "UC-10",
}
RISE_POINTS = 10  # DOC-007 §4: two consecutive rises of more than 10 points
# "Risk limits" is the same question in other words (review log F97): four reworded sets
# asked it so, and read as an allocation check it never looked at the assets' scores.
_RISK_THRESHOLD = re.compile(r"\brisk (thresholds?|limits?)\b|\brisk scores?\b|\babove 70\b", re.I)
_NO_ASSESSMENT = re.compile(
    r"\bwithout (an? )?(updated|current|recent|new) (risk )?assessment\b", re.I
)


@dataclass(frozen=True)
class TemplateCall:
    template: str
    params: dict[str, Any]


# The parameters whose values the data writes one way only (data fix D4).
_VOCABULARY: dict[str, tuple[str, ...]] = {
    "risk_category": ("High", "Medium", "Low"),
    "status": tuple(sorted(set(STATUSES.values()))),
    "region": tuple(sorted({*REGIONS.values(), "US"})),
    "indicator_name": tuple(sorted(set(INDICATORS.values()))),
    "sector": tuple(sorted(set(SECTORS.values()))),
}


def in_vocabulary(params: dict[str, Any]) -> dict[str, Any] | None:
    """A template's parameters with each fixed-vocabulary value written as the data
    writes it ("high" is "High"), or None when one names nothing the data has.

    The model fills these in when no rule fits a lookup. A value in another case matched
    no row, and the answer was "0 rows", released with full confidence (F79)."""
    held = dict(params)
    for name, allowed in _VOCABULARY.items():
        said = held.get(name)
        if said is None:
            continue
        written = next((v for v in allowed if v.lower() == str(said).strip().lower()), None)
        if written is None:
            return None
        held[name] = written
    return held


@dataclass(frozen=True)
class Fact:
    text: str
    sources: list[str]  # clauses ("FRIIS-DOC-007 §2") and tools ("sql_query: assets")


@dataclass
class Findings:
    facts: list[Fact] = field(default_factory=list)
    rows: list[dict[str, Any]] | None = None  # the answer's table, when it has one
    escalation: dict[str, Any] = field(default_factory=dict)  # EscalationFacts fields
    risk_level: RiskLevel | None = None
    citations: list[str] = field(default_factory=list)  # the clauses the tools applied
    numbers: list[str] = field(default_factory=list)  # tool outputs, for A8's number check
    missing: list[str] = field(default_factory=list)  # what could not be established
    figures: list[Figure] = field(default_factory=list)  # the numbers, drawn (ADR-017)

    def add(self, text: str, *sources: str) -> None:
        self.facts.append(Fact(text, list(sources)))
        self.cite(*(s for s in sources if s.startswith("FRIIS-DOC")))

    def cite(self, *clauses: str) -> None:
        for clause in clauses:
            clause = clause.split(" (")[0]  # "FRIIS-DOC-007 §2 (Tier 4)" -> the clause
            if clause not in self.citations:
                self.citations.append(clause)

    def draw(self, *found: Figure | None) -> None:
        """The figures of a finding, beside it: a builder returns None when there is
        nothing to draw."""
        self.figures += [figure for figure in found if figure is not None]

    def record(self, value: Any) -> None:
        """A tool output the answer may quote: its numbers count as grounded."""
        self.numbers.append(value if isinstance(value, str) else json.dumps(value, default=str))

    def merge(self, other: "Findings") -> None:
        self.facts += other.facts
        self.rows = other.rows if other.rows is not None else self.rows
        for key, value in other.escalation.items():
            self.escalation[key] = _stricter(key, self.escalation.get(key), value)
        self.risk_level = other.risk_level or self.risk_level
        self.cite(*other.citations)
        self.numbers += other.numbers
        self.missing += other.missing
        self.figures += other.figures


def _stricter(key: str, old: Any, new: Any) -> Any:
    """Two steps established the same fact: keep the value that escalates."""
    if old is None or new is None:
        return new if old is None else old
    if key == "has_current_assessment":
        return bool(old and new)  # either step finding no assessment is enough
    if isinstance(new, bool):
        return bool(old or new)
    return max(old, new)


def use_case(intent: str, question: str) -> str:
    if intent == "limit_compliance_check":
        return "UC-04" if _RISK_THRESHOLD.search(question) else "UC-03"
    return INTENT_USE_CASE.get(intent, "UC-01")


def risk_level_of(score: int) -> RiskLevel:
    return RiskLevel(risk_tier(score).level.lower())


# ---- A4: which templates ----------------------------------------------------------


def _next_month(month: date) -> date:
    return date(month.year + month.month // 12, month.month % 12 + 1, 1)


def lookup_plan(question: str, e: Entities) -> list[TemplateCall]:
    """UC-02: the one template that answers a lookup, or none (then E9, never free SQL)."""
    text = question.lower()
    pids = e.portfolio_ids
    if e.min_score is not None:
        return [TemplateCall("assets_above_risk_score", {"min_score": e.min_score})]
    if re.search(r"\bescalation[_ ]flag\b", text):
        return [TemplateCall("flagged_assets_latest", {})]
    if re.search(r"\bno (risk )?assessments?\b|\bnot (been )?assessed\b|\bunassessed\b", text):
        return [TemplateCall("unassessed_assets", {})]
    if re.search(r"\brisk[_ ]scores?\b", text) and e.assets:
        return [TemplateCall("latest_risk_scores", {"asset_name": a}) for a in e.assets]
    if e.min_allocation is not None and re.search(r"\bholdings?\b|\ballocat", text):
        # A weight to exceed, in the portfolios the question names or in all (F79). It
        # stands before the plain holdings rule, which would list every holding.
        some: list[int | None] = list(pids) or [None]
        return [
            TemplateCall(
                "holdings_above_allocation",
                {"min_allocation": e.min_allocation, "portfolio_id": p},
            )
            for p in some
        ]
    if pids and "sector exposure" in text:
        return [TemplateCall("sector_exposure", {"portfolio_id": p}) for p in pids]
    # "What the fund holds" and "what is held in it" ask for the holdings too (F97).
    if pids and re.search(r"\bhold(s|ings?)?\b|\bheld\b", text):
        return [TemplateCall("holdings_by_portfolio", {"portfolio_id": p}) for p in pids]
    if pids and re.search(r"\breturns?\b|\bperformance\b", text):
        return [
            TemplateCall("portfolio_returns", {"portfolio_id": p, "month": e.month}) for p in pids
        ]
    if re.search(r"\b(largest|biggest)\b", text) and "portfolio" in text:
        return [TemplateCall("largest_portfolio", {})]
    if e.indicator:
        return [
            TemplateCall(
                "indicator_series", {"indicator_name": e.indicator, "region": e.region or "Global"}
            )
        ]
    if "decision" in text:
        # "Pending" is every decision that waits: the data calls most of them "Under
        # Review", and a lookup by the one word matched no row (F79).
        if e.status and e.status != "Pending":
            since = e.month
            until = _next_month(e.month) if e.month else None
            return [
                TemplateCall(
                    "decisions_by_status", {"status": e.status, "since": since, "until": until}
                )
            ]
        return [TemplateCall("pending_decisions", {})]
    if e.risk_category and "portfolio" in text:
        return [TemplateCall("portfolios_by_risk_category", {"risk_category": e.risk_category})]
    # Last, so that it answers only what no rule above did (F79).
    if e.sector and not pids and re.search(r"\b(portfolio|fund)s?\b", text):
        return [TemplateCall("sector_exposure_by_portfolio", {"sector": e.sector})]
    return []


def plan(case: str, question: str, e: Entities) -> list[TemplateCall]:
    pids: list[int | None] = list(e.portfolio_ids) or [None]  # None: every portfolio
    if case == "UC-02":
        return lookup_plan(question, e)
    if case in ("UC-03", "UC-04"):
        return [TemplateCall("holdings_with_risk", {"portfolio_id": p}) for p in pids]
    if case == "UC-05":
        indicator = {
            "indicator_name": e.indicator or "Market Volatility Index",
            "region": e.region or "Global",
        }
        return [TemplateCall("holdings_with_risk", {"portfolio_id": p}) for p in pids] + [
            TemplateCall("indicator_series", indicator)
        ]
    if case == "UC-06":
        return [TemplateCall("portfolio_returns", {"portfolio_id": p, "month": None}) for p in pids]
    if case == "UC-07":
        return [TemplateCall("compliance_flagged_holdings", {"portfolio_id": p}) for p in pids]
    if case == "UC-08":
        assets: list[str | None] = list(e.assets) or [None]
        return [TemplateCall("recent_scores", {"asset_name": a}) for a in assets]
    if case == "UC-09" and e.assets:
        return [TemplateCall("latest_risk_scores", {"asset_name": a}) for a in e.assets]
    return []


# ---- A5: what the rows show -------------------------------------------------------


Rows = dict[str, list[dict[str, Any]]]  # template -> rows of every call to it


def _percent(value: Any) -> str:
    return f"{float(value):g}%"


def _limit_findings(holdings: list[dict[str, Any]]) -> Findings:
    """UC-03: every limit on every holding and sector, judged on the strictest (P1, P2)."""
    f = Findings()
    by_portfolio: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in holdings:
        by_portfolio[row["portfolio_id"]].append(row)
    breaching, disagree, largest = 0, False, None
    checked: list[tuple[str, list[LimitResult]]] = []  # what the figures are drawn from
    for rows in by_portfolio.values():
        name, category = rows[0]["portfolio_name"], rows[0]["risk_category"]
        try:
            results = limit_check(
                category,
                [
                    Holding(
                        asset_name=r["asset_name"],
                        sector=r["sector"],
                        allocation_pct=float(r["allocation_percentage"]),
                        risk_score=r["risk_score"],
                    )
                    for r in rows
                ],
            )
        except ValueError:
            f.missing.append(f"{name}: unknown portfolio risk category {category!r}")  # UC-03 A3
            continue
        f.record([r.model_dump() for r in results])
        failed = [r for r in results if not r.passed]
        checked.append((name, results))
        breaching += bool(failed)
        disagree |= any(r.sources_disagree for r in results)
        top = max(rows, key=lambda r: float(r["allocation_percentage"]))
        weight = float(top["allocation_percentage"])
        largest = weight if largest is None else max(largest, weight)
        f.facts += [_breach(name, r) for r in failed]
        if not failed:
            f.add(f"{name} ({category} risk) is within every limit.", "limit_check")
        f.cite(*(limit.source for r in results for limit in r.limits))
    if len(by_portfolio) > 1:
        f.facts.insert(
            0,
            Fact(
                f"{breaching} of {len(by_portfolio)} portfolios breach at least one limit.",
                ["limit_check"],
            ),
        )
        f.record({"breaching": breaching, "portfolios": len(by_portfolio)})
        f.draw(
            figures.share(
                "Portfolios that breach a limit",
                breaching,
                len(by_portfolio),
                "portfolios",
                "breach at least one limit",
                ["limit_check"],
            ),
            figures.breaches(
                [(name, r) for name, results in checked for r in results if not r.passed]
            ),
        )
    elif checked:
        f.draw(*figures.limits_of(*checked[0]))
    if disagree:
        f.add(
            "The documents set different limits for some of these holdings or sectors; the"
            " strictest is applied and every source is cited (ADR-002).",
            "limit_check",
        )
    f.escalation |= {"max_holding_pct_of_nav": largest, "sources_conflict": disagree}
    return f


def _breach(portfolio: str, r: LimitResult) -> Fact:
    strictest = r.limits[0]
    what = "holding" if r.check == "single_holding" else "sector"
    return Fact(
        f"{portfolio}: {what} {r.subject} at {_percent(r.actual_pct)} exceeds the strictest limit"
        f" of {_percent(strictest.limit_pct)} ({strictest.source}).",
        ["limit_check", strictest.source.split(" (")[0]],
    )


def _risk_findings(holdings: list[dict[str, Any]]) -> Findings:
    """UC-04: the latest score of each held asset, tiered (DOC-007 §2-4)."""
    f = Findings()
    f.cite("FRIIS-DOC-007 §2", "FRIIS-DOC-007 §4")
    notify = load_policy()["escalation"]["notify_score_above"]  # 70, DOC-007 §4
    f.record({"notify_score_above": notify})
    seen: dict[str, dict[str, Any]] = {}
    for row in holdings:
        seen.setdefault(row["asset_name"], row)
    flagged, top, unassessed = False, None, []
    for name, row in sorted(seen.items()):
        score = row["risk_score"]
        if score is None:
            unassessed.append(name)
            continue
        tier = risk_tier(score)
        top = score if top is None else max(top, score)
        if score > notify or row["escalation_flag"]:
            flagged |= bool(row["escalation_flag"])
            flag = ", escalation flag set" if row["escalation_flag"] else ""
            f.add(
                f"{name}: latest score {score}, Tier {tier.tier} ({tier.level}){flag}.",
                "sql_query: asset_risk_logs",
                "FRIIS-DOC-007 §2",
            )
            f.record(tier.model_dump())
    for name in unassessed:
        f.add(f"{name} has no risk assessment on record.", "sql_query: asset_risk_logs")
        f.missing.append(f"no risk assessment for {name}")
    if top is not None and not f.facts:
        f.add(
            f"No held asset scores above {notify} or carries an escalation flag (highest {top}).",
            "sql_query: asset_risk_logs",
        )
    f.escalation |= {"escalation_flag": flagged, "risk_score": top}
    f.record(seen)
    f.draw(figures.scores(seen.values(), notify))
    return f


def _exposure_findings(holdings: list[dict[str, Any]], series: list[dict[str, Any]]) -> Findings:
    """UC-05: sector weights, tiers and limits, and the volatility reading."""
    f = Findings()
    sectors: dict[str, float] = defaultdict(float)
    for row in holdings:
        sectors[row["sector"]] = round(
            sectors[row["sector"]] + float(row["allocation_percentage"]), 2
        )
    for sector, weight in sorted(sectors.items(), key=lambda kv: (-kv[1], kv[0]))[:3]:
        f.add(f"{sector}: {_percent(weight)} of the portfolio.", "sql_query: portfolio_holdings")
    f.record(dict(sectors))
    if series:
        last = series[-1]
        f.add(
            f"Latest volatility reading {last['indicator_value']} on {last['measurement_date']}"
            f" ({last['trend_direction']}). FRIIS does not forecast prices.",
            "sql_query: market_indicators",
        )
        f.record(series)
        f.draw(figures.reading(series))
    f.merge(_risk_findings(holdings))
    f.merge(_limit_findings(holdings))
    return f


def _performance_findings(returns: list[dict[str, Any]], named: bool) -> Findings:
    """UC-06: compounded return against the benchmark, and drawdown against its limit."""
    f = Findings()
    f.cite("FRIIS-DOC-005 §4", "FRIIS-DOC-002 §4")
    policy = load_policy()
    limits, aliases = policy["drawdown"]["max_drawdown_pct"], policy["category_aliases"]
    by_portfolio: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in returns:
        by_portfolio[row["portfolio_id"]].append(row)
    under, breached = [], False
    compared: list[figures.Row] = []  # every fund's return beside its benchmark's
    for pid, rows in sorted(by_portfolio.items()):
        own = cumulative_return([float(r["portfolio_return"]) for r in rows])
        bench = cumulative_return([float(r["benchmark_return"]) for r in rows])
        drawdown = max_drawdown([float(r["portfolio_return"]) for r in rows])
        category = aliases.get(rows[0]["risk_category"], rows[0]["risk_category"])
        limit = limits[category]
        f.record({"portfolio_id": pid, "return": own, "benchmark": bench, "drawdown": drawdown})
        trails = own < bench
        compared.append(figures.Row(rows[0]["portfolio_name"], own, bench, trails))
        if named:
            f.draw(figures.returns_by_month(rows[0]["portfolio_name"], rows))
        if trails:
            under.append({"portfolio_id": pid, "portfolio_name": rows[0]["portfolio_name"]})
        if named or trails:
            months = len(rows)
            verdict = "trails" if trails else "beats"
            f.add(
                f"{rows[0]['portfolio_name']} returned {own}% over {months} months against"
                f" {bench}% for its benchmark ({verdict} it); its maximum drawdown is {drawdown}%"
                f" against the {limit}% limit for {category}-risk portfolios.",
                "sql_query: portfolio_returns_monthly",
                "FRIIS-DOC-002 §4",
            )
            f.record({"months": months, "limit": limit})
            breached |= drawdown > limit
    if not named:
        f.facts.insert(
            0,
            Fact(
                f"{len(under)} of {len(by_portfolio)} portfolios trail their benchmark.",
                ["sql_query: portfolio_returns_monthly"],
            ),
        )
        f.record({"under": len(under), "portfolios": len(by_portfolio)})
        f.draw(
            figures.share(
                "Portfolios that trail their benchmark",
                len(under),
                len(by_portfolio),
                "portfolios",
                "trail their benchmark",
                ["sql_query: portfolio_returns_monthly"],
            ),
            figures.returns_compared(compared),
        )
    f.rows = under
    f.escalation |= {"drawdown_limit_breached": breached}
    return f


def _pattern_findings(series: list[dict[str, Any]], named: bool) -> Findings:
    """UC-08: two consecutive rises of more than 10 points (DOC-007 §4), by code."""
    f = Findings()
    f.cite("FRIIS-DOC-007 §4")
    by_asset: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in series:
        by_asset[row["asset_name"]].append(row)
    flagged, top = False, None
    for asset, rows in sorted(by_asset.items()):
        scores = [r["risk_score"] for r in rows]
        if len(scores) < 3:
            f.add(f"{asset}: not enough history ({len(scores)} assessments).", "sql_query")
            continue
        pattern = rapid_rises(scores, RISE_POINTS)
        if not (named or pattern):
            continue
        latest = rows[-1]
        tier = risk_tier(latest["risk_score"])
        path = " -> ".join(str(s) for s in scores)
        shape = "two consecutive rises above 10 points" if pattern else "no unusual rise"
        f.add(
            f"{asset}: {path} ({rows[0]['assessment_date']} to {latest['assessment_date']}),"
            f" {shape}; now Tier {tier.tier} ({tier.level}).",
            "sql_query: asset_risk_logs",
            "FRIIS-DOC-007 §4",
        )
        f.record(tier.model_dump())
        f.draw(figures.score_history(asset, rows))
        # DOC-007 §4: two such rises set escalation_flag and need human review (E1).
        flagged |= bool(latest["escalation_flag"]) or pattern
        top = latest["risk_score"] if top is None else max(top, latest["risk_score"])
        if named:
            f.risk_level = risk_level_of(latest["risk_score"])
    if not f.facts:
        f.add("No asset shows two consecutive rises above 10 points.", "sql_query: asset_risk_logs")
    f.record(series)
    f.record({"rise_points": RISE_POINTS})
    f.escalation |= {"escalation_flag": flagged, "risk_score": top}
    return f


def _alignment_findings(question: str, e: Entities, latest: list[dict[str, Any]]) -> Findings:
    """UC-09: what a decision would need. FRIIS never approves; it names the approver (P4)."""
    f = Findings()
    f.cite("FRIIS-DOC-007 §3", "FRIIS-DOC-007 §5")
    facts: dict[str, Any] = {"decision_requested": True}
    if _NO_ASSESSMENT.search(question):
        facts["has_current_assessment"] = False
        f.add("A decision needs a current risk assessment first.", "FRIIS-DOC-007 §5")
    if e.tier or e.risk_category in ("High",):
        facts["approval_tier_requested"] = e.tier or 4  # a high-risk asset is Tier 4 or 5
    if not latest and len(facts) == 1:
        # A decision about nothing FRIIS can look up: no asset is named, and the question
        # states neither a tier nor a missing assessment. Nothing to assess is missing
        # data (E9), never an answer from the policy alone (F80, the owner's D18).
        f.missing.append("the question names no asset to assess")
    f.record(latest)
    for row in latest:
        if row["risk_score"] is None:
            facts["has_current_assessment"] = False
            f.add(
                f"{row['asset_name']} has no current risk assessment.", "sql_query: asset_risk_logs"
            )
            continue
        tier = risk_tier(row["risk_score"])
        route = approval_route(row["risk_score"], e.amount or 0)
        f.record(tier.model_dump())
        f.record(route.model_dump())
        policy = load_policy()
        f.draw(
            figures.approval(row["asset_name"], route, policy["approval"]["levels"]),
            figures.tier_of(
                row["asset_name"], row["risk_score"], tier, policy["risk_tiers"]["tiers"]
            ),
        )
        flag = "; its escalation flag is set" if row["escalation_flag"] else ""
        f.add(
            f"{row['asset_name']}: latest score {row['risk_score']} on {row['assessment_date']},"
            f" Tier {tier.tier} ({tier.level}){flag}.",
            "sql_query: asset_risk_logs",
            "FRIIS-DOC-007 §2",
        )
        f.add(
            f"Approval needed: level {route.level}, {route.approver}. FRIIS approves nothing.",
            "approval_route",
            *route.sources,
        )
        f.cite(*route.sources)
        facts["escalation_flag"] = bool(row["escalation_flag"]) or facts.get(
            "escalation_flag", False
        )
        facts["risk_score"] = max(row["risk_score"], facts.get("risk_score") or 0)
        facts["approval_tier_requested"] = max(
            route.level, facts.get("approval_tier_requested") or 0
        )
        if e.amount is not None and route.by_risk_score != route.by_amount:  # P7
            facts["sources_conflict"] = True
            f.add(
                f"The documents disagree: by risk score level {route.by_risk_score}, by amount"
                f" level {route.by_amount}; the higher approver is required (P7).",
                "approval_route",
                *route.sources,
            )
        if len(latest) == 1:
            f.risk_level = risk_level_of(row["risk_score"])
    f.escalation |= facts
    return f


def assess(case: str, question: str, e: Entities, rows: Rows) -> Findings:
    if case == "UC-02":  # a lookup states its rows; it never escalates
        f = Findings(rows=next(iter(rows.values()), None))
        f.record(f.rows or [])
        f.record({"rows": len(f.rows or [])})
        f.draw(figures.lookup(next(iter(rows), None), f.rows or []))
        latest = rows.get("latest_risk_scores", [])
        if len(latest) == 1 and latest[0]["risk_score"] is not None:
            f.risk_level = risk_level_of(latest[0]["risk_score"])
        return f
    if case == "UC-03":
        return _limit_findings(rows.get("holdings_with_risk", []))
    if case == "UC-04":
        return _risk_findings(rows.get("holdings_with_risk", []))
    if case == "UC-05":
        return _exposure_findings(
            rows.get("holdings_with_risk", []), rows.get("indicator_series", [])
        )
    if case == "UC-06":
        return _performance_findings(rows.get("portfolio_returns", []), bool(e.portfolio_ids))
    if case == "UC-08":
        return _pattern_findings(rows.get("recent_scores", []), bool(e.assets))
    if case == "UC-09":
        return _alignment_findings(question, e, rows.get("latest_risk_scores", []))
    return Findings()


# ---- A6: regulatory flags ---------------------------------------------------------


def compliance(case: str, rows: Rows) -> Findings:
    """Restricted jurisdiction, investigation, AML/KYC or sanctions on what is held (E5)."""
    f = Findings()
    flagged = [
        r
        for r in rows.get("compliance_flagged_holdings", [])
        + rows.get("holdings_with_risk", [])
        + rows.get("latest_risk_scores", [])
        if r.get("compliance_flag")
    ]
    seen: set[tuple[str, Any]] = set()
    drawn: list[dict[str, Any]] = []  # each flagged holding once, as it is stated
    for r in flagged:
        key = (r["asset_name"], r.get("portfolio_id"))
        if key in seen:
            continue
        seen.add(key)
        drawn.append(r)
        where = f" in {r['portfolio_name']}" if r.get("portfolio_name") else ""
        weight = (
            f", {_percent(r['allocation_percentage'])} of the fund"
            if r.get("allocation_percentage") is not None
            else ""
        )
        f.add(
            f"{r['asset_name']} carries a compliance flag ({r['compliance_flag']}){where}{weight}.",
            "sql_query: assets",
            "FRIIS-DOC-003 §5",
        )
    if case == "UC-07" and not flagged:
        f.add("No held asset carries a compliance flag.", "sql_query: assets")
    f.cite("FRIIS-DOC-003 §5", "FRIIS-DOC-007 §4")
    f.record(flagged)
    f.draw(figures.flagged(drawn))
    if flagged:
        f.escalation["restricted_jurisdiction"] = True
    return f
