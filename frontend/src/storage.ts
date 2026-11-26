import { useSyncExternalStore } from "react";

/** Remember a small choice between visits; work without storage (private windows). */
export function recall(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

const listeners = new Set<() => void>();

export function remember(key: string, value: string): void {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // Storage is blocked: the choice lasts for this visit only.
  }
  for (const heard of listeners) heard();
}

function subscribe(heard: () => void): () => void {
  listeners.add(heard);
  window.addEventListener("storage", heard); // the same choice made in another tab
  return () => {
    listeners.delete(heard);
    window.removeEventListener("storage", heard);
  };
}

/**
 * A remembered choice, read the way React asks for anything that lives outside it.
 * The page is first drawn at build time, where there is no storage: there the value is
 * `null`, and the reader's own value arrives when the page wakes in their browser, with
 * no mismatch between the two.
 */
export function useRemembered(key: string): string | null {
  return useSyncExternalStore(
    subscribe,
    () => recall(key),
    () => null,
  );
}
