import { useCallback, useEffect, useState } from "react";

import { type Api, ApiProblem } from "../api/client";
import type { LogLine, OpsEvent, OpsSummary, RequestRow, RequestTrace, Role } from "../api/types";
import { BarList } from "../charts/BarList";
import { LatencyChart } from "../charts/LatencyChart";
import { Icon } from "../components/Icon";
import { Tabs, type Tab } from "../components/Tabs";
import { TraceDrawer } from "../components/TraceDrawer";
import { REVIEWERS, ROLES, ROUTE_LABELS } from "../roles";

const REFRESH_MS = 5000;
const FEED_KEPT = 60;
type TabId = "requests" | "logs" | "feed";
type Level = "info" | "warning" | "error";
type Shown = "questions" | "all";

function seconds(ms: number | null | undefined): string {
  return ms == null ? "—" : `${(ms / 1000).toFixed(2)} s`;
}

function dollars(value: number | null | undefined): string {
  return value == null ? "—" : `$${value.toFixed(5)}`;
}

function clock(at: string): string {
  return new Date(at).toLocaleTimeString();
}

function routeOf(row: RequestRow): string | null {
  const tag = row.tags.find((item) => item.startsWith("route:"));
  return tag ? tag.slice("route:".length) : null;
}

function outcome(row: RequestRow): { label: string; tone: "ok" | "warn" | "bad" | "quiet" } {
  if ((row.status ?? 0) >= 500) return { label: `Error ${row.status}`, tone: "bad" };
  if (row.tags.includes("route:refused")) return { label: "Refused", tone: "bad" };
  if (row.scores.escalated === 1) return { label: "With a person", tone: "warn" };
  if (row.name === "question") return { label: "Answered", tone: "ok" };
  return { label: String(row.status ?? ""), tone: (row.status ?? 0) >= 400 ? "warn" : "quiet" };
}

/** One figure. With `against`, a bar shows how far it is from its target: the tick
    in the middle is the target, so a bar past the tick has missed it. */
function Tile({
  label,
  value,
  detail,
  tone,
  against,
}: {
  label: string;
  value: string;
  detail: string;
  tone?: "ok" | "bad";
  against?: { value: number | null | undefined; target: number };
}) {
  const share =
    against?.value == null || against.target <= 0
      ? null
      : Math.min(against.value / (2 * against.target), 1);
  return (
    <div className="tile">
      <p className="tile__label">{label}</p>
      <p className="tile__value">{value}</p>
      {share != null && (
        <div className={share > 0.5 ? "tile__bar tile__bar--over" : "tile__bar"} aria-hidden="true">
          <span style={{ width: `${share * 100}%` }} />
          <i />
        </div>
      )}
      <p className="tile__detail">
        {tone && <span className={`dot dot--${tone}`} aria-hidden="true" />}
        {detail}
      </p>
    </div>
  );
}

function describe(event: OpsEvent): string {
  switch (event.kind) {
    case "request":
      return `${event.method} ${event.route} answered ${event.status} in ${Math.round(event.duration_ms)} ms`;
    case "ticket_opened":
      return `Ticket opened for ${event.assigned_to} (${event.triggers.join(" ")})`;
    case "ticket_decided":
      return `Ticket ${event.outcome} by ${event.decided_by.replaceAll("_", " ")}`;
    case "slo":
      return `Last ${event.window_s} s: ${event.requests} requests, ${event.server_errors} server errors, P95 ${
        event.p95_ms == null ? "—" : `${Math.round(event.p95_ms)} ms`
      }`;
  }
}

/**
 * The operations dashboard, for reviewers: how the service is doing against its
 * targets, the recent requests with each one's steps and its Langfuse trace, the log,
 * and a live feed. It refreshes every five seconds while "Live" is on.
 */
export function OperationsView({
  api,
  role,
  apiUrl,
  openRequest,
}: {
  api: Api;
  role: Role;
  apiUrl: string;
  /** A request to open at once (#/operations?request=<id>). */
  openRequest?: string | null;
}) {
  const reviewer = REVIEWERS.has(role);
  const [summary, setSummary] = useState<OpsSummary | null>(null);
  const [requests, setRequests] = useState<RequestRow[]>([]);
  const [logs, setLogs] = useState<LogLine[]>([]);
  const [feed, setFeed] = useState<OpsEvent[]>([]);
  const [live, setLive] = useState(true);
  const [tab, setTab] = useState<TabId>("requests");
  const [level, setLevel] = useState<Level>("info");
  const [shown, setShown] = useState<Shown>("questions");
  const [picked, setPicked] = useState<string | null>(openRequest ?? null);
  const [trace, setTrace] = useState<RequestTrace | null>(null);
  const [traceProblem, setTraceProblem] = useState<string | null>(null);
  const [problem, setProblem] = useState<ApiProblem | null>(null);
  const [tick, setTick] = useState(0);

  const refresh = useCallback(() => setTick((n) => n + 1), []);

  useEffect(() => {
    if (!reviewer) return;
    let current = true;
    Promise.all([api.opsSummary(role), api.opsRequests(role), api.opsLogs(role, level)]).then(
      ([numbers, rows, lines]) => {
        if (!current) return;
        setSummary(numbers);
        setRequests(rows);
        setLogs(lines);
        setProblem(null);
      },
      (caught: unknown) => {
        if (!current) return;
        setProblem(caught instanceof ApiProblem ? caught : new ApiProblem("The dashboard did not load", null));
      },
    );
    return () => {
      current = false;
    };
  }, [api, role, reviewer, level, tick]);

  useEffect(() => {
    if (!reviewer || !live) return;
    const timer = window.setInterval(refresh, REFRESH_MS);
    const stop = new AbortController();
    api
      .opsStream(
        role,
        (event) => {
          // The dashboard's own reads, every five seconds, are not news.
          if (event.kind === "request" && event.route.includes("/ops/")) return;
          setFeed((seen) => [event, ...seen].slice(0, FEED_KEPT));
        },
        stop.signal,
      )
      .catch(() => undefined); // the numbers still refresh without the feed
    return () => {
      window.clearInterval(timer);
      stop.abort();
    };
  }, [api, role, reviewer, live, refresh]);

  useEffect(() => {
    if (!picked || !reviewer) return;
    let current = true;
    api.opsTrace(role, picked).then(
      (found) => current && setTrace(found),
      (caught: unknown) =>
        current &&
        setTraceProblem(
          caught instanceof ApiProblem ? (caught.detail ?? caught.title) : "The trace did not load.",
        ),
    );
    return () => {
      current = false;
    };
  }, [api, role, reviewer, picked]);

  function open(requestId: string) {
    setTrace(null);
    setTraceProblem(null);
    setPicked(requestId);
  }

  if (!reviewer) {
    return (
      <div className="view">
        <header className="view__head">
          <div>
            <h1>Operations</h1>
            <p className="lede">
              Only a risk manager, a compliance officer or the chief investment officer can see the
              operations dashboard. You are asking as a{" "}
              {ROLES.find((r) => r.value === role)?.label.toLowerCase() ?? role}; the API refuses it too.
            </p>
          </div>
        </header>
      </div>
    );
  }

  const questions = requests.filter((row) => row.name === "question");
  const points = questions
    .filter((row) => !row.tags.includes("route:multi_agent"))
    .map((row) => ({
      id: row.request_id,
      at: row.at,
      ms: row.duration_ms,
      label: ROUTE_LABELS[routeOf(row) as keyof typeof ROUTE_LABELS] ?? "Question",
    }));
  const listed = shown === "questions" ? questions : requests;
  const tabs: Tab<TabId>[] = [
    { id: "requests", label: "Requests", count: listed.length },
    { id: "logs", label: "Log", count: logs.length },
    { id: "feed", label: "Live feed", count: feed.length },
  ];
  const fast = summary?.single_route;
  const slow = summary?.multi_agent;
  const within = (p95: number | null | undefined, target: number) =>
    p95 == null ? undefined : p95 <= target ? ("ok" as const) : ("bad" as const);

  return (
    <div className="view view--wide">
      <header className="view__head">
        <div>
          <h1>Operations</h1>
          <p className="lede">
            How FRIIS is doing against its targets, since this server started. Each request links to its
            trace; nothing here shows a question or an answer.
          </p>
        </div>
        <div className="view__actions">
          <button
            type="button"
            className="button button--plain"
            aria-pressed={live}
            onClick={() => setLive(!live)}
          >
            <span className={`dot ${live ? "dot--ok dot--pulse" : "dot--off"}`} aria-hidden="true" />
            {live ? "Live" : "Paused"}
          </button>
          <button type="button" className="button button--plain" onClick={refresh}>
            <Icon name="refresh" size={16} />
            Refresh
          </button>
          {summary?.langfuse_url && (
            <a className="button" href={summary.langfuse_url} target="_blank" rel="noreferrer">
              <Icon name="external" size={16} />
              Open Langfuse
            </a>
          )}
        </div>
      </header>

      {problem && (
        <div className="problem" role="alert">
          <strong>{problem.title}.</strong> {problem.detail}
        </div>
      )}
      {!summary && !problem && <p className="quiet">Loading the dashboard…</p>}

      {summary && (
        <>
          <section className="tiles" aria-label="Key figures">
            <Tile
              label="Questions"
              value={String(summary.questions)}
              detail={`${summary.escalated} with a person, ${summary.refused} refused`}
            />
            <Tile
              label="P95 latency, single route"
              value={seconds(fast?.p95_ms)}
              tone={within(fast?.p95_ms, fast?.target_ms ?? 0)}
              against={{ value: fast?.p95_ms, target: fast?.target_ms ?? 0 }}
              detail={`Target ${seconds(fast?.target_ms)}, median ${seconds(fast?.p50_ms)}`}
            />
            <Tile
              label="P95 latency, full risk review"
              value={seconds(slow?.p95_ms)}
              tone={within(slow?.p95_ms, slow?.target_ms ?? 0)}
              against={{ value: slow?.p95_ms, target: slow?.target_ms ?? 0 }}
              detail={`Target ${seconds(slow?.target_ms)}, ${slow?.questions ?? 0} questions`}
            />
            <Tile
              label="Cost per question"
              value={dollars(summary.mean_cost_usd)}
              tone={
                summary.mean_cost_usd == null
                  ? undefined
                  : summary.mean_cost_usd <= summary.cost_target_usd
                    ? "ok"
                    : "bad"
              }
              against={{ value: summary.mean_cost_usd, target: summary.cost_target_usd }}
              detail={`Target $${summary.cost_target_usd.toFixed(2)}`}
            />
            <Tile
              label="Model calls"
              value={String(summary.spend.model_calls)}
              detail={`${summary.spend.input_tokens.toLocaleString()} tokens in, ${summary.spend.output_tokens.toLocaleString()} out, ${summary.spend.model_errors} failed`}
            />
            <Tile
              label="Server errors"
              value={String(summary.server_errors)}
              tone={summary.server_errors === 0 ? "ok" : "bad"}
              detail={`${summary.requests.toLocaleString()} requests answered since start`}
            />
          </section>

          <section className="panels">
            <div className="panel panel--chart">
              <h2>Seconds per question, single route</h2>
              <LatencyChart points={points} targetMs={fast?.target_ms ?? 3000} onPick={open} />
            </div>
            <div className="panel">
              <h2>Questions by route</h2>
              <BarList
                label="Questions by route"
                empty="No question yet."
                bars={Object.entries(summary.routes).map(([route, value]) => ({
                  label: ROUTE_LABELS[route as keyof typeof ROUTE_LABELS] ?? route,
                  value,
                }))}
              />
              <h2>Tickets opened, by trigger</h2>
              <BarList
                label="Tickets by trigger"
                empty="No ticket has been opened."
                bars={Object.entries(summary.escalations).map(([trigger, value]) => ({ label: trigger, value }))}
              />
            </div>
            <div className="panel">
              <h2>Tool calls</h2>
              {Object.keys(summary.tool_calls).length === 0 ? (
                <p className="quiet">No tool has been called.</p>
              ) : (
                <table className="rows">
                  <thead>
                    <tr>
                      <th scope="col">Tool</th>
                      <th scope="col" className="figure">
                        OK
                      </th>
                      <th scope="col" className="figure">
                        Error
                      </th>
                      <th scope="col" className="figure">
                        Timeout
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(summary.tool_calls).map(([tool, by]) => (
                      <tr key={tool}>
                        <td>{tool}</td>
                        <td className="figure">{by.ok ?? 0}</td>
                        <td className="figure">{by.error ?? 0}</td>
                        <td className="figure">{by.timeout ?? 0}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              <h2>Service</h2>
              <dl className="facts">
                <div>
                  <dt>Document search</dt>
                  <dd>{summary.search_index ?? "not used"}</dd>
                </div>
                <div>
                  <dt>Traces go to</dt>
                  <dd>{summary.tracing}</dd>
                </div>
                <div>
                  <dt>Embeddings</dt>
                  <dd>
                    {summary.spend.embedding_tokens.toLocaleString()} tokens, {dollars(summary.spend.embedding_cost_usd)}
                  </dd>
                </div>
              </dl>
              <p className="panel__links">
                <a href={`${apiUrl}/metrics`} target="_blank" rel="noreferrer">
                  Prometheus metrics
                </a>
                <a href={`${apiUrl}/docs`} target="_blank" rel="noreferrer">
                  API reference
                </a>
              </p>
            </div>
          </section>

          <Tabs tabs={tabs} active={tab} onChange={setTab} label="Recent activity">
            {tab === "requests" && (
              <>
              <div className="segmented" role="group" aria-label="Requests shown">
                <button type="button" aria-pressed={shown === "questions"} onClick={() => setShown("questions")}>
                  Questions <span className="tabs__count">{questions.length}</span>
                </button>
                <button type="button" aria-pressed={shown === "all"} onClick={() => setShown("all")}>
                  All requests <span className="tabs__count">{requests.length}</span>
                </button>
              </div>
              <div className="rows__scroll">
                {listed.length === 0 ? (
                  <p className="quiet">
                    {shown === "questions"
                      ? "No question has been asked since this server started."
                      : "No request since this server started."}
                  </p>
                ) : (
                  <table className="rows rows--pick">
                    <thead>
                      <tr>
                        <th scope="col">Time</th>
                        <th scope="col">Request</th>
                        <th scope="col">Outcome</th>
                        <th scope="col" className="figure">
                          Took
                        </th>
                        <th scope="col" className="figure">
                          Confidence
                        </th>
                        <th scope="col" className="figure">
                          Model calls
                        </th>
                        <th scope="col" className="figure">
                          Cost
                        </th>
                        <th scope="col">Asked by</th>
                        <th scope="col">Trace</th>
                      </tr>
                    </thead>
                    <tbody>
                      {listed.map((row, index) => {
                        const ended = outcome(row);
                        const route = routeOf(row);
                        return (
                          <tr key={`${row.request_id}-${index}`}>
                            <td>{clock(row.at)}</td>
                            <td>
                              {row.name === "question"
                                ? (ROUTE_LABELS[route as keyof typeof ROUTE_LABELS] ?? "Question")
                                : `${row.method ?? ""} ${row.route ?? ""}`}
                            </td>
                            <td>
                              <span className={`badge badge--${ended.tone}`}>{ended.label}</span>
                            </td>
                            <td className="figure">{seconds(row.duration_ms)}</td>
                            <td className="figure">
                              {row.scores.confidence != null ? row.scores.confidence.toFixed(2) : "—"}
                            </td>
                            <td className="figure">{row.model_calls}</td>
                            <td className="figure">{dollars(row.cost_usd)}</td>
                            <td>{row.user ?? "—"}</td>
                            <td>
                              <button type="button" className="link" onClick={() => open(row.request_id)}>
                                Steps
                              </button>
                              {row.langfuse_url && (
                                <a className="link" href={row.langfuse_url} target="_blank" rel="noreferrer">
                                  Langfuse
                                </a>
                              )}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                )}
              </div>
              </>
            )}

            {tab === "logs" && (
              <>
                <div className="segmented" role="group" aria-label="Log level">
                  {(["info", "warning", "error"] as Level[]).map((item) => (
                    <button key={item} type="button" aria-pressed={level === item} onClick={() => setLevel(item)}>
                      {item === "info" ? "Everything" : item === "warning" ? "Warnings and errors" : "Errors"}
                    </button>
                  ))}
                </div>
                {logs.length === 0 ? (
                  <p className="quiet">Nothing logged at this level.</p>
                ) : (
                  <div className="rows__scroll">
                    <table className="rows">
                      <thead>
                        <tr>
                          <th scope="col">Time</th>
                          <th scope="col">Level</th>
                          <th scope="col">From</th>
                          <th scope="col">Message</th>
                          <th scope="col">Request</th>
                        </tr>
                      </thead>
                      <tbody>
                        {logs.map((line, index) => (
                          <tr key={index}>
                            <td>{clock(line.at)}</td>
                            <td>
                              <span
                                className={`badge badge--${
                                  line.level === "ERROR" || line.level === "CRITICAL"
                                    ? "bad"
                                    : line.level === "WARNING"
                                      ? "warn"
                                      : "quiet"
                                }`}
                              >
                                {line.level.toLowerCase()}
                              </span>
                            </td>
                            <td className="mono">{line.logger}</td>
                            <td>{line.message}</td>
                            <td>
                              {line.request_id ? (
                                <button type="button" className="link mono" onClick={() => open(line.request_id!)}>
                                  {line.request_id.slice(0, 12)}
                                </button>
                              ) : (
                                "—"
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </>
            )}

            {tab === "feed" && (
              <ol className="feed" aria-label="Live feed" aria-live="polite">
                {feed.length === 0 && (
                  <li className="quiet">{live ? "Waiting for the next event…" : "The feed is paused."}</li>
                )}
                {feed.map((event, index) => (
                  <li key={index}>
                    <span className="quiet">{clock(event.at ?? new Date().toISOString())}</span>
                    <span className={`badge badge--${event.kind === "request" ? "quiet" : "warn"}`}>
                      {event.kind.replace("_", " ")}
                    </span>
                    <span>{describe(event)}</span>
                  </li>
                ))}
              </ol>
            )}
          </Tabs>
        </>
      )}

      {picked && (
        <>
          <button type="button" className="scrim" aria-label="Close the trace" onClick={() => setPicked(null)} />
          <TraceDrawer trace={trace} problem={traceProblem} onClose={() => setPicked(null)} />
        </>
      )}
    </div>
  );
}
