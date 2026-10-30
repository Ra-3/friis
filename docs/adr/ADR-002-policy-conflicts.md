# ADR-002: Resolving conflicting policy rules

**Status:** Draft, to be decided in Sprint 2
**Source:** [Project Approach Document](../FRIIS_Project_Approach_Document.md), section 8

## Decision

When documents give different rules, the strictest applicable limit wins, every source is cited, and the answer is escalated to the Risk Manager (trigger E8).

## Conflicts and proposed rules

| ID | Topic | Conflict | Proposed rule |
| --- | --- | --- | --- |
| P1 | Single-holding limit | DOC-001: 10%, 5% for High risk; DOC-002: 5/8/12% by portfolio category; DOC-007: 12% down to 2% by tier | Strictest applicable limit; cite all |
| P2 | Sector cap, Medium-risk portfolios | DOC-001 and DOC-005: below 25%; DOC-002: 20% | Sector cap, then category cap; strictest wins |
| P3 | Risk tier bands | DOC-007 table: five tiers; DOC-007 chart: three bands; generator: three other bands | Use the five-tier table |
| P4 | Auto-approval | DOC-007 chart: auto-approve scores 0–50; DOC-007 §3 and DOC-001 §8 limit it | FRIIS approves nothing |
| P5 | Escalation flag threshold | DOC-007: score above 70; Tier 4 starts at 66; generator uses 80 | Flag from 66; regenerate data |
| P6 | Breach notice time | DOC-007: 2 hours above 70; DOC-002: 48 hours | 2 hours above 70, otherwise 48 |
| P7 | Approval authority | DOC-003: by deal size; DOC-007: by score and size | Require the higher approver |

## Consequences

- [`config/policy_limits.yaml`](../../config/policy_limits.yaml) stores each document's values as written, tagged with the clause; it does not pre-resolve conflicts.
- `tools.limit_check` returns every applicable limit, strictest first, and flags `sources_disagree` when some pass and others fail. `tools.approval_route` takes the higher approver.
- Conflicting answers always reach a person, which costs some autonomy but keeps escalation recall at 100%.
