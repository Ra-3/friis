"""Who may decide an escalation ticket (CR-02, the four-eyes principle, FRIIS-DOC-003 §4).

Two rules, checked before a decision is recorded:

1. **Not your own.** The role that raised the ticket may not decide it. Until JWT login
   (CR-06) the role is the only identity FRIIS has, so this is a role check.
2. **The assigned reviewer, or the CIO.** A ticket goes to the reviewer its trigger
   names (config/policy_limits.yaml). A ticket for Compliance and Legal is decided by a
   compliance officer, not a risk manager. The CIO may decide any ticket.

If the first rule would leave no one (a ticket the CIO raised, assigned only to the CIO's
level), any other reviewer may decide it. A ticket from before the raising role was
kept has only the second rule.
"""

from friis.schemas import REVIEWER_ROLES, EscalationTicket, Role

# Words in a trigger's `goes_to` text, and the role that answers for them.
_ASSIGNEES = {
    "compliance": Role.COMPLIANCE_OFFICER,
    "risk manager": Role.RISK_MANAGER,
    "cro": Role.CIO,
    "board": Role.CIO,
    "investment committee": Role.CIO,
}


def assigned_roles(assigned_to: str) -> set[Role]:
    """The reviewer roles a ticket's assignee text names; any reviewer if it names none."""
    text = assigned_to.lower()
    named = {role for word, role in _ASSIGNEES.items() if word in text}
    return (named | {Role.CIO}) if named else set(REVIEWER_ROLES)


def decision_refused(ticket: EscalationTicket, role: Role) -> str | None:
    """Why this role may not decide this ticket, or None when it may."""
    allowed = assigned_roles(ticket.assigned_to)
    raised_by = ticket.context.get("user_role")
    if raised_by == role.value:
        others = allowed - {role} or (set(REVIEWER_ROLES) - {role})
        names = ", ".join(sorted(r.value.replace("_", " ") for r in others))
        return f"You raised this ticket, so another reviewer must decide it ({names})."
    if role not in allowed:
        names = ", ".join(sorted(r.value.replace("_", " ") for r in allowed))
        return f"This ticket is assigned to {ticket.assigned_to}; it can be decided by: {names}."
    return None
