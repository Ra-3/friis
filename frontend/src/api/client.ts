import { readEvents } from "./sse";
import type {
  DecisionRequest,
  EscalationTicket,
  ProblemDetail,
  QueryEvent,
  QueryRequest,
  QueryResponse,
  ReadinessStatus,
  Role,
  TicketStatus,
  TriggerRule,
  VersionInfo,
} from "./types";

/** An error the API explained (RFC 9457 problem JSON), or a failed connection. */
export class ApiProblem extends Error {
  constructor(
    readonly title: string,
    readonly status: number | null,
    readonly detail: string | null = null,
    readonly requestId: string | null = null,
  ) {
    super(detail ? `${title}: ${detail}` : title);
    this.name = "ApiProblem";
  }
}

export interface Api {
  /** Ask a question; `onEvent` hears each step, and the promise resolves with the answer. */
  ask(request: QueryRequest, role: Role, onEvent?: (event: QueryEvent) => void): Promise<QueryResponse>;
  listTickets(role: Role, status?: TicketStatus): Promise<EscalationTicket[]>;
  decide(role: Role, ticketId: string, decision: DecisionRequest): Promise<EscalationTicket>;
  triggers(): Promise<TriggerRule[]>;
  readiness(): Promise<ReadinessStatus>;
  version(): Promise<VersionInfo>;
}

type Fetch = typeof fetch;

export function createApi(baseUrl: string, fetcher: Fetch = fetch): Api {
  const root = baseUrl.replace(/\/+$/, "");

  async function send(path: string, init: RequestInit = {}, role?: Role): Promise<Response> {
    const headers = new Headers(init.headers);
    if (role) headers.set("X-FRIIS-Role", role);
    if (init.body) headers.set("Content-Type", "application/json");
    let response: Response;
    try {
      response = await fetcher(`${root}${path}`, { ...init, headers });
    } catch {
      throw new ApiProblem("FRIIS is not reachable", null, `No answer from ${root}.`);
    }
    // /ready answers 503 with its checks, which the status page shows.
    if (!response.ok && !(path === "/ready" && response.status === 503)) {
      throw await problem(response);
    }
    return response;
  }

  async function json<T>(path: string, init: RequestInit = {}, role?: Role): Promise<T> {
    return (await send(path, init, role)).json() as Promise<T>;
  }

  return {
    async ask(request, role, onEvent) {
      const response = await send(
        "/api/v1/queries/stream",
        { method: "POST", body: JSON.stringify(request), headers: { Accept: "text/event-stream" } },
        role,
      );
      if (!response.body) throw new ApiProblem("The answer stream was empty", response.status);
      for await (const event of readEvents<QueryEvent>(response.body)) {
        onEvent?.(event);
        if (event.type === "answered") return event.response;
        if (event.type === "failed") {
          throw new ApiProblem("Nothing was answered", null, event.detail, event.request_id);
        }
      }
      throw new ApiProblem("The answer stream ended early", null);
    },
    listTickets: (role, status) =>
      json(`/api/v1/escalations${status ? `?status=${status}` : ""}`, {}, role),
    decide: (role, ticketId, decision) =>
      json(
        `/api/v1/escalations/${encodeURIComponent(ticketId)}/decision`,
        { method: "POST", body: JSON.stringify(decision) },
        role,
      ),
    triggers: () => json("/api/v1/policy/escalation-triggers"),
    readiness: () => json("/ready"),
    version: () => json("/api/v1/version"),
  };
}

async function problem(response: Response): Promise<ApiProblem> {
  const requestId = response.headers.get("X-Request-ID");
  try {
    const body = (await response.json()) as ProblemDetail;
    return new ApiProblem(
      body.title ?? response.statusText,
      response.status,
      body.detail ?? null,
      body.request_id ?? requestId,
    );
  } catch {
    return new ApiProblem(response.statusText || "Request failed", response.status, null, requestId);
  }
}
