"use client";

import { usePathname } from "next/navigation";
import { type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";

import { ApiProblem, AWAITING_APPROVAL, type Api, createApi } from "../api/client";
import type { Auth0Config, Role } from "../api/types";
import { auth0Session, connectAuth0, type Auth0, type Session } from "../auth";
import { Mark } from "../components/Icon";
import { Auth0SignIn, PasswordSignIn, type Issued } from "../components/SignIn";
import { loadConfig } from "../config";
import { isRole, REVIEWERS } from "../roles";
import { remember, useRemembered } from "../storage";
import { Motion } from "../ui/motion";
import { ToastProvider } from "../ui/Toasts";
import type { Conversation } from "../views/AskView";
import { DeskContext, type DeskValue, OutsideContext } from "./context";
import { Shell } from "./Shell";

const ROLE_KEY = "friis.role";
const SESSION_KEY = "friis.session";

/** Where the page is between opening and someone being able to ask a question. */
type Stage =
  | { is: "loading" }
  | { is: "unreachable"; title: string; why: string }
  | { is: "open" } // development: no login, the role is chosen in the page
  | { is: "password" } // FRIIS's own login
  // `waiting`: logged in at Auth0 with an account that has no FRIIS role yet. It names
  // the account, so its owner can tell an administrator which one to approve.
  // `byEmail`: the owner approves from an email FRIIS sends (ADR-016), so the page tells
  // the person who waits that, and not to go and find an administrator.
  | { is: "auth0"; auth0: Auth0; problem: string | null; waiting?: string; byEmail?: boolean }
  | { is: "in"; session: Session };

/** FRIIS's own login lasts for this tab only (sessionStorage), never on disk. */
function keptLogin(): Issued | null {
  try {
    const kept = JSON.parse(window.sessionStorage.getItem(SESSION_KEY) ?? "null") as Issued | null;
    return kept && typeof kept.token === "string" && isRole(kept.role) ? kept : null;
  } catch {
    return null;
  }
}

function keepLogin(issued: Issued | null): void {
  try {
    if (issued) window.sessionStorage.setItem(SESSION_KEY, JSON.stringify(issued));
    else window.sessionStorage.removeItem(SESSION_KEY);
  } catch {
    // Storage is blocked: the session lasts until the page reloads.
  }
}

function said(problem: unknown, fallback: string): string {
  return problem instanceof ApiProblem ? (problem.detail ?? problem.title) : fallback;
}

/** Said on the login screen when Auth0 would not renew a token unseen. */
const ENDED = "Your login has ended. Log in again to continue.";

interface Linked {
  api: Api;
  apiUrl: string;
}

/**
 * The frame every screen is drawn in. It finds the API (config.json, read at run time),
 * asks it how to log in, and then gives each screen the API and who is asking.
 *
 * The page's HTML is written at build time, where there is no API and no reader: there
 * it is the opening screen, and the rest happens in the browser.
 */
export function Desk({
  children,
  api,
  apiUrl = "",
  connect = connectAuth0,
}: {
  children: ReactNode;
  /** The API to talk to; a stand-in in tests. Without it, config.json says where it is. */
  api?: Api;
  apiUrl?: string;
  /** Reaches Auth0; a stand-in in tests. */
  connect?: (config: Auth0Config) => Promise<Auth0>;
}) {
  const [found, setFound] = useState<Linked | null>(null);
  useEffect(() => {
    if (api) return;
    let current = true;
    void loadConfig().then((config) => {
      if (current) setFound({ api: createApi(config.apiUrl), apiUrl: config.apiUrl });
    });
    return () => {
      current = false;
    };
  }, [api]);
  const linked = useMemo<Linked | null>(() => (api ? { api, apiUrl } : found), [api, apiUrl, found]);
  // One address is outside the login: the page behind a button of FRIIS's email. Its
  // proof is the signed link it carries, so nobody is asked to log in and nothing of
  // the desk is drawn around it.
  const outside = OUTSIDE.has((usePathname() ?? "/").replace(/\/+$/, "") || "/");

  return (
    <Motion>
      <ToastProvider>
        {!linked ? (
          <Opening />
        ) : outside ? (
          <Outside api={linked.api}>{children}</Outside>
        ) : (
          <Door api={linked.api} apiUrl={linked.apiUrl} connect={connect}>
            {children}
          </Door>
        )}
      </ToastProvider>
    </Motion>
  );
}

/** The addresses drawn without a login (their folders in the static export). */
const OUTSIDE: ReadonlySet<string> = new Set(["/access"]);

/** A screen outside the login, in the door's own card. */
function Outside({ api, children }: { api: Api; children: ReactNode }) {
  const value = useMemo(() => ({ api }), [api]);
  return (
    <OutsideContext.Provider value={value}>
      <div className="door">
        <div className="door__card">
          <span className="door__mark">
            <Mark size={44} />
          </span>
          {children}
        </div>
      </div>
    </OutsideContext.Provider>
  );
}

/** Shown until the API has said how to log in. */
function Opening() {
  return (
    <div className="door">
      <div className="door__card door__card--bare">
        <span className="door__mark door__mark--beat">
          <Mark size={44} />
        </span>
        <p className="quiet">Opening FRIIS…</p>
      </div>
    </div>
  );
}

/** How many tickets wait for a decision: asked when the caller is a reviewer, again
    whenever they move between screens, and whenever a screen says the count changed. */
function useWaiting(api: Api, role: Role, reviewer: boolean): [number | null, () => void] {
  const pathname = usePathname();
  const [waiting, setWaiting] = useState<number | null>(null);
  const [again, setAgain] = useState(0);
  useEffect(() => {
    if (!reviewer) return;
    let current = true;
    api.listTickets(role, "pending").then(
      (tickets) => current && setWaiting(tickets.length),
      () => current && setWaiting(null),
    );
    return () => {
      current = false;
    };
  }, [api, role, reviewer, pathname, again]);
  const recount = useCallback(() => setAgain((n) => n + 1), []);
  return [reviewer ? waiting : null, recount];
}

function Door({
  api,
  apiUrl,
  connect,
  children,
}: Linked & { connect: (config: Auth0Config) => Promise<Auth0>; children: ReactNode }) {
  const [stage, setStage] = useState<Stage>({ is: "loading" });
  const kept = useRemembered(ROLE_KEY);
  const chosen: Role = isRole(kept) ? kept : "portfolio_manager";

  /** FRIIS's own login, just issued or kept from before a reload: the stage it opens. */
  const signedInWithPassword = useCallback(
    (issued: Issued): Stage => {
      api.useToken(issued.token);
      keepLogin(issued);
      const signOut = () => {
        api.useToken(null);
        keepLogin(null);
        setStage({ is: "password" });
      };
      return { is: "in", session: { name: issued.email, role: issued.role, signOut } };
    },
    [api],
  );

  /** Works out where the page stands. The API says how to log in; the page never
      decides that for itself. */
  const open = useCallback(async (): Promise<Stage> => {
    try {
      const config = await api.loginConfig();
      if (config.mode === "header") return { is: "open" };
      if (config.mode === "jwt") {
        const login = keptLogin();
        return login ? signedInWithPassword(login) : { is: "password" };
      }
      if (!config.auth0) throw new ApiProblem("The API named Auth0 without its settings", null);
      const auth0 = await connect(config.auth0);
      let back: boolean;
      try {
        back = await auth0.resume();
      } catch (problem) {
        // Auth0 sent the user back with an error instead of a login: an Action refused
        // it, or the tenant has no API with FRIIS's identifier. Its own words say which.
        const why = problem instanceof Error ? problem.message : "it gave no reason";
        return { is: "auth0", auth0, problem: `Auth0 did not complete the login: ${why}` };
      }
      if (!back) return { is: "auth0", auth0, problem: null };
      try {
        const ended = () => setStage({ is: "auth0", auth0, problem: ENDED });
        return { is: "in", session: await auth0Session(api, auth0, ended) };
      } catch (problem) {
        // Logged in at Auth0, and the API would not let them in (no FRIIS role). A new
        // account is in that state until an administrator approves it with a role.
        const words = said(problem, "FRIIS did not accept this login.");
        if (problem instanceof ApiProblem && problem.type === AWAITING_APPROVAL) {
          const byEmail = config.approval === "email";
          return { is: "auth0", auth0, problem: words, waiting: await auth0.name(), byEmail };
        }
        return { is: "auth0", auth0, problem: words };
      }
    } catch (problem) {
      return {
        is: "unreachable",
        title: problem instanceof ApiProblem ? problem.title : "FRIIS could not open",
        why: said(problem, "The sign-in service did not answer."),
      };
    }
  }, [api, connect, signedInWithPassword]);

  // The page opens once. In development React runs every effect twice, to find
  // effects that cannot be repeated, and this one cannot: a login that has just come
  // back from Auth0 carries a one-time code, and exchanging it twice fails the second
  // time. So the second run takes the first run's answer.
  const opening = useRef<{ by: typeof open; stage: Promise<Stage> } | null>(null);
  useEffect(() => {
    let current = true; // a reply that arrives after the page has moved on is dropped
    if (opening.current?.by !== open) opening.current = { by: open, stage: open() };
    void opening.current.stage.then((next) => {
      if (current) setStage(next);
    });
    return () => {
      current = false;
    };
  }, [open]);

  const session = stage.is === "in" ? stage.session : null;
  const role: Role = session ? session.role : chosen;
  const reviewer = REVIEWERS.has(role);
  const inside = stage.is === "in" || stage.is === "open";
  const [waiting, recount] = useWaiting(api, role, reviewer && inside);

  // The conversation on the Ask screen while another screen is open. It is one reader's:
  // it goes with the login (in development, with the role), and is never shown to the next.
  const conversation = useRef<Conversation | null>(null);
  const recall = useCallback(() => conversation.current, []);
  const keep = useCallback((left: Conversation) => {
    conversation.current = left;
  }, []);
  useEffect(
    () => () => {
      conversation.current = null;
    },
    [session, role],
  );

  const desk = useMemo<DeskValue>(
    () => ({
      api,
      apiUrl,
      role,
      reviewer,
      protected: session?.protected === true,
      session,
      chooseRole: (value) => remember(ROLE_KEY, value),
      waiting,
      recount,
      recall,
      keep,
    }),
    [api, apiUrl, role, reviewer, session, waiting, recount, recall, keep],
  );

  if (stage.is === "loading") return <Opening />;
  if (stage.is === "unreachable") {
    return (
      <div className="door">
        <div className="door__card" role="alert">
          <span className="door__mark">
            <Mark size={44} />
          </span>
          <h1>{stage.title}</h1>
          <p>{stage.why}</p>
          <p className="quiet">
            This page talks to the API at <span className="mono">{apiUrl}</span>.
          </p>
          <button type="button" className="button" onClick={() => void open().then(setStage)}>
            Try again
          </button>
        </div>
      </div>
    );
  }
  if (stage.is === "password" || stage.is === "auth0") {
    return (
      <div className="door">
        <div className="door__card">
          <span className="door__mark">
            <Mark size={44} />
          </span>
          {stage.is === "password" ? (
            <PasswordSignIn api={api} onSignedIn={(issued) => setStage(signedInWithPassword(issued))} />
          ) : (
            <Auth0SignIn
              problem={stage.problem}
              waiting={stage.waiting ?? null}
              byEmail={stage.byEmail === true}
              onLogin={() => void stage.auth0.login()}
              onSignup={() => void stage.auth0.signup()}
              onLogout={() => stage.auth0.logout()}
            />
          )}
        </div>
      </div>
    );
  }
  return (
    <DeskContext.Provider value={desk}>
      <Shell>{children}</Shell>
    </DeskContext.Provider>
  );
}
