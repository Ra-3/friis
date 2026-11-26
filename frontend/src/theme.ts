import { useEffect } from "react";

import { remember, useRemembered } from "./storage";
import { THEME_KEY } from "./themeScript";

/** "system" follows the device; "light" and "dark" are the reader's own choice. */
export type ThemeChoice = "system" | "light" | "dark";
export const THEME_CHOICES: { value: ThemeChoice; label: string }[] = [
  { value: "system", label: "System" },
  { value: "light", label: "Light" },
  { value: "dark", label: "Dark" },
];

function chosen(kept: string | null): ThemeChoice {
  return kept === "light" || kept === "dark" ? kept : "system";
}

/**
 * Applies a choice to the page. The stylesheet does the rest: every colour is a pair
 * (light-dark()), and the root's `color-scheme` picks which half is used. With no
 * `data-theme` the root says "light dark", so the device decides and the page follows
 * it live; with one, the reader's choice wins.
 */
export function applyTheme(choice: ThemeChoice): void {
  const root = document.documentElement;
  if (choice === "system") delete root.dataset.theme;
  else root.dataset.theme = choice;
}

/**
 * The reader's theme choice, remembered between visits, and how to change it. The
 * script in the document's head applied it before the first paint (themeScript.ts);
 * this keeps the page in step afterwards, also when another tab changes the choice.
 */
export function useTheme(): [ThemeChoice, (choice: ThemeChoice) => void] {
  const choice = chosen(useRemembered(THEME_KEY));
  useEffect(() => applyTheme(choice), [choice]);
  return [choice, (next) => remember(THEME_KEY, next)];
}
