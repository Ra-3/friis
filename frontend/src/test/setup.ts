import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

// Recent Node versions define their own `localStorage`, which is unusable without a
// file and hides jsdom's. Tests get a plain in-memory one, cleared between tests.
const kept = new Map<string, string>();
const storage: Storage = {
  getItem: (key) => kept.get(key) ?? null,
  setItem: (key, value) => void kept.set(key, String(value)),
  removeItem: (key) => void kept.delete(key),
  clear: () => kept.clear(),
  key: (index) => [...kept.keys()][index] ?? null,
  get length() {
    return kept.size;
  },
};
Object.defineProperty(window, "localStorage", { value: storage, configurable: true });

afterEach(() => {
  cleanup();
  kept.clear();
  window.location.hash = "";
});
