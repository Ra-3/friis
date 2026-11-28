"use client";

import { useEffect, useState } from "react";

import { type Api, ApiProblem } from "../api/client";
import type { AccessChoice, AccessRequestView } from "../api/types";

/** The page behind a button of one of FRIIS's emails (ADR-016): who asked to get in, and
    the owner's Approve or Deny. The email's button only opens it. Nothing is decided
    until a button is pressed here, because mail programs open the links of a message by
    themselves to scan them. */

const HEADING: Record<AccessRequestView["state"], (request: AccessRequestView) => string> = {
  asked: (request) => `${request.email} asks to get in`,
  seated: (request) => `${request.email} is in, on seat ${request.seat} of ${request.seats}`,
  approved: (request) => `${request.email} is approved`,
  denied: (request) => `${request.email} is refused`,
};

/** What a visitor gets: the same for everybody who gets in this way. */
const PROTECTED =
  "a Chief Investment Officer in the protected view: every screen and questions, no decision on a ticket and no ingestion run";

const WHERE_IT_STANDS: Record<AccessRequestView["state"], string> = {
  asked: `They are waiting. Approve lets them in as ${PROTECTED}.`,
  seated: `They took one of the open seats and are in, as ${PROTECTED}.`,
  approved:
    "They are in at their next login: on the waiting screen they choose Check again. Their role is the protected view, and no other.",
  denied:
    "They are refused at their next login. A login they already hold lasts until it expires, two hours at most. A seat is not given back.",
};

function when(stamp: string): string {
  return new Date(stamp).toLocaleString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "UTC",
    timeZoneName: "short",
  });
}

function label(choice: AccessChoice, request: AccessRequestView): string {
  if (choice === "approve") return "Approve";
  return request.state === "asked" ? "Deny" : "Remove this visitor";
}

function said(problem: unknown): string {
  if (problem instanceof ApiProblem) return problem.detail ?? problem.title;
  return "FRIIS did not answer. Try again.";
}

export function AccessView({
  api,
  token,
  wanted,
}: {
  api: Api;
  /** The link's token, from the address; null when the address carries none. */
  token: string | null;
  /** The button pressed in the email: it is drawn first here, and does nothing more. */
  wanted: AccessChoice | null;
}) {
  const [request, setRequest] = useState<AccessRequestView | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState<AccessChoice | null>(null);
  const [decided, setDecided] = useState(false);

  useEffect(() => {
    if (!token) return;
    let current = true;
    api.readAccess(token).then(
      (found) => current && setRequest(found),
      (failed: unknown) => current && setProblem(said(failed)),
    );
    return () => {
      current = false;
    };
  }, [api, token]);

  if (!token) {
    return (
      <section className="sign-in" aria-label="Access request">
        <h1>This page opens from an email</h1>
        <p>
          FRIIS sends its owner an email when somebody asks to get in. The Approve and Deny buttons
          of that email lead here, each with a link that names the account. This address carries no
          such link: open the button in the email again.
        </p>
      </section>
    );
  }
  if (!request) {
    return (
      <section className="sign-in" aria-label="Access request">
        {problem ? (
          <>
            <h1>This link cannot be used</h1>
            <p role="alert" className="sign-in__error">
              {problem}
            </p>
          </>
        ) : (
          <p className="quiet">Reading the request…</p>
        )}
      </section>
    );
  }

  const decide = async (choice: AccessChoice) => {
    setBusy(choice);
    setProblem(null);
    try {
      setRequest(await api.decideAccess(token, choice));
      setDecided(true);
    } catch (failed) {
      setProblem(said(failed));
    } finally {
      setBusy(null);
    }
  };
  // The button the owner pressed in the email comes first; both are always shown.
  const choices = [...request.choices].sort((a, b) => Number(b === wanted) - Number(a === wanted));

  return (
    <section className="sign-in access" aria-label="Access request">
      <h1>{HEADING[request.state](request)}</h1>
      <dl className="access__facts">
        <dt>Name</dt>
        <dd>{request.name || "No name given"}</dd>
        <dt>Logged in with</dt>
        <dd>{request.logged_in_with}</dd>
        <dt>Asked</dt>
        <dd>{when(request.asked_at)}</dd>
        {request.decided_at && (
          <>
            <dt>Decided</dt>
            <dd>{when(request.decided_at)}</dd>
          </>
        )}
      </dl>
      <p role={decided ? "status" : undefined}>{WHERE_IT_STANDS[request.state]}</p>
      {problem && (
        <p role="alert" className="sign-in__error">
          {problem}
        </p>
      )}
      <div className="sign-in__actions">
        {choices.map((choice) => (
          <button
            key={choice}
            type="button"
            className={`button${choice === "deny" ? " button--plain" : ""}`}
            disabled={busy !== null}
            onClick={() => void decide(choice)}
          >
            {label(choice, request)}
          </button>
        ))}
      </div>
      <p className="quiet">
        This link is for this one account and ends seven days after the email. Any other role is
        given in the Auth0 dashboard.
      </p>
    </section>
  );
}
