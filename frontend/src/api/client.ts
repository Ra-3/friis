import { readEvents } from "./sse";
import type {
  AccessChoice,
  AccessRequestView,
  CallerInfo,
  Configuration,
  CorpusDocument,
  DataOverview,
  DecisionRequest,
  DocumentChanges,
  DocumentCheck,
  DocumentList,
  DocumentText,
  EscalationTicket,
  IngestionReport,
  LogLine,
  LoginConfig,
  OpsEvent,
  OpsSummary,
  PlanPreview,
  PolicyLimits,
  ProblemDetail,
  QueryEvent,
  QueryRequest,
  QueryResponse,
  ReadinessStatus,
  RequestRow,
  RequestTrace,
  Role,
  SharedDocument,
  TokenResponse,
  TicketStatus,
  TriggerRule,
  VersionInfo,
} from "./types";

/** An error the API explained (RFC 9457 problem JSON), or a failed connection. */
/** The one problem this page shows in its own way: an account with no FRIIS role yet
    (the API's `type` for it, RFC 9457). Every other problem is read by its words. */
export const AWAITING_APPROVAL = "urn:friis:problem:awaiting-approval";
/** A visitor's login tried to change something (the API's `type` for that refusal). The
    page hides what a protected view may not do; this names the answer if it is tried. */
export const PROTECTED_VIEW = "urn:friis:problem:protected-view";

export class ApiProblem extends Error {
  constructor(
    readonly title: string,
    readonly status: number | null,
    readonly detail: string | null = null,
    readonly requestId: string | null = null,
    /** What kind of problem the API named, when it named one. */
    readonly type: string | null = null,
  ) {
    super(detail ? `${title}: ${detail}` : title);
    this.name = "ApiProblem";
  }
}

/** An answer, and the ID that finds its request in the API's logs and traces. */
export interface Asked {
  response: QueryResponse;
  requestId: string | null;
}

/** A login token, or where to get a fresh one (Auth0 renews it), or none. */
export type TokenSource = string | (() => Promise<string>) | null;

/** The most tickets one listing returns (the API's default `limit`). A list this long
    may not be all of them, so the screens say "50+" and "the newest 50". */
export const LIST_LIMIT = 50;

export interface Api {
  /** Ask a question; `onEvent` hears each step, and the promise resolves with the answer. */
  ask(
    request: QueryRequest,
    role: Role,
    onEvent?: (event: QueryEvent) => void,
  ): Promise<Asked>;
  /** How FRIIS reads a question and what a run would do, with nothing run. */
  plan(request: QueryRequest, role: Role): Promise<PlanPreview>;
  listTickets(role: Role, status?: TicketStatus): Promise<EscalationTicket[]>;
  decide(
    role: Role,
    ticketId: string,
    decision: DecisionRequest,
  ): Promise<EscalationTicket>;
  triggers(): Promise<TriggerRule[]>;
  readiness(): Promise<ReadinessStatus>;
  version(): Promise<VersionInfo>;
  /** The operations dashboard (reviewers): its numbers, the recent requests, one
      request's steps, the recent log lines, and the live feed until `stop` fires. */
  opsSummary(role: Role): Promise<OpsSummary>;
  opsRequests(role: Role, limit?: number): Promise<RequestRow[]>;
  opsTrace(role: Role, requestId: string): Promise<RequestTrace>;
  opsLogs(role: Role, level?: "info" | "warning" | "error"): Promise<LogLine[]>;
  opsStream(role: Role, onEvent: (event: OpsEvent) => void, stop: AbortSignal): Promise<void>;
  /** The Admin page (reviewers): how FRIIS is configured, and what its database holds. */
  adminConfiguration(role: Role): Promise<Configuration>;
  adminData(role: Role): Promise<DataOverview>;
  /** Read the policy PDFs again: a preview that writes nothing, or the run that stores them. */
  ingest(role: Role, mode: "preview" | "run"): Promise<IngestionReport>;
  /** The documents a question searches, and whether uploading is switched on (ADR-018). */
  documents(role: Role): Promise<DocumentList>;
  /** Upload a PDF: its bytes are the request's body, its name is a header. */
  uploadDocument(role: Role, file: File): Promise<CorpusDocument>;
  /** What an upload of this PDF would keep, or why it would be refused; nothing is stored. */
  checkDocument(role: Role, file: File): Promise<DocumentCheck>;
  /** One document's passages, as an answer would quote them. */
  readDocument(role: Role, docId: string): Promise<DocumentText>;
  /** The PDF of a policy document that ships with FRIIS; an upload's file is not kept. */
  documentFile(role: Role, docId: string): Promise<Blob>;
  /** What was added, shared and removed, and when the policy documents were ingested. */
  documentChanges(role: Role): Promise<DocumentChanges>;
  /** Share an upload with every question (a reviewer who may act). */
  shareDocument(role: Role, docId: string): Promise<SharedDocument>;
  /** Remove an upload: the caller's own, or any for a reviewer who may act. */
  removeDocument(role: Role, docId: string): Promise<CorpusDocument>;
  /** The limits the deterministic tools apply, each with the clause it comes from. */
  policyLimits(): Promise<PolicyLimits>;
  /** How this API expects a caller to log in: Auth0, its own JWT, or not at all. */
  loginConfig(): Promise<LoginConfig>;
  /** Who the API takes the caller to be, read from the token it was sent. */
  me(): Promise<CallerInfo>;
  /** Log in (JWT mode, Task 43); every later request carries the token, not a role. */
  login(email: string, password: string): Promise<TokenResponse>;
  /** Send this token with every request from now on; null forgets it (sign out). */
  useToken(token: TokenSource): void;
  /** The account a link from one of FRIIS's emails is about. The link's token is the
      proof: no login is sent, and the token goes in the body, never in an address. */
  readAccess(token: string): Promise<AccessRequestView>;
  /** Approve or deny that one account. */
  decideAccess(token: string, decision: AccessChoice): Promise<AccessRequestView>;
}

type Fetch = typeof fetch;

/** A PDF as a request sends it. The file's name is a header, never part of the address: a
    server's access log writes every address it is asked for. Percent-encoded, as a header
    is ASCII. */
function aPdf(file: File): RequestInit {
  return {
    method: "POST",
    body: file,
    headers: {
      "Content-Type": "application/pdf",
      "X-FRIIS-Document-Name": encodeURIComponent(file.name),
    },
  };
}

export function createApi(baseUrl: string, fetcher: Fetch = fetch): Api {
  const root = baseUrl.replace(/\/+$/, "");
  let token: TokenSource = null;

  async function send(
    path: string,
    init: RequestInit = {},
    role?: Role,
    /** A call that is proven by what its body carries: no login is sent with it. */
    outside = false,
  ): Promise<Response> {
    const headers = new Headers(init.headers);
    // Signed in: the token says who is asking, and the API ignores a role header.
    const bearer = outside ? null : typeof token === "function" ? await token() : token;
    if (bearer) headers.set("Authorization", `Bearer ${bearer}`);
    else if (role) headers.set("X-FRIIS-Role", role);
    // A body is JSON unless the call says what it is (an uploaded PDF's bytes).
    if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
    let response: Response;
    try {
      // no-store: the browser keeps no reply; every request reaches the API.
      response = await fetcher(`${root}${path}`, {
        ...init,
        headers,
        cache: "no-store",
      });
    } catch {
      throw new ApiProblem(
        "FRIIS is not reachable",
        null,
        `No answer from ${root}.`,
      );
    }
    // /ready answers 503 with its checks, which the status page shows.
    if (!response.ok && !(path === "/ready" && response.status === 503)) {
      throw await problem(response, root);
    }
    return response;
  }

  async function json<T>(
    path: string,
    init: RequestInit = {},
    role?: Role,
  ): Promise<T> {
    return (await send(path, init, role)).json() as Promise<T>;
  }

  return {
    async ask(request, role, onEvent) {
      const response = await send(
        "/api/v1/queries/stream",
        {
          method: "POST",
          body: JSON.stringify(request),
          headers: { Accept: "text/event-stream" },
        },
        role,
      );
      if (!response.body)
        throw new ApiProblem("The answer stream was empty", response.status);
      const requestId = response.headers.get("X-Request-ID");
      for await (const event of readEvents<QueryEvent>(response.body)) {
        onEvent?.(event);
        if (event.type === "answered")
          return { response: event.response, requestId };
        if (event.type === "failed") {
          throw new ApiProblem(
            "Nothing was answered",
            null,
            event.detail,
            event.request_id,
          );
        }
      }
      throw new ApiProblem("The answer stream ended early", null);
    },
    plan: (request, role) =>
      json("/api/v1/queries/plan", { method: "POST", body: JSON.stringify(request) }, role),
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
    opsSummary: (role) => json("/api/v1/ops/summary", {}, role),
    opsRequests: (role, limit = 100) => json(`/api/v1/ops/requests?limit=${limit}`, {}, role),
    opsTrace: (role, requestId) =>
      json(`/api/v1/ops/requests/${encodeURIComponent(requestId)}`, {}, role),
    opsLogs: (role, level = "info") => json(`/api/v1/ops/logs?level=${level}&limit=200`, {}, role),
    async opsStream(role, onEvent, stop) {
      const response = await send(
        "/api/v1/ops/stream",
        { headers: { Accept: "text/event-stream" }, signal: stop },
        role,
      );
      if (!response.body) return;
      try {
        for await (const event of readEvents<OpsEvent>(response.body)) onEvent(event);
      } catch (problem) {
        if (!stop.aborted) throw problem; // leaving the page ends the feed: not an error
      }
    },
    adminConfiguration: (role) => json("/api/v1/admin/configuration", {}, role),
    adminData: (role) => json("/api/v1/admin/data", {}, role),
    ingest: (role, mode) =>
      json("/api/v1/ingestions", { method: "POST", body: JSON.stringify({ mode }) }, role),
    documents: (role) => json("/api/v1/documents", {}, role),
    uploadDocument: (role, file) => json("/api/v1/documents", aPdf(file), role),
    checkDocument: (role, file) => json("/api/v1/documents?check=true", aPdf(file), role),
    readDocument: (role, docId) => json(`/api/v1/documents/${encodeURIComponent(docId)}`, {}, role),
    async documentFile(role, docId) {
      const path = `/api/v1/documents/${encodeURIComponent(docId)}/file`;
      const bytes = await (await send(path, { headers: { Accept: "application/pdf" } }, role)).arrayBuffer();
      // It is shown inside this page, so it is taken for a PDF and for nothing else, and
      // only if it is one: a page of somebody's proxy must not be drawn as FRIIS's own.
      const starts = new TextDecoder("latin1").decode(bytes.slice(0, 5));
      if (starts !== "%PDF-") throw new ApiProblem("The file is not a PDF", null, "The API did not answer with a PDF.");
      return new Blob([bytes], { type: "application/pdf" });
    },
    documentChanges: (role) => json("/api/v1/document-changes", {}, role),
    shareDocument: (role, docId) =>
      json(`/api/v1/documents/${encodeURIComponent(docId)}/share`, { method: "POST" }, role),
    removeDocument: (role, docId) =>
      json(`/api/v1/documents/${encodeURIComponent(docId)}`, { method: "DELETE" }, role),
    policyLimits: () => json("/api/v1/policy/limits"),
    loginConfig: () => json("/api/v1/auth/config"),
    me: () => json("/api/v1/auth/me"),
    async login(email, password) {
      const issued = await json<TokenResponse>("/api/v1/auth/token", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      token = issued.access_token;
      return issued;
    },
    useToken(next) {
      token = next;
    },
    readAccess: async (link) =>
      (await send("/api/v1/access-requests/read", posted({ token: link }), undefined, true)).json(),
    decideAccess: async (link, decision) =>
      (
        await send("/api/v1/access-requests/decision", posted({ token: link, decision }), undefined, true)
      ).json(),
  };
}

function posted(body: object): RequestInit {
  return { method: "POST", body: JSON.stringify(body) };
}

/** What the API says for an address it does not have (as opposed to a ticket or a
    request it could not find, which it explains in its own words). */
const NO_SUCH_ADDRESS = "Not Found";

async function problem(response: Response, root: string): Promise<ApiProblem> {
  const requestId = response.headers.get("X-Request-ID");
  try {
    const body = (await response.json()) as ProblemDetail;
    if (response.status === 404 && (body.detail ?? NO_SUCH_ADDRESS) === NO_SUCH_ADDRESS) {
      // This page asks only for addresses in its contract, so an API without one is
      // running older code than the page: it was started before the page was updated.
      return new ApiProblem(
        "The API is older than this page",
        404,
        `The API at ${root} does not have this part yet. Restart it (./start.sh), then reload this page.`,
        body.request_id ?? requestId,
      );
    }
    return new ApiProblem(
      body.title ?? response.statusText,
      response.status,
      body.detail ?? null,
      body.request_id ?? requestId,
      body.type ?? null,
    );
  } catch {
    return new ApiProblem(
      response.statusText || "Request failed",
      response.status,
      null,
      requestId,
    );
  }
}
