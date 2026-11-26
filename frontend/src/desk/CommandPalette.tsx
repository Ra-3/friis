"use client";

import { motion } from "motion/react";
import { useRouter } from "next/navigation";
import { type KeyboardEvent, useEffect, useId, useMemo, useRef, useState } from "react";

import { Icon, type IconName } from "../components/Icon";
import { ROLES } from "../roles";
import { SCREENS } from "../screens";
import { SUGGESTIONS } from "../suggestions";
import { THEME_CHOICES, type ThemeChoice } from "../theme";
import { EASE_OUT, Presence } from "../ui/motion";
import { useDesk } from "./context";

interface Command {
  id: string;
  group: string;
  label: string;
  hint?: string;
  icon: IconName;
  /** The keys that do the same without the palette. */
  keys?: string;
  run: () => void;
}

const THEME_ICONS: Record<ThemeChoice, IconName> = { system: "monitor", light: "sun", dark: "moon" };
/** A request ID, as the API writes them: long enough not to be a word. */
const REQUEST_ID = /^[A-Za-z0-9][A-Za-z0-9_.:-]{7,}$/;

/**
 * Everything the interface can do, one search away (Ctrl or Cmd + K): go to a screen,
 * start from an example question, change the theme or the role, open a request by ID.
 */
export function CommandPalette({
  open,
  onClose,
  theme,
  onTheme,
}: {
  open: boolean;
  onClose: () => void;
  theme: ThemeChoice;
  onTheme: (choice: ThemeChoice) => void;
}) {
  return (
    <Presence>
      {open && <Palette key="palette" onClose={onClose} theme={theme} onTheme={onTheme} />}
    </Presence>
  );
}

function Palette({
  onClose,
  theme,
  onTheme,
}: {
  onClose: () => void;
  theme: ThemeChoice;
  onTheme: (choice: ThemeChoice) => void;
}) {
  const desk = useDesk();
  const router = useRouter();
  const base = useId();
  const [words, setWords] = useState("");
  const [at, setAt] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLDivElement>(null);

  useEffect(() => {
    // Opened from the keyboard or a button: typing starts at once, and closing gives
    // the focus back to where it was.
    const before = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    input.current?.focus();
    return () => before?.focus();
  }, []);

  const commands = useMemo<Command[]>(() => {
    const all: Command[] = [];
    for (const screen of SCREENS) {
      all.push({
        id: `go-${screen.view}`,
        group: "Go to",
        label: screen.label,
        hint: screen.reviewers && !desk.reviewer ? "For reviewers" : screen.hint,
        icon: screen.icon,
        keys: `G ${screen.key.toUpperCase()}`,
        run: () => router.push(screen.href),
      });
    }
    for (const suggestion of SUGGESTIONS) {
      all.push({
        id: `ask-${suggestion.question}`,
        group: "Start from a question",
        label: suggestion.question,
        hint: suggestion.shows,
        icon: "ask",
        run: () => router.push(`/?ask=${encodeURIComponent(suggestion.question)}`),
      });
    }
    for (const choice of THEME_CHOICES) {
      all.push({
        id: `theme-${choice.value}`,
        group: "Theme",
        label: `${choice.label} theme`,
        hint: theme === choice.value ? "In use" : undefined,
        icon: THEME_ICONS[choice.value],
        run: () => onTheme(choice.value),
      });
    }
    if (desk.session) {
      all.push({ id: "sign-out", group: "Session", label: "Sign out", icon: "logout", run: desk.session.signOut });
    } else {
      for (const role of ROLES) {
        all.push({
          id: `role-${role.value}`,
          group: "Ask as",
          label: role.label,
          hint: desk.role === role.value ? "In use" : undefined,
          icon: "person",
          run: () => desk.chooseRole(role.value),
        });
      }
    }
    return all;
  }, [desk, router, theme, onTheme]);

  const shown = useMemo<Command[]>(() => {
    const asked = words.trim().toLowerCase();
    if (!asked) return commands;
    const found = commands.filter((command) =>
      `${command.group} ${command.label} ${command.hint ?? ""}`.toLowerCase().includes(asked),
    );
    // What starts with the words comes first: "op" finds Operations before "Stop".
    found.sort(
      (a, b) =>
        Number(b.label.toLowerCase().startsWith(asked)) - Number(a.label.toLowerCase().startsWith(asked)),
    );
    if (desk.reviewer && REQUEST_ID.test(words.trim())) {
      const id = words.trim();
      found.push({
        id: "open-request",
        group: "Operations",
        label: `Open request ${id}`,
        hint: "Its steps, and its trace",
        icon: "operations",
        run: () => router.push(`/operations/?request=${encodeURIComponent(id)}`),
      });
    }
    return found;
  }, [commands, words, desk.reviewer, router]);

  const active = Math.min(at, Math.max(shown.length - 1, 0));

  function run(command: Command | undefined) {
    if (!command) return;
    onClose();
    command.run();
  }

  function onKey(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === "Escape") {
      event.preventDefault();
      onClose();
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      const next = (active + step + shown.length) % Math.max(shown.length, 1);
      setAt(next);
      list.current?.querySelector(`[data-index="${next}"]`)?.scrollIntoView?.({ block: "nearest" });
    } else if (event.key === "Enter") {
      event.preventDefault();
      run(shown[active]);
    } else if (event.key === "Tab") {
      event.preventDefault(); // one field: the focus stays in it while the palette is open
    }
  }

  return (
    <div className="palette" onKeyDown={onKey}>
      <motion.button
        type="button"
        className="scrim"
        aria-label="Close the command palette"
        tabIndex={-1}
        onClick={onClose}
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        transition={{ duration: 0.16 }}
      />
      <motion.div
        className="palette__box"
        role="dialog"
        aria-modal="true"
        aria-label="Command palette"
        initial={{ opacity: 0, y: -14, scale: 0.97 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        exit={{ opacity: 0, y: -8, scale: 0.98 }}
        transition={{ duration: 0.2, ease: EASE_OUT }}
      >
        <div className="palette__ask">
          <Icon name="search" />
          <input
            ref={input}
            role="combobox"
            aria-label="Find a screen, a question or a setting"
            aria-expanded="true"
            aria-controls={`${base}-list`}
            aria-activedescendant={shown[active] ? `${base}-${active}` : undefined}
            aria-autocomplete="list"
            placeholder="Find a screen, a question or a setting"
            autoComplete="off"
            spellCheck={false}
            value={words}
            onChange={(change) => {
              setWords(change.target.value);
              setAt(0);
            }}
          />
          <kbd aria-hidden="true">Esc</kbd>
        </div>
        <div className="palette__list" id={`${base}-list`} role="listbox" aria-label="Commands" ref={list}>
          {shown.length === 0 && <p className="palette__none">Nothing matches “{words.trim()}”.</p>}
          {shown.map((command, index) => (
            <div key={command.id} className="palette__entry">
              {command.group !== shown[index - 1]?.group && (
                <p className="palette__group" role="presentation">
                  {command.group}
                </p>
              )}
              <div
                id={`${base}-${index}`}
                role="option"
                data-index={index}
                aria-selected={index === active}
                className="palette__option"
                onPointerMove={() => setAt(index)}
                onClick={() => run(command)}
              >
                <Icon name={command.icon} size={17} />
                <span className="palette__label">{command.label}</span>
                {command.hint && <span className="palette__hint">{command.hint}</span>}
                {command.keys && (
                  <kbd aria-hidden="true" className="palette__keys">
                    {command.keys}
                  </kbd>
                )}
              </div>
            </div>
          ))}
        </div>
        <p className="palette__foot" aria-hidden="true">
          <span>
            <kbd>↑</kbd>
            <kbd>↓</kbd> to move
          </span>
          <span>
            <kbd>↵</kbd> to choose
          </span>
          <span>
            <kbd>/</kbd> goes to the question box
          </span>
        </p>
      </motion.div>
    </div>
  );
}
