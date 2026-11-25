import { describe, expect, it, vi } from "vitest";

import { eventStream, failClosed, json, pendingTicket } from "../test/contract";
import { ApiProblem, createApi } from "./client";
import type { QueryEvent } from "./types";

const QUESTION = {
  question: "Is the Global Growth Fund within its concentration limits?",
};

function sse(events: object[]): Response {
  const response = eventStream(
    events.map((event) => `data: ${JSON.stringify(event)}\n\n`),
  );
  response.headers.set("X-Request-ID", "req-1");
  return response;
}

describe("ask", () => {
  it("posts the question with the caller's role and resolves with the answer", async () => {
    const answer = failClosed();
    const fetcher = vi.fn(async () =>
      sse([
        { seq: 1, type: "received", thread_id: null },
        {
          seq: 2,
          type: "routed",
          route: "hybrid",
          risk_level: null,
          decided_by: "rule",
        },
        { seq: 3, type: "answered", response: answer },
      ]),
    );
    const heard: QueryEvent["type"][] = [];
    const api = createApi("http://friis.test/", fetcher);
    const got = await api.ask(QUESTION, "risk_manager", (event) =>
      heard.push(event.type),
    );

    // The answer, and the ID that finds this request in the logs and traces.
    expect(got).toEqual({ response: answer, requestId: "req-1" });
    expect(heard).toEqual(["received", "routed", "answered"]);
    const [url, init] = fetcher.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toBe("http://friis.test/api/v1/queries/stream"); // no doubled slash
    expect(init.method).toBe("POST");
    expect(init.cache).toBe("no-store"); // the browser keeps no reply
    expect(new Headers(init.headers).get("X-FRIIS-Role")).toBe("risk_manager");
    expect(JSON.parse(init.body as string)).toEqual(QUESTION);
  });

  it("fails with the request ID when the run breaks", async () => {
    const fetcher = vi.fn(async () =>
      sse([
        {
          seq: 1,
          type: "failed",
          detail: "Nothing was answered.",
          request_id: "req-7",
        },
      ]),
    );
    const error = await createApi("http://friis.test", fetcher)
      .ask(QUESTION, "cio")
      .catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiProblem);
    expect((error as ApiProblem).requestId).toBe("req-7");
  });

  it("fails when the stream ends without an answer", async () => {
    const fetcher = vi.fn(async () =>
      sse([{ seq: 1, type: "received", thread_id: null }]),
    );
    await expect(
      createApi("http://friis.test", fetcher).ask(QUESTION, "cio"),
    ).rejects.toThrow("The answer stream ended early");
  });
});

describe("errors", () => {
  it("turns problem JSON into an ApiProblem with its title, detail and request ID", async () => {
    const body = {
      title: "Forbidden",
      status: 403,
      detail: "Reviewer role required.",
      request_id: "req-9",
    };
    const fetcher = vi.fn(async () => json(body, 403));
    const error = await createApi("http://friis.test", fetcher)
      .listTickets("portfolio_manager")
      .catch((caught: unknown) => caught);
    expect(error).toMatchObject({
      title: "Forbidden",
      status: 403,
      requestId: "req-9",
    });
    expect((error as ApiProblem).message).toBe(
      "Forbidden: Reviewer role required.",
    );
  });

  it("says FRIIS is not reachable when the connection fails", async () => {
    const fetcher = vi.fn(async () => {
      throw new TypeError("Failed to fetch");
    });
    await expect(
      createApi("http://friis.test", fetcher).version(),
    ).rejects.toThrow("FRIIS is not reachable");
  });

  it("returns the readiness checks even when the service is not ready (503)", async () => {
    const notReady = {
      status: "not_ready",
      checks: { database: "failed: PoolTimeout" },
    };
    const fetcher = vi.fn(
      async () => new Response(JSON.stringify(notReady), { status: 503 }),
    );
    expect(await createApi("http://friis.test", fetcher).readiness()).toEqual(
      notReady,
    );
  });
});

describe("tickets", () => {
  it("lists pending tickets and records a decision", async () => {
    const ticket = pendingTicket();
    const fetcher = vi.fn(async (_url: RequestInfo | URL, init?: RequestInit) =>
      json(
        init?.method === "POST" ? { ...ticket, status: "rejected" } : [ticket],
      ),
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

  it("after login sends the token, not a role header", async () => {
    const fetcher = vi.fn(async (url: string) =>
      url.endsWith("/auth/token")
        ? json({
            access_token: "t-1",
            token_type: "bearer",
            expires_in: 1800,
            role: "cio",
          })
        : json([]),
    );
    const api = createApi(
      "http://friis.test",
      fetcher as unknown as typeof fetch,
    );
    await api.login("cio@example.com", "a long enough password");
    await api.listTickets("portfolio_manager");
    const [, init] = fetcher.mock.calls[1] as unknown as [string, RequestInit];
    const headers = new Headers(init.headers);
    expect(headers.get("Authorization")).toBe("Bearer t-1");
    expect(headers.get("X-FRIIS-Role")).toBeNull();
    api.useToken(null); // signed out: back to the role header
    await api.listTickets("portfolio_manager");
    const [, again] = fetcher.mock.calls[2] as unknown as [string, RequestInit];
    expect(new Headers(again.headers).get("Authorization")).toBeNull();
  });

  it("with Auth0, asks for a fresh token before every request", async () => {
    const config = {
      mode: "auth0",
      auth0: { domain: "t.auth0.com", client_id: "spa", audience: "https://friis-api" },
    };
    const fetcher = vi.fn(async (url: string) =>
      url.endsWith("/auth/config")
        ? json(config)
        : json({ role: "cio", user_id: "auth0|1", email: null }),
    );
    const api = createApi("http://friis.test", fetcher as unknown as typeof fetch);
    expect(await api.loginConfig()).toEqual(config); // asked before anyone has a token

    let issued = 0;
    api.useToken(async () => `token-${++issued}`); // Auth0 renews it when it is due
    expect((await api.me()).role).toBe("cio");
    await api.me();
    const calls = fetcher.mock.calls as unknown as [string, RequestInit][];
    const sent = calls
      .slice(1)
      .map(([, init]) => new Headers(init.headers).get("Authorization"));
    expect(sent).toEqual(["Bearer token-1", "Bearer token-2"]);
  });
});
