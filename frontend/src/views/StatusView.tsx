"use client";

import { type CSSProperties, useEffect, useState } from "react";

import { type Api, ApiProblem } from "../api/client";
import type { ReadinessStatus, VersionInfo } from "../api/types";
import { Icon, type IconName } from "../components/Icon";

/** What each readiness check is, in a reader's words. */
const CHECKS: Record<string, string> = {
  policy_limits: "Policy limits file",
  agent_budgets: "Agent budgets file",
  prompts: "Prompt files",
  glossary: "Glossary file",
  database: "Database",
  database_in_use: "Database in use",
  search_index: "Document search",
  tracing: "Traces go to",
};
/** These three inform and never fail the probe (the API's own rule, health.py): FRIIS
    serves on its fallback database, without traces, and while document search wakes. */
const INFORMS = new Set(["database_in_use", "search_index", "tracing"]);

type Mark = "ok" | "info" | "warn" | "bad";
const MARK_ICONS: Record<Mark, IconName> = { ok: "check", info: "info", warn: "warning", bad: "block" };

function markOf(name: string, result: string): Mark {
  if (INFORMS.has(name)) return /^(not ready|fallback)/.test(result) ? "warn" : "info";
  return result === "ok" || result.startsWith("not used") ? "ok" : "bad";
}

/** Whether the service this page talks to is up, and which one it is. */
export function StatusView({ api, apiUrl }: { api: Api; apiUrl: string }) {
  const [readiness, setReadiness] = useState<ReadinessStatus | null>(null);
  const [version, setVersion] = useState<VersionInfo | null>(null);
  const [problem, setProblem] = useState<ApiProblem | null>(null);
  const [again, setAgain] = useState(0);

  useEffect(() => {
    let current = true;
    Promise.all([api.readiness(), api.version()]).then(
      ([ready, info]) => {
        if (!current) return;
        setReadiness(ready);
        setVersion(info);
        setProblem(null);
      },
      (caught: unknown) =>
        current &&
        setProblem(caught instanceof ApiProblem ? caught : new ApiProblem("The status did not load", null)),
    );
    return () => {
      current = false;
    };
  }, [api, again]);

  return (
    <div className="view view--narrow">
      <header className="view__head">
        <div>
          <h1>Service status</h1>
          <p className="lede">
            This page talks to the FRIIS API at <span className="mono">{apiUrl}</span>.
          </p>
        </div>
        <button type="button" className="button button--plain" onClick={() => setAgain((n) => n + 1)}>
          <Icon name="refresh" size={16} />
          Check again
        </button>
      </header>
      {problem && (
        <div className="problem" role="alert">
          <strong>{problem.title}.</strong> {problem.detail}
        </div>
      )}
      {readiness && (
        <>
          <section className={`beacon beacon--${readiness.status} panel`} aria-label="Readiness">
            <span className="beacon__light" aria-hidden="true" />
            <div>
              <p className={`status status--${readiness.status}`}>
                {readiness.status === "ready" ? "Ready to answer questions." : "Not ready: a check below failed."}
              </p>
              {version && (
                <p className="quiet">
                  {version.name} {version.version}, {version.environment} environment
                </p>
              )}
            </div>
          </section>
          <ul className="checks" aria-label="Checks">
            {Object.entries(readiness.checks).map(([name, result], index) => {
              const mark = markOf(name, result);
              return (
                <li key={name} className={`check check--${mark} rise`} style={{ "--i": index } as CSSProperties}>
                  <span className="check__mark" aria-hidden="true">
                    <Icon name={MARK_ICONS[mark]} size={14} />
                  </span>
                  <span className="check__name">{CHECKS[name] ?? name.replaceAll("_", " ")}</span>
                  <span className="check__result">{result}</span>
                </li>
              );
            })}
          </ul>
          <p className="status__links">
            <a href={`${apiUrl}/docs`} target="_blank" rel="noreferrer">
              API reference
            </a>
            <a href={`${apiUrl}/ready`} target="_blank" rel="noreferrer">
              The readiness probe itself
            </a>
          </p>
        </>
      )}
      {!readiness && !problem && (
        <div className="checks" aria-busy="true">
          <span className="visually-hidden">Checking the service…</span>
          <span className="skeleton skeleton--tall" />
          <span className="skeleton skeleton--tall" />
          <span className="skeleton skeleton--tall" />
        </div>
      )}
    </div>
  );
}
