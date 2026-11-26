import { vi } from "vitest";

/**
 * Where the page is, for the tests: what next/navigation would say in a browser. The
 * tests have no Next.js router, so setup.ts puts this in its place. A test names the
 * address before it draws the page (`goTo`), and reads `router` to see where a link or
 * a key sent the reader.
 */
export const address = { pathname: "/", search: "" };

export const router = {
  push: vi.fn<(href: string) => void>(),
  replace: vi.fn<(href: string) => void>(),
  back: vi.fn(),
  prefetch: vi.fn(),
};

export function goTo(href: string): void {
  const [pathname = "/", search = ""] = href.split("?");
  address.pathname = pathname || "/";
  address.search = search;
}
