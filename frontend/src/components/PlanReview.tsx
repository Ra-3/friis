"use client";

import type { FollowUp, PlanPreview, SpecialistName } from "../api/types";
import { Icon } from "./Icon";

/** The four specialists, as a reader says them. */
const NAMES: Record<SpecialistName, string> = {
  document_retrieval: "Document retrieval",
  portfolio_analytics: "Portfolio analytics",
  risk_assessment: "Risk assessment",
  compliance_validation: "Compliance validation",
};

const ROUTES: Record<string, string> = {
  rag: "Policy documents",
  sql: "Portfolio data",
  hybrid: "Policy documents and portfolio data",
  multi_agent: "Full risk review",
  escalation: "Handed to a person",
  refused: "Refused",
};

/** What a question names, said in a few words: "portfolio_ids 3" is "portfolio 3". */
function named(names: PlanPreview["names"]): string[] {
  return Object.entries(names ?? {}).map(([key, value]) => {
    const label = key.replace(/_ids?$/, "").replace(/_/g, " ");
    return `${label} ${Array.isArray(value) ? value.join(", ") : String(value)}`;
  });
}

/**
 * The plan of a question, shown before it runs: how FRIIS read it, which specialists the
 * supervisor sends out and which it leaves, what each will do, and what goes to the
 * model. The reader confirms it, adds a specialist, answers a follow-up, or goes back.
 * A plan only grows: there is no way here to take a specialist out.
 */
export function PlanReview({
  plan,
  busy,
  onRun,
  onCancel,
  onAdd,
  onAnswer,
}: {
  plan: PlanPreview;
  /** A new preview, or the run itself, is on its way. */
  busy: boolean;
  onRun: () => void;
  onCancel: () => void;
  onAdd: (specialist: SpecialistName) => void;
  onAnswer: (followUp: FollowUp, option: string) => void;
}) {
  const answers = plan.outcome === "answer";
  const names = named(plan.names);
  return (
    <section className="plan panel" aria-label="The plan, before it runs">
      <header className="plan__head">
        <h2>Before it runs</h2>
        <p className="plan__says">{plan.says}</p>
      </header>

      {answers && (
        <>
          <dl className="plan__read">
            <div>
              <dt>Route</dt>
              <dd>{ROUTES[plan.route] ?? plan.route}</dd>
            </div>
            {plan.use_case && (
              <div>
                <dt>Use case</dt>
                <dd>{plan.use_case}</dd>
              </div>
            )}
            <div>
              <dt>Route decided by</dt>
              <dd>
                <span className={`chip ${plan.decided_by === "model" ? "chip--model" : "chip--code"}`}>
                  {plan.decided_by === "model" ? "GPT-5 Mini" : plan.decided_by === "stand_in" ? "the offline stand-in" : "a rule"}
                </span>
              </dd>
            </div>
            {names.length > 0 && (
              <div>
                <dt>It names</dt>
                <dd>{names.join("; ")}</dd>
              </div>
            )}
          </dl>

          <h3>The specialists</h3>
          <ol className="plan__specialists">
            {(plan.specialists ?? []).map((one) => (
              <li key={one.specialist} className={`plan__one${one.runs ? "" : " plan__one--left"}`}>
                <div className="plan__who">
                  <span className={`chip ${one.by === "model" ? "chip--model" : one.runs ? "chip--code" : "chip--quiet"}`}>
                    {one.agent}
                  </span>
                  <strong>{NAMES[one.specialist]}</strong>
                  <span className={`badge ${one.runs ? "badge--ok" : "badge--quiet"}`}>
                    {one.runs ? `Stage ${one.stage}` : "Left out"}
                  </span>
                </div>
                <p className="plan__why">{one.why}</p>
                {(one.will ?? []).length > 0 && (
                  <ul className="plan__will">
                    {(one.will ?? []).map((step) => (
                      <li key={step}>{step}</li>
                    ))}
                  </ul>
                )}
                {!one.runs && (
                  <button
                    type="button"
                    className="button button--plain button--small"
                    disabled={busy}
                    onClick={() => onAdd(one.specialist)}
                  >
                    <Icon name="plus" size={14} />
                    Add {one.agent} to the plan
                  </button>
                )}
              </li>
            ))}
          </ol>

          <h3>What goes to the model</h3>
          <ul className="plan__calls">
            {(plan.model_calls ?? []).map((call) => (
              <li key={call}>{call}</li>
            ))}
          </ul>

          {(plan.follow_ups ?? []).map((followUp) => (
            <div key={followUp.ask} className={`plan__ask${followUp.needed ? " plan__ask--needed" : ""}`}>
              <p>
                <strong>{followUp.needed ? "FRIIS needs to know: " : "You can say: "}</strong>
                {followUp.ask}
              </p>
              <div className="plan__options">
                {followUp.options.map((option) => (
                  <button
                    key={option}
                    type="button"
                    className="chip chip--quiet plan__option"
                    disabled={busy}
                    onClick={() => onAnswer(followUp, option)}
                  >
                    {option}
                  </button>
                ))}
              </div>
            </div>
          ))}
        </>
      )}

      <footer className="plan__actions">
        <button type="button" className="button" disabled={busy} onClick={onRun}>
          {busy ? <span className="spinner" aria-hidden="true" /> : <Icon name="send" size={16} />}
          {answers ? "Run this plan" : "Ask anyway"}
        </button>
        <button type="button" className="button button--plain" disabled={busy} onClick={onCancel}>
          Change the question
        </button>
        <span className="quiet">
          Nothing has been read or sent to a specialist yet.
          {answers && " The run does at least what is shown here."}
        </span>
      </footer>
    </section>
  );
}
