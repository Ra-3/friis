import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { MotionGlobalConfig } from "motion/react";
import { afterEach, vi } from "vitest";

import { goTo, router } from "./navigation";

// jsdom draws no frames, so nothing can animate: every movement ends where it would
// have ended, and what leaves the page is removed at once (ui/motion.tsx).
MotionGlobalConfig.skipAnimations = true;

// The tests run without Next.js: its router and its link are stood in for here.
// navigation.ts holds the address a test names and records where the page was sent.
vi.mock("next/navigation", async () => {
  const { address, router } = await import("./navigation");
  return {
    usePathname: () => address.pathname,
    useSearchParams: () => new URLSearchParams(address.search),
    useRouter: () => router,
  };
});
vi.mock("next/link", async () => {
  const { createElement } = await import("react");
  return {
    default: ({ href, children, ...rest }: { href: string; children?: unknown } & Record<string, unknown>) =>
      createElement("a", { href, ...rest }, children as never),
  };
});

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
  window.sessionStorage.clear();
  delete document.documentElement.dataset.theme;
  goTo("/");
  router.push.mockClear();
  router.replace.mockClear();
});
