import type { Role, Route } from "./api/types";

export const ROLES: { value: Role; label: string }[] = [
  { value: "portfolio_manager", label: "Portfolio manager" },
  { value: "risk_manager", label: "Risk manager" },
  { value: "compliance_officer", label: "Compliance officer" },
  { value: "cio", label: "Chief investment officer" },
];

/** Only these roles may open and decide sign-off tickets (the API enforces it too). */
export const REVIEWERS: ReadonlySet<Role> = new Set(["risk_manager", "compliance_officer", "cio"]);

/** What a protected view is, for whoever has one (ADR-016): said beside their role. */
export const PROTECTED_VIEW_SAYS =
  "You read and ask as a Chief Investment Officer. Deciding a ticket and running the ingestion are for a reviewer with a full role.";

export function isRole(value: unknown): value is Role {
  return ROLES.some((role) => role.value === value);
}

/** What FRIIS read to answer, in a reader's words. */
export const ROUTE_LABELS: Record<Route, string> = {
  rag: "Policy documents",
  sql: "Portfolio data",
  hybrid: "Policy documents and portfolio data",
  multi_agent: "Full risk review",
  escalation: "Handed to a person",
  refused: "Refused",
};
