"use client";

import { type CSSProperties, useCallback, useEffect, useState } from "react";

import { type Api, ApiProblem } from "../api/client";
import type { LogLine, OpsEvent, OpsSummary, RequestRow, RequestTrace, Role } from "../api/types";
import { BarList } from "../charts/BarList";
import { LatencyChart } from "../charts/LatencyChart";
import { Icon, type IconName } from "../components/Icon";
import { LiveFlow } from "../components/LiveFlow";
import { Tabs, type Tab } from "../components/Tabs";
import { TraceDrawer } from "../components/TraceDrawer";
import { REVIEWERS, ROLES, ROUTE_LABELS } from "../roles";
import { CountUp, m, Overlay, Presence } from "../ui/motion";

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

/** One figure, counted up to. With `against`, a bar shows how far it is from its
    target: the tick in the middle is the target, so a bar past the tick has missed it.
    `more` is a second figure that belongs beside this one and is not part of it. */
function Tile({
  label,
  icon,
  value,
  format,
  detail,
  more,
  tone,
  against,
  order,
}: {
  label: string;
  icon: IconName;
  value: number | null | undefined;
  format: (value: number) => string;
  detail: string;
  more?: string;
  tone?: "ok" | "bad";
  against?: number;
  order: number;
}) {
  const share = value == null || against == null || against <= 0 ? null : Math.min(value / (2 * against), 1);
  return (
    <div className={`tile rise${tone ? ` tile--${tone}` : ""}`} style={{ "--i": order } as CSSProperties}>
      <p className="tile__label">{label}</p>
      <p className="tile__value">{value == null ? "—" : <CountUp value={value} format={format} />}</p>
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
      {more && <p className="tile__detail tile__more">{more}</p>}
      <span className="tile__icon" aria-hidden="true">
        <Icon name={icon} size={16} />
      </span>
    </div>
  );
}

/** The readiness probe answering "not yet" (503): the service was starting or a
    dependency was waking, and no request failed. Shown beside the server errors and
    never counted among them (the owner's decision D16). An API started before that
    decision does not send the figure, and the page then says nothing about it: the
    page and the API are released apart. */
function notReady(times: number | undefined): string | undefined {
  if (times === undefined) return undefined;
  return times === 0
    ? "Not ready: 0"
    : `Not ready: ${times}, when /ready answered 503. No request failed.`;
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
      return `Last ${event.window_s} s: ${event.requests} requests, ${event.server_errors} server errors, ${
        event.not_ready ? `${event.not_ready} not ready, ` : ""
      }P95 ${
        event.p95_ms == null ? "—" : `${Math.round(event.p95_ms)} ms`
      }`;
  }
}

/** A line of the feed, with the moment this page heard it (the feed's own events carry
    their time; one without is stamped on arrival, never while drawing). */
interface Heard {
  id: number;
  at: string;
  event: OpsEvent;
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
  openRequest = null,
  onPick,
}: {
  api: Api;
  role: Role;
  apiUrl: string;
  /** A request to open at once (/operations/?request=<id>). */
  openRequest?: string | null;
  /** The request whose steps are open changed (null: closed), so the address can say so. */
  onPick?: (requestId: string | null) => void;
}) {
  const reviewer = REVIEWERS.has(role);
  const [summary, setSummary] = useState<OpsSummary | null>(null);
  const [requests, setRequests] = useState<RequestRow[]>([]);
  const [logs, setLogs] = useState<LogLine[]>([]);
  const [feed, setFeed] = useState<Heard[]>([]);
  const [live, setLive] = useState(true);
  const [tab, setTab] = useState<TabId>("requests");
  const [level, setLevel] = useState<Level>("info");
  const [shown, setShown] = useState<Shown>("questions");
  const [picked, setPicked] = useState<string | null>(openRequest);
  const [named, setNamed] = useState(openRequest);
  const [trace, setTrace] = useState<RequestTrace | null>(null);
  const [traceProblem, setTraceProblem] = useState<string | null>(null);
  const [problem, setProblem] = useState<ApiProblem | null>(null);
  const [tick, setTick] = useState(0);
  // The newest question's own steps, for the live flow: read again only when another one arrives.
  const [flow, setFlow] = useState<RequestTrace | null>(null);

  // The address named another request (the command palette, a link from an answer).
  if (openRequest !== named) {
    setNamed(openRequest);
    if (openRequest !== picked) {
      setPicked(openRequest);
      setTrace(null);
      setTraceProblem(null);
    }
  }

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
    let heard = 0;
    api
      .opsStream(
        role,
        (event) => {
          // The dashboard's own reads, every five seconds, are not news.
          if (event.kind === "request" && event.route.includes("/ops/")) return;
          const line = { id: ++heard, at: event.at ?? new Date().toISOString(), event };
          setFeed((seen) => [line, ...seen].slice(0, FEED_KEPT));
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

  const newest = requests.find((row) => row.name === "question")?.request_id ?? null;
  useEffect(() => {
    if (!newest || !reviewer) return;
    let current = true;
    api.opsTrace(role, newest).then(
      (found) => current && setFlow(found),
      () => undefined, // the picture keeps the question before; the list below says what failed
    );
    return () => {
      current = false;
    };
  }, [api, role, reviewer, newest]);

  function open(requestId: string) {
    setTrace(null);
    setTraceProblem(null);
    setPicked(requestId);
    onPick?.(requestId);
  }

  function close() {
    setPicked(null);
    onPick?.(null);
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
      // The time to the checked answer, which the target is for; the summary comes after.
      ms: row.answer_ms ?? row.duration_ms,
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
  const whole = (value: number) => String(Math.round(value));
  const inSeconds = (value: number) => `${(value / 1000).toFixed(2)} s`;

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
      {!summary && !problem && (
        <div className="tiles" aria-busy="true">
          <span className="visually-hidden">Loading the dashboard…</span>
          {Array.from({ length: 6 }, (_, index) => (
            <div key={index} className="tile tile--loading">
              <span className="skeleton skeleton--short" />
              <span className="skeleton skeleton--tall" />
              <span className="skeleton" />
            </div>
          ))}
        </div>
      )}

      {summary && (
        <>
          <section className="tiles" aria-label="Key figures">
            <Tile
              order={0}
              icon="ask"
              label="Questions"
              value={summary.questions}
              format={whole}
              detail={`${summary.escalated} with a person, ${summary.refused} refused`}
            />
            <Tile
              order={1}
              icon="clock"
              label="P95 to the checked answer, single route"
              value={fast?.p95_ms}
              format={inSeconds}
              tone={within(fast?.p95_ms, fast?.target_ms ?? 0)}
              against={fast?.target_ms ?? 0}
              detail={
                `Target ${seconds(fast?.target_ms)}, median ${seconds(fast?.p50_ms)}` +
                (fast?.complete_p95_ms == null ? "" : `; complete response ${seconds(fast.complete_p95_ms)}`)
              }
            />
            <Tile
              order={2}
              icon="layers"
              label="P95 to the checked answer, full risk review"
              value={slow?.p95_ms}
              format={inSeconds}
              tone={within(slow?.p95_ms, slow?.target_ms ?? 0)}
              against={slow?.target_ms ?? 0}
              detail={`Target ${seconds(slow?.target_ms)}, ${slow?.questions ?? 0} questions`}
            />
            <Tile
              order={3}
              icon="bolt"
              label="Cost per question"
              value={summary.mean_cost_usd}
              format={(value) => `$${value.toFixed(5)}`}
              tone={
                summary.mean_cost_usd == null
                  ? undefined
                  : summary.mean_cost_usd <= summary.cost_target_usd
                    ? "ok"
                    : "bad"
              }
              against={summary.cost_target_usd}
              detail={`Target $${summary.cost_target_usd.toFixed(2)}`}
            />
            <Tile
              order={4}
              icon="spark"
              label="Model calls"
              value={summary.spend.model_calls}
              format={whole}
              detail={`${summary.spend.input_tokens.toLocaleString()} tokens in, ${summary.spend.output_tokens.toLocaleString()} out, ${summary.spend.model_errors} failed`}
            />
            <Tile
              order={5}
              icon="shield"
              label="Server errors"
              value={summary.server_errors}
              format={whole}
              tone={summary.server_errors === 0 ? "ok" : "bad"}
              detail={`${summary.requests.toLocaleString()} requests answered since start`}
              more={notReady(summary.not_ready as number | undefined)}
            />
          </section>

          <LiveFlow trace={flow} moving={live} onOpen={open} />

          <section className="panels">
            <div className="panel panel--chart">
              <h2>Seconds to the checked answer, single route</h2>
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
            </div>
            <div className="panel">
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
                <div className="rows__scroll">
                  <table className="rows rows--tight">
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
                          <td className="mono">{tool}</td>
                          <td className="figure">{by.ok ?? 0}</td>
                          <td className="figure">{by.error ?? 0}</td>
                          <td className="figure">{by.timeout ?? 0}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
            <div className="panel">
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

          <section className="panel activity" aria-label="Recent activity">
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
                  {listed.length === 0 ? (
                    <p className="quiet activity__none">
                      {shown === "questions"
                        ? "No question has been asked since this server started."
                        : "No request since this server started."}
                    </p>
                  ) : (
                    <div className="rows__scroll">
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
                              <tr key={`${row.request_id}-${index}`} className={row.request_id === picked ? "rows__on" : undefined}>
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
                    </div>
                  )}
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
                    <p className="quiet activity__none">Nothing logged at this level.</p>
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
                  {feed.map((line) => (
                    <li key={line.id} className={`feed__line feed__line--${line.event.kind}`}>
                      <span className="quiet">{clock(line.at)}</span>
                      <span className={`badge badge--${line.event.kind === "request" ? "quiet" : "warn"}`}>
                        {line.event.kind.replace("_", " ")}
                      </span>
                      <span>{describe(line.event)}</span>
                    </li>
                  ))}
                </ol>
              )}
            </Tabs>
          </section>
        </>
      )}

      <Overlay>
        <Presence>
          {picked && (
            <m.button
              key="scrim"
              type="button"
              className="scrim"
              aria-label="Close the trace"
              onClick={close}
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.2 }}
            />
          )}
          {picked && <TraceDrawer key="drawer" trace={trace} problem={traceProblem} onClose={close} />}
        </Presence>
      </Overlay>
    </div>
  );
}
