import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { type Api, ApiProblem } from "../api/client";
import type { OpsEvent, RequestRow } from "../api/types";
import { opsLogs, opsRequests, opsSummary, opsTrace } from "../test/contract";
import { OperationsView } from "./OperationsView";

/** A request that is not a question: a reviewer listing the queue. */
const LISTING: RequestRow = {
  ...opsRequests()[0]!,
  request_id: "req-list",
  method: "GET",
  route: "/api/v1/escalations",
  name: null,
  tags: [],
  scores: {},
  model_calls: 0,
  cost_usd: 0,
  langfuse_url: null,
};

function fakeApi(overrides: Partial<Api> = {}): Api {
  return {
    opsSummary: vi.fn(async () => opsSummary()),
    opsRequests: vi.fn(async () => [...opsRequests(), LISTING]),
    opsTrace: vi.fn(async () => opsTrace()),
    opsLogs: vi.fn(async () => opsLogs()),
    opsStream: vi.fn(async () => undefined),
    ...overrides,
  } as Api;
}

const show = (api: Api, openRequest?: string) =>
  render(<OperationsView api={api} role="risk_manager" apiUrl="http://friis.test" openRequest={openRequest} />);

afterEach(() => vi.useRealTimers());

describe("OperationsView", () => {
  it("stays closed to a portfolio manager and asks the API for nothing", () => {
    const api = fakeApi();
    render(<OperationsView api={api} role="portfolio_manager" apiUrl="http://friis.test" />);
    expect(screen.getByText(/Only a risk manager, a compliance officer/)).toBeInTheDocument();
    expect(api.opsSummary).not.toHaveBeenCalled();
    expect(api.opsStream).not.toHaveBeenCalled();
  });

  it("shows the figures against their targets, with links to Langfuse and the metrics", async () => {
    show(fakeApi());
    const tiles = within(await screen.findByRole("region", { name: "Key figures" }));
    const tile = (label: string) => tiles.getByText(label).closest(".tile")!;
    expect(tile("Questions")).toHaveTextContent("41 with a person, 1 refused");
    // SLO 4 is the time to the checked answer (D14): the tile says so, and gives the
    // complete response, summary included, beside it.
    expect(tile("P95 to the checked answer, single route")).toHaveTextContent(
      "2.41 sTarget 3.00 s, median 1.89 s; complete response 2.41 s",
    );
    expect(tile("P95 to the checked answer, single route").querySelector(".dot--ok")).not.toBeNull(); // inside the target
    expect(tile("P95 to the checked answer, full risk review")).toHaveTextContent("—Target 6.00 s, 0 questions");
    expect(tile("Cost per question")).toHaveTextContent("$0.00021Target $0.02");
    expect(tile("Model calls")).toHaveTextContent("2,090 tokens in, 37 out, 0 failed");
    expect(tile("Server errors")).toHaveTextContent("061 requests answered since start");
    // D16: the readiness probe saying "not yet" is its own figure, never a server error.
    expect(tile("Server errors")).toHaveTextContent("Not ready: 1, when /ready answered 503. No request failed.");
    expect(tile("Server errors").querySelector(".dot--ok")).not.toBeNull();

    expect(screen.getByRole("link", { name: "Open Langfuse" })).toHaveAttribute(
      "href",
      opsSummary().langfuse_url,
    );
    expect(screen.getByRole("link", { name: "Prometheus metrics" })).toHaveAttribute(
      "href",
      "http://friis.test/metrics",
    );
    expect(screen.getByRole("list", { name: "Questions by route" })).toHaveTextContent("Policy documents1");
    expect(screen.getByRole("list", { name: "Tickets by trigger" })).toHaveTextContent("E11");
    expect(screen.getByRole("row", { name: /hybrid_search/ })).toHaveTextContent("hybrid_search100");
    expect(screen.getByText("ready (astra-db)")).toBeInTheDocument();
  });

  it("leaves the not-ready figure out when an older API does not send it", async () => {
    // The page and the API are released apart: an API started before D16 has no such field.
    const older = opsSummary() as Partial<ReturnType<typeof opsSummary>>;
    delete older.not_ready;
    show(fakeApi({ opsSummary: vi.fn(async () => older as ReturnType<typeof opsSummary>) }));
    const tiles = within(await screen.findByRole("region", { name: "Key figures" }));
    const tile = tiles.getByText("Server errors").closest(".tile")!;
    expect(tile).toHaveTextContent("061 requests answered since start");
    expect(tile).not.toHaveTextContent("Not ready");
    expect(tile).not.toHaveTextContent("undefined");
  });

  it("marks a latency over its target, and has no Langfuse button when it is not connected", async () => {
    const slow = opsSummary();
    slow.single_route.p95_ms = 4748;
    slow.single_route.complete_p95_ms = 8092;
    slow.langfuse_url = null;
    slow.server_errors = 2;
    show(fakeApi({ opsSummary: vi.fn(async () => slow) }));
    const tiles = within(await screen.findByRole("region", { name: "Key figures" }));
    const latency = tiles.getByText("P95 to the checked answer, single route").closest(".tile")!;
    expect(latency.querySelector(".dot--bad")).not.toBeNull();
    expect(latency).toHaveTextContent("complete response 8.09 s");
    expect(tiles.getByText("Server errors").closest(".tile")!.querySelector(".dot--bad")).not.toBeNull();
    expect(screen.queryByRole("link", { name: "Open Langfuse" })).not.toBeInTheDocument();
  });

  it("lists the questions first, each with its steps and its Langfuse trace", async () => {
    const api = fakeApi();
    const user = userEvent.setup();
    show(api);
    const table = within(within(await screen.findByRole("tabpanel")).getByRole("table"));
    expect(table.getAllByRole("row")).toHaveLength(2); // the heading and the one question
    const row = within(table.getByRole("row", { name: /Policy documents/ }));
    expect(row.getByText("Answered")).toBeInTheDocument();
    expect(row.getByText("2.41 s")).toBeInTheDocument();
    expect(row.getByText("$0.00024")).toBeInTheDocument();
    expect(row.getByRole("link", { name: "Langfuse" })).toHaveAttribute("href", opsRequests()[0]!.langfuse_url);

    // Every other request is one click away.
    await user.click(screen.getByRole("button", { name: /All requests/ }));
    expect(screen.getByRole("row", { name: /GET \/api\/v1\/escalations/ })).toBeInTheDocument();

    await user.click(row.getByRole("button", { name: "Steps" }));
    const drawer = within(await screen.findByRole("dialog", { name: "Request trace" }));
    expect(api.opsTrace).toHaveBeenCalledWith("risk_manager", opsRequests()[0]!.request_id);
    expect(await drawer.findByRole("link", { name: "Open in Langfuse" })).toBeInTheDocument();
    await user.click(drawer.getByRole("button", { name: "Close the trace" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("says how each request ended: an error, a refusal, a hand-off", async () => {
    const question = opsRequests()[0]!;
    const rows: RequestRow[] = [
      { ...question, request_id: "r1", status: 500 },
      { ...question, request_id: "r2", tags: ["route:refused"], scores: {} },
      { ...question, request_id: "r3", tags: ["route:escalation"], scores: { escalated: 1, confidence: 0.4 } },
      { ...LISTING, request_id: "r4", status: 403 },
    ];
    const user = userEvent.setup();
    show(fakeApi({ opsRequests: vi.fn(async () => rows) }));
    const panel = within(await screen.findByRole("tabpanel"));
    await user.click(panel.getByRole("button", { name: /All requests/ }));
    const outcomes = panel.getAllByRole("row").slice(1).map((row) => row.querySelector(".badge")!.textContent);
    expect(outcomes).toEqual(["Error 500", "Refused", "With a person", "403"]);
  });

  it("opens the request it was sent to, and says when that request is gone", async () => {
    const api = fakeApi({
      opsTrace: vi.fn(async () => {
        throw new ApiProblem("Not Found", 404, "No recent request 'req-old' in this process's memory.");
      }),
    });
    show(api, "req-old");
    expect(await screen.findByRole("alert")).toHaveTextContent("No recent request 'req-old'");
  });

  it("shows the log, filtered by level, and opens a line's request", async () => {
    const api = fakeApi();
    const user = userEvent.setup();
    show(api);
    await user.click(await screen.findByRole("tab", { name: /^Log/ }));
    const line = opsLogs()[0]!;
    expect(screen.getByText(line.message)).toBeInTheDocument();
    expect(screen.getByText("warning")).toHaveClass("badge--warn");

    await user.click(screen.getByRole("button", { name: "Errors" }));
    expect(api.opsLogs).toHaveBeenLastCalledWith("risk_manager", "error");
    await user.click(screen.getByRole("button", { name: line.request_id!.slice(0, 12) }));
    expect(api.opsTrace).toHaveBeenCalledWith("risk_manager", line.request_id);
  });

  it("keeps a live feed of what the service does, without its own reads", async () => {
    let hear: (event: OpsEvent) => void = () => undefined;
    const api = fakeApi({
      opsStream: vi.fn(async (_role, onEvent) => {
        hear = onEvent;
      }),
    });
    const user = userEvent.setup();
    show(api);
    await user.click(await screen.findByRole("tab", { name: /^Live feed/ }));
    expect(screen.getByText("Waiting for the next event…")).toBeInTheDocument();
    const at = "2026-11-25T06:10:16Z";
    act(() => {
      hear({ kind: "request", at, method: "POST", route: "/api/v1/queries/stream", status: 200, duration_ms: 2412.6, request_id: "r1" });
      hear({ kind: "request", at, method: "GET", route: "/api/v1/ops/summary", status: 200, duration_ms: 4, request_id: "r2" });
      hear({ kind: "ticket_opened", at, ticket_id: "t-1", triggers: ["E1", "E6"], assigned_to: "Risk Manager" });
      hear({ kind: "ticket_decided", at, ticket_id: "t-1", outcome: "rejected", decided_by: "risk_manager" });
      hear({ kind: "slo", at, window_s: 60, requests: 9, server_errors: 0, not_ready: 2, error_rate: 0, p95_ms: null, escalations: 1, dropped: 0 });
    });
    const feed = screen.getByRole("list", { name: "Live feed" });
    expect(within(feed).getAllByRole("listitem")).toHaveLength(4); // the dashboard's own read is left out
    expect(feed).toHaveTextContent("POST /api/v1/queries/stream answered 200 in 2413 ms");
    expect(feed).toHaveTextContent("Ticket opened for Risk Manager (E1 E6)");
    expect(feed).toHaveTextContent("Ticket rejected by risk manager");
    expect(feed).toHaveTextContent("Last 60 s: 9 requests, 0 server errors, 2 not ready, P95 —");
  });

  it("refreshes every five seconds while live, and stops when paused", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const api = fakeApi();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    show(api);
    await screen.findByRole("region", { name: "Key figures" });
    expect(api.opsSummary).toHaveBeenCalledTimes(1);
    await act(() => vi.advanceTimersByTimeAsync(5000));
    expect(api.opsSummary).toHaveBeenCalledTimes(2);

    await user.click(screen.getByRole("button", { name: "Live" }));
    expect(screen.getByRole("button", { name: "Paused" })).toHaveAttribute("aria-pressed", "false");
    await act(() => vi.advanceTimersByTimeAsync(15000));
    expect(api.opsSummary).toHaveBeenCalledTimes(2); // nothing while paused
    await user.click(screen.getByRole("button", { name: "Refresh" }));
    expect(api.opsSummary).toHaveBeenCalledTimes(3);
  });

  it("explains a dashboard that did not load", async () => {
    const api = fakeApi({
      opsSummary: vi.fn(async () => {
        throw new ApiProblem("FRIIS is not reachable", null, "No answer from the API.");
      }),
    });
    show(api);
    expect(await screen.findByRole("alert")).toHaveTextContent("FRIIS is not reachable. No answer from the API.");
  });
});
