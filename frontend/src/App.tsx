import { useCallback, useEffect, useState } from "react";

import { ApiProblem, type Api } from "./api/client";
import type { Auth0Config, Role } from "./api/types";
import { auth0Session, connectAuth0, type Auth0, type Session } from "./auth";
import { Auth0SignIn, PasswordSignIn, type Issued } from "./components/SignIn";
import { isRole, ROLES } from "./roles";
import { recall, remember } from "./storage";
import { useHashRoute, type View } from "./useHashRoute";
import { AskView } from "./views/AskView";
import { QueueView } from "./views/QueueView";
import { StatusView } from "./views/StatusView";

const NAVIGATION: { view: View; label: string }[] = [
  { view: "ask", label: "Ask" },
  { view: "queue", label: "Sign-off queue" },
  { view: "status", label: "Service status" },
];
const ROLE_KEY = "friis.role";
const SESSION_KEY = "friis.session";

/** Where the page is between opening and someone being able to ask a question. */
type Stage =
  | { is: "loading" }
  | { is: "unreachable"; why: string }
  | { is: "open" } // development: no login, the role is chosen in the page
  | { is: "password" } // FRIIS's own login
  | { is: "auth0"; auth0: Auth0; problem: string | null }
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

export function App({
  api,
  apiUrl,
  connect = connectAuth0,
}: {
  api: Api;
  apiUrl: string;
  /** Reaches Auth0; a stand-in in tests. */
  connect?: (config: Auth0Config) => Promise<Auth0>;
}) {
  const view = useHashRoute();
  const [stage, setStage] = useState<Stage>({ is: "loading" });
  const [role, setRole] = useState<Role>(() => {
    const kept = recall(ROLE_KEY);
    return isRole(kept) ? kept : "portfolio_manager";
  });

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
        const kept = keptLogin();
        return kept ? signedInWithPassword(kept) : { is: "password" };
      }
      if (!config.auth0) throw new ApiProblem("The API named Auth0 without its settings", null);
      const auth0 = await connect(config.auth0);
      if (!(await auth0.resume())) return { is: "auth0", auth0, problem: null };
      try {
        return { is: "in", session: await auth0Session(api, auth0) };
      } catch (problem) {
        // Logged in at Auth0, and the API would not let them in (no FRIIS role).
        return { is: "auth0", auth0, problem: said(problem, "FRIIS did not accept this login.") };
      }
    } catch (problem) {
      return { is: "unreachable", why: said(problem, "The sign-in service did not answer.") };
    }
  }, [api, connect, signedInWithPassword]);

  useEffect(() => {
    let current = true; // a reply that arrives after the page has moved on is dropped
    void open().then((next) => {
      if (current) setStage(next);
    });
    return () => {
      current = false;
    };
  }, [open]);

  function chooseRole(value: string) {
    if (!isRole(value)) return;
    setRole(value);
    remember(ROLE_KEY, value);
  }

  if (stage.is === "loading") {
    return (
      <div className="shell shell--signed-out">
        <main>
          <p className="quiet door">Opening FRIIS…</p>
        </main>
      </div>
    );
  }
  if (stage.is === "unreachable") {
    return (
      <div className="shell shell--signed-out">
        <main>
          <div className="door" role="alert">
            <h1>FRIIS is not reachable</h1>
            <p>{stage.why}</p>
            <p className="quiet">This page talks to the API at {apiUrl}.</p>
            <button type="button" className="button" onClick={() => void open().then(setStage)}>
              Try again
            </button>
          </div>
        </main>
      </div>
    );
  }
  if (stage.is === "password" || stage.is === "auth0") {
    return (
      <div className="shell shell--signed-out">
        <main>
          {stage.is === "password" ? (
            <PasswordSignIn
              api={api}
              onSignedIn={(issued) => setStage(signedInWithPassword(issued))}
            />
          ) : (
            <Auth0SignIn
              problem={stage.problem}
              onLogin={() => void stage.auth0.login()}
              onLogout={() => stage.auth0.logout()}
            />
          )}
        </main>
      </div>
    );
  }
  const session = stage.is === "in" ? stage.session : null;
  const asking: Role = session ? session.role : role;

  return (
    <div className="shell">
      <header className="rail">
        <a className="rail__name" href="#/ask">
          FRIIS
        </a>
        <p className="rail__what">Finance risk and investment intelligence</p>
        <nav aria-label="Sections">
          <ul>
            {NAVIGATION.map((item) => (
              <li key={item.view}>
                <a href={`#/${item.view}`} aria-current={view === item.view ? "page" : undefined}>
                  {item.label}
                </a>
              </li>
            ))}
          </ul>
        </nav>
        {session ? (
          <div className="rail__role">
            <p>
              Signed in as <strong>{session.name}</strong>
            </p>
            <p className="quiet">
              {ROLES.find((option) => option.value === session.role)?.label ?? session.role}
            </p>
            <button type="button" className="button button--plain" onClick={session.signOut}>
              Sign out
            </button>
          </div>
        ) : (
          <div className="rail__role">
            <label htmlFor="role">Your role</label>
            <select id="role" value={role} onChange={(change) => chooseRole(change.target.value)}>
              {ROLES.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
            <p className="quiet">Development mode: the role is chosen here, not signed in.</p>
          </div>
        )}
      </header>
      <main>
        {view === "ask" && <AskView api={api} role={asking} />}
        {view === "queue" && <QueueView api={api} role={asking} />}
        {view === "status" && <StatusView api={api} apiUrl={apiUrl} />}
      </main>
    </div>
  );
}
