import { useEffect, useState } from "react";

import { recall, remember } from "./storage";

/** "system" follows the device; "light" and "dark" are the reader's own choice. */
export type ThemeChoice = "system" | "light" | "dark";
export const THEME_KEY = "friis.theme";
export const THEME_CHOICES: { value: ThemeChoice; label: string }[] = [
  { value: "system", label: "System" },
  { value: "light", label: "Light" },
  { value: "dark", label: "Dark" },
];

function kept(): ThemeChoice {
  const choice = recall(THEME_KEY);
  return choice === "light" || choice === "dark" ? choice : "system";
}

/**
 * Applies a choice to the page. The stylesheet does the rest: every colour is a pair
 * (light-dark()), and the root's `color-scheme` picks which half is used. With no
 * `data-theme` the root says "light dark", so the device decides and the page follows
 * it live; with one, the reader's choice wins. index.html applies the kept choice
 * before the first paint, so a dark page never flashes light.
 */
export function applyTheme(choice: ThemeChoice): void {
  const root = document.documentElement;
  if (choice === "system") delete root.dataset.theme;
  else root.dataset.theme = choice;
}

/** The reader's theme choice, remembered between visits, and how to change it. */
export function useTheme(): [ThemeChoice, (choice: ThemeChoice) => void] {
  const [choice, setChoice] = useState<ThemeChoice>(kept);
  useEffect(() => applyTheme(choice), [choice]);
  return [
    choice,
    (next) => {
      remember(THEME_KEY, next);
      setChoice(next);
    },
  ];
}
