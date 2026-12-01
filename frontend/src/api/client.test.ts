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

  it("says the API is older than the page when it has no such address, and how to fix it", async () => {
    // Found on Nov 25: the API had been started before the operations endpoints were
    // written, and the dashboard showed only "Not Found. Not Found".
    const missing = { title: "Not Found", status: 404, detail: "Not Found", request_id: "req-1" };
    const fetcher = vi.fn(async () => json(missing, 404));
    const error = await createApi("http://friis.test", fetcher)
      .opsSummary("risk_manager")
      .catch((caught: unknown) => caught);
    expect(error).toMatchObject({ title: "The API is older than this page", status: 404, requestId: "req-1" });
    expect((error as ApiProblem).detail).toBe(
      "The API at http://friis.test does not have this part yet. Restart it (./start.sh), then reload this page.",
    );
  });

  it("keeps the API's own words when it has the address and not the thing asked for", async () => {
    const gone = { title: "Not Found", status: 404, detail: "No request ops-9 in this server's memory." };
    const fetcher = vi.fn(async () => json(gone, 404));
    const error = await createApi("http://friis.test", fetcher)
      .opsTrace("risk_manager", "ops-9")
      .catch((caught: unknown) => caught);
    expect(error).toMatchObject({ title: "Not Found", detail: "No request ops-9 in this server's memory." });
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

describe("the operations dashboard's calls", () => {
  it("reads the summary, the requests, one trace and the log as the caller's role", async () => {
    const fetcher = vi.fn(async () => json([]));
    const api = createApi("http://friis.test", fetcher);
    await api.opsSummary("risk_manager");
    await api.opsRequests("risk_manager");
    await api.opsTrace("risk_manager", "req 1/2");
    await api.opsLogs("cio", "error");
    const calls = fetcher.mock.calls as unknown as [string, RequestInit][];
    expect(calls.map(([url]) => url)).toEqual([
      "http://friis.test/api/v1/ops/summary",
      "http://friis.test/api/v1/ops/requests?limit=100",
      "http://friis.test/api/v1/ops/requests/req%201%2F2", // an ID never becomes a path
      "http://friis.test/api/v1/ops/logs?level=error&limit=200",
    ]);
    expect(new Headers(calls[3]![1].headers).get("X-FRIIS-Role")).toBe("cio");
  });

  it("reads the Admin page's two views as the caller's role, and the policy numbers as anyone", async () => {
    const fetcher = vi.fn(async () => json({}));
    const api = createApi("http://friis.test", fetcher);
    await api.adminConfiguration("compliance_officer");
    await api.adminData("cio");
    await api.policyLimits();
    const calls = fetcher.mock.calls as unknown as [string, RequestInit][];
    expect(calls.map(([url]) => url)).toEqual([
      "http://friis.test/api/v1/admin/configuration",
      "http://friis.test/api/v1/admin/data",
      "http://friis.test/api/v1/policy/limits",
    ]);
    expect(new Headers(calls[0]![1].headers).get("X-FRIIS-Role")).toBe("compliance_officer");
    expect(new Headers(calls[2]![1].headers).get("X-FRIIS-Role")).toBeNull(); // open to every caller
  });

  it("hands each event of the live feed to the caller until the feed ends", async () => {
    const events = [
      { kind: "slo", window_s: 60, requests: 3, server_errors: 0, not_ready: 0, error_rate: 0, p95_ms: 41, escalations: 0, dropped: 0 },
      { kind: "request", method: "GET", route: "/api/v1/version", status: 200, duration_ms: 2.1, request_id: "r1" },
    ];
    const fetcher = vi.fn(async () => sse(events));
    const heard: string[] = [];
    const stop = new AbortController();
    await createApi("http://friis.test", fetcher).opsStream("risk_manager", (event) => heard.push(event.kind), stop.signal);
    expect(heard).toEqual(["slo", "request"]);
    const [url, init] = fetcher.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("http://friis.test/api/v1/ops/stream");
    expect(init.signal).toBe(stop.signal); // leaving the page closes the connection
  });

  it("treats a feed cut by leaving the page as the end, and any other break as a failure", async () => {
    const broken = () =>
      new Response(
        new ReadableStream<Uint8Array>({
          start(controller) {
            controller.error(new Error("connection reset"));
          },
        }),
        { status: 200, headers: { "Content-Type": "text/event-stream" } },
      );
    const left = new AbortController();
    left.abort();
    const api = createApi("http://friis.test", vi.fn(async () => broken()));
    await expect(api.opsStream("risk_manager", () => undefined, left.signal)).resolves.toBeUndefined();
    await expect(
      api.opsStream("risk_manager", () => undefined, new AbortController().signal),
    ).rejects.toThrow();
  });
});

describe("the page behind a button of FRIIS's email", () => {
  it("posts the link's token in the body, with no login and no role, and reads the request", async () => {
    const fetcher = vi.fn(async () => json({ state: "asked", choices: ["approve", "deny"] }));
    const api = createApi("http://friis.test", fetcher);
    api.useToken("a-login-token"); // even a page that holds a login sends none here
    await api.readAccess("tok.sig");
    await api.decideAccess("tok.sig", "deny");
    const [[readUrl, read], [decideUrl, decide]] = fetcher.mock.calls as unknown as [
      [string, RequestInit],
      [string, RequestInit],
    ];
    expect(readUrl).toBe("http://friis.test/api/v1/access-requests/read"); // the token is in no address
    expect(decideUrl).toBe("http://friis.test/api/v1/access-requests/decision");
    expect(JSON.parse(read.body as string)).toEqual({ token: "tok.sig" });
    expect(JSON.parse(decide.body as string)).toEqual({ token: "tok.sig", decision: "deny" });
    for (const init of [read, decide]) {
      const headers = new Headers(init.headers);
      expect(headers.has("Authorization")).toBe(false);
      expect(headers.has("X-FRIIS-Role")).toBe(false);
      expect(init.method).toBe("POST");
    }
  });
});

describe("the documents a question searches, and uploads", () => {
  it("sends a PDF's bytes as the body, as a PDF, with its name in a header and never in the address", async () => {
    const fetcher = vi.fn(async () => json({ doc_id: "FRIIS-DOC-101" }));
    const api = createApi("http://friis.test", fetcher);
    const file = new File(["%PDF-1.4 ..."], "Vendor Risk Policy (v2).pdf", { type: "application/pdf" });
    await api.uploadDocument("portfolio_manager", file);
    const [[url, sent]] = fetcher.mock.calls as unknown as [[string, RequestInit]];
    expect(url).toBe("http://friis.test/api/v1/documents"); // an address is written to access logs
    expect(sent.method).toBe("POST");
    expect(sent.body).toBe(file); // the file itself, never read into the page's memory as text
    const headers = new Headers(sent.headers);
    expect(headers.get("Content-Type")).toBe("application/pdf"); // not the JSON every other body is
    expect(headers.get("X-FRIIS-Document-Name")).toBe("Vendor%20Risk%20Policy%20(v2).pdf");
    expect(headers.get("X-FRIIS-Role")).toBe("portfolio_manager");
  });

  it("checks a PDF with the same call, asked only what it would do", async () => {
    const fetcher = vi.fn(async () => json({ name: "a.pdf", pages: 1, passages: 2, screening: {} }));
    const file = new File(["%PDF-1.4 ..."], "Vendor Risk Policy (v2).pdf", { type: "application/pdf" });
    const found = await createApi("http://friis.test", fetcher).checkDocument("cio", file);
    expect(found.passages).toBe(2);
    const [[url, sent]] = fetcher.mock.calls as unknown as [[string, RequestInit]];
    expect(url).toBe("http://friis.test/api/v1/documents?check=true"); // and never the file's name
    expect(sent.method).toBe("POST");
    expect(sent.body).toBe(file);
    const headers = new Headers(sent.headers);
    expect(headers.get("Content-Type")).toBe("application/pdf");
    expect(headers.get("X-FRIIS-Document-Name")).toBe("Vendor%20Risk%20Policy%20(v2).pdf");
  });

  it("takes a policy document's file for a PDF and for nothing else", async () => {
    const pdf = "%PDF-1.4 the policy";
    // Whatever the reply says it is, the page shows it as a PDF: never as a page of its own.
    const fetcher = vi.fn(async () => new Response(pdf, { headers: { "Content-Type": "text/html" } }));
    const api = createApi("http://friis.test", fetcher);
    api.useToken("the-login");
    const file = await api.documentFile("cio", "FRIIS-DOC-007");
    expect(file.type).toBe("application/pdf");
    expect(file.size).toBe(pdf.length);
    const [[url, sent]] = fetcher.mock.calls as unknown as [[string, RequestInit]];
    expect(url).toBe("http://friis.test/api/v1/documents/FRIIS-DOC-007/file");
    expect(new Headers(sent.headers).get("Authorization")).toBe("Bearer the-login");
  });

  it("shows nothing that only says it is a PDF", async () => {
    const page = "<html><script>alert(1)</script></html>";
    const fetcher = vi.fn(async () => new Response(page, { headers: { "Content-Type": "application/pdf" } }));
    const asked = createApi("http://friis.test", fetcher).documentFile("cio", "FRIIS-DOC-007");
    await expect(asked).rejects.toThrow("The file is not a PDF");
  });

  it("reads the documents' history", async () => {
    const fetcher = vi.fn(async () => json({ changes: [], total: 0 }));
    const found = await createApi("http://friis.test", fetcher).documentChanges("portfolio_manager");
    expect(found).toEqual({ changes: [], total: 0 });
    expect((fetcher.mock.calls as unknown as [string][])[0]![0]).toBe("http://friis.test/api/v1/document-changes");
  });

  it("lists, reads, shares and removes by the document's ID", async () => {
    const fetcher = vi.fn(async () => json({}));
    const api = createApi("http://friis.test", fetcher);
    await api.documents("cio");
    await api.readDocument("cio", "FRIIS-DOC-101");
    await api.shareDocument("cio", "FRIIS-DOC-101");
    await api.removeDocument("cio", "FRIIS-DOC-101");
    const calls = (fetcher.mock.calls as unknown as [string, RequestInit][]).map(
      ([url, init]) => `${init.method ?? "GET"} ${url.replace("http://friis.test/api/v1", "")}`,
    );
    expect(calls).toEqual([
      "GET /documents",
      "GET /documents/FRIIS-DOC-101",
      "POST /documents/FRIIS-DOC-101/share",
      "DELETE /documents/FRIIS-DOC-101",
    ]);
  });
});
