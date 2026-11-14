/**
 * Examples taken from the reviewed API contract, docs/openapi.json. The backend's own
 * tests hold those examples to what the API really returns, so a screen tested on
 * them is tested on real responses, and a contract change shows up here.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import type { EscalationTicket, QueryResponse } from "../api/types";

interface Operation {
  responses: Record<string, { content: Record<string, { examples: Record<string, { value: unknown }> }> }>;
}

const spec = JSON.parse(
  readFileSync(resolve(import.meta.dirname, "../../../docs/openapi.json"), "utf8"),
) as { paths: Record<string, Record<string, Operation>> };

function example<T>(path: string, method: string, name: string): T {
  const found = spec.paths[path]?.[method]?.responses["200"]?.content["application/json"]?.examples[name];
  if (!found) throw new Error(`no example "${name}" for ${method} ${path} in docs/openapi.json`);
  return structuredClone(found.value) as T;
}

/** A question that could not be checked: it went to a person (E9). */
export const failClosed = () => example<QueryResponse>("/api/v1/queries", "post", "failClosedToday");
/** A cited answer that also escalated, because two policies disagree (E8). */
export const citedAnswer = () => example<QueryResponse>("/api/v1/queries", "post", "citedAnswerTarget");
/** A pending ticket with its six-part context packet. */
export const pendingTicket = () =>
  example<EscalationTicket>("/api/v1/escalations/{ticket_id}", "get", "pending");

/** A server-sent-event response body, split into the given chunks. */
export function eventStream(chunks: string[]): Response {
  const encoder = new TextEncoder();
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
      controller.close();
    },
  });
  return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
}

export function json(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": status >= 400 ? "application/problem+json" : "application/json", ...headers },
  });
}
