import { describe, expect, it, vi } from "vitest";

import { eventStream, failClosed, json, pendingTicket } from "../test/contract";
import { ApiProblem, createApi } from "./client";
import type { QueryEvent } from "./types";

const QUESTION = { question: "Is the Global Growth Fund within its concentration limits?" };

function sse(events: object[]): Response {
  return eventStream(events.map((event) => `data: ${JSON.stringify(event)}\n\n`));
}

describe("ask", () => {
  it("posts the question with the caller's role and resolves with the answer", async () => {
    const answer = failClosed();
    const fetcher = vi.fn(async () =>
      sse([
        { seq: 1, type: "received", thread_id: null },
        { seq: 2, type: "routed", route: "hybrid", risk_level: null, decided_by: "rule" },
        { seq: 3, type: "answered", response: answer },
      ]),
    );
    const heard: QueryEvent["type"][] = [];
    const api = createApi("http://friis.test/", fetcher);
    const got = await api.ask(QUESTION, "risk_manager", (event) => heard.push(event.type));

    expect(got).toEqual(answer);
    expect(heard).toEqual(["received", "routed", "answered"]);
    const [url, init] = fetcher.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("http://friis.test/api/v1/queries/stream"); // no doubled slash
    expect(init.method).toBe("POST");
    expect(new Headers(init.headers).get("X-FRIIS-Role")).toBe("risk_manager");
    expect(JSON.parse(init.body as string)).toEqual(QUESTION);
  });

  it("fails with the request ID when the run breaks", async () => {
    const fetcher = vi.fn(async () =>
      sse([{ seq: 1, type: "failed", detail: "Nothing was answered.", request_id: "req-7" }]),
    );
    const error = await createApi("http://friis.test", fetcher)
      .ask(QUESTION, "cio")
      .catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiProblem);
    expect((error as ApiProblem).requestId).toBe("req-7");
  });

  it("fails when the stream ends without an answer", async () => {
    const fetcher = vi.fn(async () => sse([{ seq: 1, type: "received", thread_id: null }]));
    await expect(createApi("http://friis.test", fetcher).ask(QUESTION, "cio")).rejects.toThrow(
      "The answer stream ended early",
    );
  });
});

describe("errors", () => {
  it("turns problem JSON into an ApiProblem with its title, detail and request ID", async () => {
    const body = { title: "Forbidden", status: 403, detail: "Reviewer role required.", request_id: "req-9" };
    const fetcher = vi.fn(async () => json(body, 403));
    const error = await createApi("http://friis.test", fetcher)
      .listTickets("portfolio_manager")
      .catch((caught: unknown) => caught);
    expect(error).toMatchObject({ title: "Forbidden", status: 403, requestId: "req-9" });
    expect((error as ApiProblem).message).toBe("Forbidden: Reviewer role required.");
  });

  it("says FRIIS is not reachable when the connection fails", async () => {
    const fetcher = vi.fn(async () => {
      throw new TypeError("Failed to fetch");
    });
    await expect(createApi("http://friis.test", fetcher).version()).rejects.toThrow(
      "FRIIS is not reachable",
    );
  });

  it("returns the readiness checks even when the service is not ready (503)", async () => {
    const notReady = { status: "not_ready", checks: { database: "failed: PoolTimeout" } };
    const fetcher = vi.fn(async () => new Response(JSON.stringify(notReady), { status: 503 }));
    expect(await createApi("http://friis.test", fetcher).readiness()).toEqual(notReady);
  });
});

describe("tickets", () => {
  it("lists pending tickets and records a decision", async () => {
    const ticket = pendingTicket();
    const fetcher = vi.fn(async (_url: RequestInfo | URL, init?: RequestInit) =>
      json(init?.method === "POST" ? { ...ticket, status: "rejected" } : [ticket]),
    );
    const api = createApi("http://friis.test", fetcher);
    expect(await api.listTickets("risk_manager", "pending")).toEqual([ticket]);
    const decided = await api.decide("risk_manager", ticket.ticket_id, {
      outcome: "rejected",
      note: "Needs a current risk assessment first.",
    });
    expect(decided.status).toBe("rejected");
    const urls = fetcher.mock.calls.map((call) => String(call[0]));
    expect(urls).toEqual([
      "http://friis.test/api/v1/escalations?status=pending",
      `http://friis.test/api/v1/escalations/${ticket.ticket_id}/decision`,
    ]);
  });
});
