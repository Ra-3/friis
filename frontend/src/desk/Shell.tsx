"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { type PointerEvent, type ReactNode, useCallback, useEffect, useRef, useState } from "react";

import { LIST_LIMIT } from "../api/client";
import { Icon, type IconName, Mark } from "../components/Icon";
import { isRole, PROTECTED_VIEW_SAYS, ROLES } from "../roles";
import { screenOf, SCREENS } from "../screens";
import { THEME_CHOICES, type ThemeChoice, useTheme } from "../theme";
import { m, SPRING } from "../ui/motion";
import { CommandPalette } from "./CommandPalette";
import { useDesk } from "./context";

const THEME_ICONS: Record<ThemeChoice, IconName> = { system: "monitor", light: "sun", dark: "moon" };
/** How long "g" waits for the key that says where to go. */
const CHORD_MS = 1200;

/** Typing in a field is typing, never a shortcut. */
function typing(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName);
}

/** Tells the surface under the pointer where the pointer is, so its light can follow
    (base.css). Two style properties on one element: nothing is drawn again. */
function light(event: PointerEvent<HTMLElement>) {
  const surface = (event.target as Element).closest?.<HTMLElement>(".panel, .tile, .start, .answer");
  if (!surface) return;
  const box = surface.getBoundingClientRect();
  surface.style.setProperty("--mx", `${event.clientX - box.left}px`);
  surface.style.setProperty("--my", `${event.clientY - box.top}px`);
}

/** The frame around every screen: the rail (where you are, who is asking, the theme),
    the command palette, and the keys that move between screens. */
export function Shell({ children }: { children: ReactNode }) {
  const desk = useDesk();
  const router = useRouter();
  const view = screenOf(usePathname());
  const [theme, setTheme] = useTheme();
  const [palette, setPalette] = useState(false);
  const chord = useRef(0); // when "g" was last pressed

  const onKey = useCallback(
    (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPalette((open) => !open);
        return;
      }
      if (event.metaKey || event.ctrlKey || event.altKey || typing(event.target)) return;
      if (event.key === "g") {
        chord.current = event.timeStamp;
        return;
      }
      if (event.timeStamp - chord.current < CHORD_MS) {
        chord.current = 0;
        const screen = SCREENS.find((item) => item.key === event.key);
        if (screen) router.push(screen.href);
        return;
      }
      if (event.key === "/") {
        // The question box; in a conversation it is closed, and its button opens it.
        const question = document.getElementById("question");
        const opener = document.getElementById("ask-open");
        if (question ?? opener) event.preventDefault();
        if (question) question.focus();
        else opener?.click();
      }
    },
    [router],
  );
  useEffect(() => {
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onKey]);

  const { session, waiting, reviewer } = desk;
  const many = waiting != null && waiting >= LIST_LIMIT;

  return (
    <div className="desk">
      <div className="desk__aura" aria-hidden="true" />
      <a className="skip" href="#main">
        Skip to the content
      </a>
      <header className="rail">
        <div className="rail__top">
          <Link className="rail__brand" href="/">
            <Mark />
            <span>FRIIS</span>
          </Link>
          <p className="rail__what">Finance risk and investment intelligence</p>
        </div>

        <button type="button" className="rail__find" onClick={() => setPalette(true)}>
          <Icon name="search" size={16} />
          <span>Find or jump to</span>
          <kbd aria-hidden="true">⌘K</kbd>
        </button>

        <nav aria-label="Sections" className="nav">
          <ul>
            {SCREENS.map((screen) => (
              <li key={screen.view}>
                <Link
                  href={screen.href}
                  className="nav__link"
                  aria-current={view === screen.view ? "page" : undefined}
                >
                  {view === screen.view && (
                    <m.span layoutId="nav-here" className="nav__here" aria-hidden="true" transition={SPRING} />
                  )}
                  <Icon name={screen.icon} />
                  <span className="nav__label">{screen.label}</span>
                  {screen.view === "queue" && waiting != null && waiting > 0 && (
                    <span className="nav__count" aria-label={`${many ? `${LIST_LIMIT} or more` : waiting} waiting`}>
                      {many ? `${LIST_LIMIT}+` : waiting}
                    </span>
                  )}
                  {screen.reviewers && !reviewer && (
                    <span className="nav__lock" aria-hidden="true" title="For reviewers">
                      <Icon name="lock" size={13} />
                    </span>
                  )}
                </Link>
              </li>
            ))}
          </ul>
        </nav>

        <div className="rail__foot">
          {session ? (
            <div className="who">
              <span className="who__face" aria-hidden="true">
                {session.name.slice(0, 1).toUpperCase()}
              </span>
              <p className="who__name">
                Signed in as <strong>{session.name}</strong>
              </p>
              <p className="who__role">
                {ROLES.find((option) => option.value === session.role)?.label ?? session.role}
              </p>
              {session.protected && (
                <p className="who__protected">
                  <span className="badge badge--quiet" title={PROTECTED_VIEW_SAYS}>
                    Protected view
                  </span>
                </p>
              )}
              <button type="button" className="who__out" onClick={session.signOut}>
                <Icon name="logout" size={15} />
                Sign out
              </button>
            </div>
          ) : (
            <div className="who who--open">
              <label htmlFor="role">Your role</label>
              <div className="select">
                <select
                  id="role"
                  value={desk.role}
                  onChange={(change) => isRole(change.target.value) && desk.chooseRole(change.target.value)}
                >
                  {ROLES.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
                <Icon name="down" size={15} />
              </div>
              <p className="who__note">Development mode: the role is chosen here, not signed in.</p>
            </div>
          )}
          {/* The choice in force is the one marked: "System" follows the device. */}
          <div className="theme" role="radiogroup" aria-label="Theme">
            {THEME_CHOICES.map((choice) => (
              <button
                key={choice.value}
                type="button"
                role="radio"
                aria-checked={theme === choice.value}
                aria-label={choice.label}
                title={`${choice.label} theme`}
                onClick={() => setTheme(choice.value)}
              >
                {theme === choice.value && (
                  <m.span layoutId="theme-on" className="theme__on" aria-hidden="true" transition={SPRING} />
                )}
                <Icon name={THEME_ICONS[choice.value]} size={16} />
              </button>
            ))}
          </div>
        </div>
      </header>

      <main id="main" className="desk__main" tabIndex={-1} onPointerMove={light}>
        {/* Keyed by the screen, so each one arrives with the same short rise. */}
        <div key={view} className="page">
          {children}
        </div>
      </main>

      <CommandPalette open={palette} onClose={() => setPalette(false)} theme={theme} onTheme={setTheme} />
    </div>
  );
}
