import { useCallback, useEffect, useState } from "react";

import { ApiProblem, LIST_LIMIT, type Api } from "./api/client";
import type { Auth0Config, Role } from "./api/types";
import { auth0Session, connectAuth0, type Auth0, type Session } from "./auth";
import { Icon, type IconName } from "./components/Icon";
import { Auth0SignIn, PasswordSignIn, type Issued } from "./components/SignIn";
import { isRole, REVIEWERS, ROLES } from "./roles";
import { recall, remember } from "./storage";
import { THEME_CHOICES, type ThemeChoice, useTheme } from "./theme";
import { useHashRoute, type View } from "./useHashRoute";
import { AskView } from "./views/AskView";
import { OperationsView } from "./views/OperationsView";
import { QueueView } from "./views/QueueView";
import { StatusView } from "./views/StatusView";

const NAVIGATION: { view: View; label: string; icon: IconName; reviewers?: boolean }[] = [
  { view: "ask", label: "Ask", icon: "ask" },
  { view: "queue", label: "Sign-off queue", icon: "queue", reviewers: true },
  { view: "operations", label: "Operations", icon: "operations", reviewers: true },
  { view: "status", label: "Service status", icon: "status" },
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
  const { view, query } = useHashRoute();
  const [theme, setTheme] = useTheme();
  const [waiting, setWaiting] = useState<number | null>(null); // tickets awaiting a decision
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
  const reviewer = REVIEWERS.has(asking);

  return (
    <Shell
      api={api}
      apiUrl={apiUrl}
      view={view}
      request={query.get("request")}
      asking={asking}
      reviewer={reviewer}
      waiting={waiting}
      onWaiting={setWaiting}
      theme={theme}
      onTheme={setTheme}
    >
      {session ? (
        <div className="rail__who">
          <p>
            Signed in as <strong>{session.name}</strong>
          </p>
          <p className="rail__quiet">
            {ROLES.find((option) => option.value === session.role)?.label ?? session.role}
          </p>
          <button type="button" className="rail__button" onClick={session.signOut}>
            Sign out
          </button>
        </div>
      ) : (
        <div className="rail__who">
          <label htmlFor="role">Your role</label>
          <select id="role" value={role} onChange={(change) => chooseRole(change.target.value)}>
            {ROLES.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
          <p className="rail__quiet">Development mode: the role is chosen here, not signed in.</p>
        </div>
      )}
    </Shell>
  );
}

/** The frame around every view: the navigation rail, who is asking, and the theme. */
function Shell({
  api,
  apiUrl,
  view,
  request,
  asking,
  reviewer,
  waiting,
  onWaiting,
  theme,
  onTheme,
  children,
}: {
  api: Api;
  apiUrl: string;
  view: View;
  request: string | null;
  asking: Role;
  reviewer: boolean;
  waiting: number | null;
  onWaiting: (count: number | null) => void;
  theme: ThemeChoice;
  onTheme: (choice: ThemeChoice) => void;
  children: React.ReactNode;
}) {
  // How many tickets wait for a decision, beside the queue's name: asked when the
  // caller is a reviewer, and again whenever they move between views.
  useEffect(() => {
    if (!reviewer) return;
    let current = true;
    api.listTickets(asking, "pending").then(
      (found) => current && onWaiting(found.length),
      () => current && onWaiting(null),
    );
    return () => {
      current = false;
    };
  }, [api, asking, reviewer, view, onWaiting]);

  return (
    <div className="shell">
      <header className="rail">
        <a className="rail__name" href="#/ask">
          <span className="rail__mark" aria-hidden="true">
            F
          </span>
          FRIIS
        </a>
        <p className="rail__what">Finance risk and investment intelligence</p>
        <nav aria-label="Sections">
          <ul>
            {NAVIGATION.map((item) => (
              <li key={item.view}>
                <a href={`#/${item.view}`} aria-current={view === item.view ? "page" : undefined}>
                  <Icon name={item.icon} />
                  <span>{item.label}</span>
                  {item.view === "queue" && reviewer && waiting != null && waiting > 0 && (
                    <span
                      className="rail__count"
                      aria-label={`${waiting >= LIST_LIMIT ? `${LIST_LIMIT} or more` : waiting} waiting`}
                    >
                      {waiting >= LIST_LIMIT ? `${LIST_LIMIT}+` : waiting}
                    </span>
                  )}
                </a>
              </li>
            ))}
          </ul>
        </nav>
        <div className="rail__foot">
          {children}
          {/* The choice in force is the one marked: "System" follows the device. */}
          <div className="rail__theme" role="radiogroup" aria-label="Theme">
            {THEME_CHOICES.map((choice) => (
              <button
                key={choice.value}
                type="button"
                role="radio"
                aria-checked={theme === choice.value}
                onClick={() => onTheme(choice.value)}
              >
                {choice.label}
              </button>
            ))}
          </div>
        </div>
      </header>
      <main>
        {view === "ask" && <AskView api={api} role={asking} />}
        {view === "queue" && <QueueView api={api} role={asking} />}
        {view === "operations" && (
          <OperationsView api={api} role={asking} apiUrl={apiUrl} openRequest={request} />
        )}
        {view === "status" && <StatusView api={api} apiUrl={apiUrl} />}
      </main>
    </div>
  );
}
