# ADR-002: Resolving conflicting policy rules

Status: Accepted · Sprint 2, accepted Nov 12, 2026 · accepted by the owner as the project's decision-maker on Nov 27 (open item D2); no mentor signed it
**Source:** the Project Approach Document of Oct 30, now part of the [requirements](../requirements.md), section 8

## Decision

When documents give different rules:
- the strictest applicable limit wins;
- every source is cited;
- the answer is escalated to the Risk Manager (trigger E8).

FRIIS never chooses between the documents silently, and it never approves anything.

## Conflicts and rules

| ID | Topic | Conflict | Rule | Where it is enforced |
| --- | --- | --- | --- | --- |
| P1 | Single-holding limit | DOC-001: 10%, or 5% for High risk. DOC-002: 5/8/12% by portfolio category. DOC-007: 12% down to 2% by tier | Strictest applicable limit; cite all | `tools.limit_check`: every limit, strictest first |
| P2 | Sector cap, Medium-risk portfolios | DOC-001 and DOC-005: below 25%. DOC-002: 20% | Sector cap, then category cap; strictest wins | `tools.limit_check` |
| P3 | Risk-tier bands | DOC-007 table: five tiers. DOC-007 chart: three bands. Data generator: three other bands | Use the five-tier table | `tools.risk_tier`; the generator's bands are replaced by data fix D4 (Task 17) |
| P4 | Auto-approval | DOC-007 chart: auto-approve scores 0–50. DOC-007 §3 and DOC-001 §8 limit it | FRIIS approves nothing | No approval endpoint exists; only people decide tickets |
| P5 | Escalation-flag threshold | DOC-007: score above 70. Tier 4 starts at 66. The generator uses 80 | Flag from 66; regenerate the data | Triggers E1/E2; the data is regenerated with this threshold by data fix D6 (Task 17) |
| P6 | Breach-notice time | DOC-007: 2 hours above 70. DOC-002: 48 hours | 2 hours above 70, otherwise 48 | The escalation context packet carries the deadline |
| P7 | Approval authority | DOC-003: by deal size. DOC-007: by score and size | Require the higher approver | `tools.approval_route` |

## Consequences

- [`config/policy_limits.yaml`](../../config/policy_limits.yaml) stores each document's values as written, tagged with the clause. It does not pre-resolve conflicts, so a change to one document changes one line.
- `tools.limit_check` returns every applicable limit, strictest first, and flags `sources_disagree` when some pass and others fail; that raises E8. `tools.approval_route` takes the higher approver.
- Conflicting answers always reach a person. That costs some autonomy but keeps escalation recall at 100% (SLO 12). `friis-conflicts-v1` (10 items, [datasets plan](../evaluation.md)) tests each conflict.
