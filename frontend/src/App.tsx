import { useState } from "react";

import type { Api } from "./api/client";
import type { Role } from "./api/types";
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

export function App({ api, apiUrl }: { api: Api; apiUrl: string }) {
  const view = useHashRoute();
  const [role, setRole] = useState<Role>(() => {
    const kept = recall(ROLE_KEY);
    return isRole(kept) ? kept : "portfolio_manager";
  });

  function chooseRole(value: string) {
    if (!isRole(value)) return;
    setRole(value);
    remember(ROLE_KEY, value);
  }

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
        <div className="rail__role">
          <label htmlFor="role">Your role</label>
          <select id="role" value={role} onChange={(change) => chooseRole(change.target.value)}>
            {ROLES.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
          <p className="quiet">Chosen here until sign-in is built.</p>
        </div>
      </header>
      <main>
        {view === "ask" && <AskView api={api} role={role} />}
        {view === "queue" && <QueueView api={api} role={role} />}
        {view === "status" && <StatusView api={api} apiUrl={apiUrl} />}
      </main>
    </div>
  );
}
