"use client";

import { motion } from "motion/react";
import { useId, type KeyboardEvent, type ReactNode } from "react";

import { SPRING } from "../ui/motion";

export interface Tab<T extends string> {
  id: T;
  label: string;
  /** A count shown beside the label, e.g. the number of sources. */
  count?: number;
}

/** A row of tabs. Arrow keys move between them, as the pattern expects; a line under
    the open tab slides to the next one. */
export function Tabs<T extends string>({
  tabs,
  active,
  onChange,
  label,
  children,
}: {
  tabs: Tab<T>[];
  active: T;
  onChange: (id: T) => void;
  label: string;
  children: ReactNode;
}) {
  const base = useId();

  function onKey(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
    const at = tabs.findIndex((tab) => tab.id === active);
    const step = event.key === "ArrowRight" ? 1 : -1;
    const next = tabs[(at + step + tabs.length) % tabs.length];
    if (!next) return;
    onChange(next.id);
    document.getElementById(`${base}-${next.id}`)?.focus(); // the focus follows the open tab
  }

  return (
    <div className="tabs">
      <div className="tabs__list" role="tablist" aria-label={label} onKeyDown={onKey}>
        {tabs.map((tab) => (
          <button
            key={tab.id}
            type="button"
            role="tab"
            id={`${base}-${tab.id}`}
            aria-selected={tab.id === active}
            aria-controls={`${base}-panel`}
            tabIndex={tab.id === active ? 0 : -1}
            className="tabs__tab"
            onClick={() => onChange(tab.id)}
          >
            {tab.label}
            {tab.count != null && <span className="tabs__count">{tab.count}</span>}
            {tab.id === active && (
              <motion.span layoutId={`${base}-line`} className="tabs__line" aria-hidden="true" transition={SPRING} />
            )}
          </button>
        ))}
      </div>
      <div
        className="tabs__panel"
        role="tabpanel"
        id={`${base}-panel`}
        aria-labelledby={`${base}-${active}`}
      >
        {/* Keyed by the tab, so what a tab holds arrives each time it is opened. */}
        <div key={active} className="tabs__inner">
          {children}
        </div>
      </div>
    </div>
  );
}
