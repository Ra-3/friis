/**
 * The web client's own API code against a running FRIIS API (Tracker Task 37).
 *
 * Skipped unless FRIIS_E2E_API_URL names the API, so `npm run check` and CI never need
 * one. Run it against a throwaway database, never Neon production: it opens a ticket
 * and decides it.
 *
 *   FRIIS_E2E_API_URL=http://localhost:8000 npx vitest run src/api/client.e2e.test.ts
 */
import { describe, expect, it } from "vitest";

import { ApiProblem, createApi } from "./client";
import type { QueryEvent } from "./types";

const url = process.env.FRIIS_E2E_API_URL ?? "";
const api = createApi(url);

describe.skipIf(!url)("the web client against a running API", () => {
  it("streams an answer: its steps as they happen, then the cited answer", async () => {
    const steps: QueryEvent["type"][] = [];
    const { response: answer, requestId } = await api.ask(
      { question: "What is the allocation limit for the Technology sector?" },
      "portfolio_manager",
      (event) => steps.push(event.type),
    );
    expect(requestId).toBeTruthy(); // CORS exposes it: the ID finds the trace
    expect(steps.at(-1)).toBe("answered");
    expect(steps.length).toBeGreaterThan(1); // progress arrived before the answer
    expect(answer.route).toBe("rag");
    expect(
      (answer.citations ?? []).map((c) => `${c.doc} §${c.section}`),
    ).toContain("FRIIS-DOC-001 §3");
    expect(answer.answer).toContain("25%");
  });

  it("an escalated question opens a ticket that a reviewer sees and decides once", async () => {
    const { response: answer } = await api.ask(
      { question: "Who must approve a $20 million investment?" },
      "portfolio_manager",
    );
    expect(answer.escalation.required).toBe(true);
    const ticketId = answer.escalation.ticket_id ?? "";
    const pending = await api.listTickets("risk_manager", "pending");
    expect(pending.map((t) => t.ticket_id)).toContain(ticketId);

    const decision = {
      outcome: "rejected" as const,
      note: "Web client end-to-end check (Task 37).",
    };
    const decided = await api.decide("risk_manager", ticketId, decision);
    expect(decided.status).toBe("rejected");
    await expect(
      api.decide("risk_manager", ticketId, decision),
    ).rejects.toBeInstanceOf(ApiProblem);
  });

  it("a portfolio manager is refused the review queue", async () => {
    await expect(api.listTickets("portfolio_manager")).rejects.toMatchObject({
      status: 403,
    });
  });

  it("reads the trigger rules the answer sheet explains and the API version", async () => {
    const triggers = await api.triggers();
    expect(triggers.map((t) => t.id)).toEqual([
      "E1",
      "E2",
      "E3",
      "E4",
      "E5",
      "E6",
      "E7",
      "E8",
      "E9",
    ]);
    expect((await api.version()).version).toMatch(/^\d+\.\d+\.\d+/);
  });
});
