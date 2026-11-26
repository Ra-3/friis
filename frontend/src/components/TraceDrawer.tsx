"use client";

import { motion } from "motion/react";
import { type CSSProperties, useEffect, useRef, useState } from "react";

import type { RequestTrace, Step } from "../api/types";
import { SPRING_SOFT } from "../ui/motion";
import { Icon } from "./Icon";

function seconds(ms: number): string {
  return ms >= 1000 ? `${(ms / 1000).toFixed(2)} s` : `${Math.round(ms)} ms`;
}

function shown(value: unknown): string {
  return typeof value === "object" && value !== null ? JSON.stringify(value) : String(value);
}

function StepRow({ step, total, order }: { step: Step; total: number; order: number }) {
  const [open, setOpen] = useState(false);
  const decided = Object.entries(step.decided).filter(([, value]) => value !== null);
  const left = total > 0 ? (step.offset_ms / total) * 100 : 0;
  const width = total > 0 ? Math.max((step.duration_ms / total) * 100, 0.8) : 0;
  return (
    <li
      className={`waterfall__row waterfall__row--${step.kind}${step.status === "error" ? " waterfall__row--error" : ""}`}
      style={{ "--i": Math.min(order, 24) } as CSSProperties}
    >
      <button
        type="button"
        className="waterfall__step"
        aria-expanded={open}
        disabled={decided.length === 0}
        onClick={() => setOpen(!open)}
      >
        <span className={`waterfall__name${step.parent && step.parent !== "http" ? " waterfall__name--child" : ""}`}>
          {step.name}
          {step.kind !== "span" && <span className={`badge waterfall__kind`}>{step.kind}</span>}
          {step.error && <span className="badge badge--bad">{step.error}</span>}
        </span>
        <span className="waterfall__track" aria-hidden="true">
          <span className="waterfall__bar" style={{ left: `${left}%`, width: `${width}%` }} />
        </span>
        <span className="waterfall__time">{seconds(step.duration_ms)}</span>
      </button>
      {open && (
        <dl className="waterfall__decided">
          {decided.map(([key, value]) => (
            <div key={key}>
              <dt>{key.replaceAll("_", " ")}</dt>
              <dd>{shown(value)}</dd>
            </div>
          ))}
        </dl>
      )}
    </li>
  );
}

/**
 * One request's steps as a timeline: when each started, how long it took, and (opened)
 * what it decided. A model call is violet and everything else blue, as on the run
 * graph. It shows no question or answer text: for that, the link opens the same trace
 * in Langfuse.
 */
export function TraceDrawer({
  trace,
  problem,
  onClose,
}: {
  trace: RequestTrace | null;
  problem: string | null;
  onClose: () => void;
}) {
  const shut = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  useEffect(() => {
    // The drawer takes the focus while it is open, and gives it back when it closes.
    const before = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    shut.current?.focus();
    return () => before?.focus();
  }, []);

  return (
    <motion.aside
      className="drawer"
      role="dialog"
      aria-modal="true"
      aria-label="Request trace"
      initial={{ x: "100%", opacity: 0.6 }}
      animate={{ x: 0, opacity: 1 }}
      exit={{ x: "100%", opacity: 0.6 }}
      transition={SPRING_SOFT}
    >
      <header className="drawer__head">
        <h2>Request trace</h2>
        <button type="button" className="icon-button" ref={shut} onClick={onClose} aria-label="Close the trace">
          <Icon name="close" />
        </button>
      </header>
      {problem && (
        <p className="problem" role="alert">
          {problem}
        </p>
      )}
      {!trace && !problem && (
        <div className="drawer__waiting">
          <p className="quiet">Loading the trace…</p>
          <span className="skeleton" />
          <span className="skeleton skeleton--short" />
          <span className="skeleton" />
        </div>
      )}
      {trace && (
        <>
          <dl className="drawer__facts">
            <div className="drawer__fact--wide">
              <dt>Request ID</dt>
              <dd className="mono">{trace.request_id}</dd>
            </div>
            <div>
              <dt>Asked</dt>
              <dd>{new Date(trace.at).toLocaleString()}</dd>
            </div>
            <div>
              <dt>Took</dt>
              <dd>{seconds(trace.duration_ms)}</dd>
            </div>
            <div>
              <dt>Model calls and cost</dt>
              <dd>
                {trace.model_calls}, ${trace.cost_usd.toFixed(5)}
              </dd>
            </div>
            {trace.user && (
              <div>
                <dt>Asked by</dt>
                <dd>{trace.user}</dd>
              </div>
            )}
            {trace.session && (
              <div className="drawer__fact--wide">
                <dt>Conversation</dt>
                <dd className="mono">{trace.session}</dd>
              </div>
            )}
          </dl>
          {trace.tags.length > 0 && (
            <p className="drawer__tags">
              {trace.tags.map((tag) => (
                <span key={tag} className="chip chip--quiet">
                  {tag}
                </span>
              ))}
            </p>
          )}
          {trace.langfuse_url ? (
            <a className="button" href={trace.langfuse_url} target="_blank" rel="noreferrer">
              <Icon name="external" size={16} />
              Open in Langfuse
            </a>
          ) : (
            <p className="quiet">
              No trace in Langfuse to link to. A question or a decision has one when Langfuse is
              connected.
            </p>
          )}
          <h3>Steps</h3>
          <ol className="waterfall" aria-label="Steps of the request">
            {trace.steps.map((step, index) => (
              <StepRow key={`${step.name}-${index}`} step={step} total={trace.duration_ms} order={index} />
            ))}
          </ol>
          <p className="quiet">
            Open a step to see what it decided. Text a step read or wrote is never shown here.
          </p>
        </>
      )}
    </motion.aside>
  );
}
