/**
 * Where the API is. The address is read at run time from config.json, at the site's
 * root, so one build can be pointed at any backend (a laptop, AWS, Azure) by replacing
 * that one small file; nothing is compiled in.
 *
 * How to log in is not set here: the API says (GET /api/v1/auth/config), so the
 * page and the API can never disagree about it.
 */
export interface Config {
  apiUrl: string;
}

const FALLBACK: Config = { apiUrl: "http://localhost:8000" };

/** The path the site is served under: empty at a host's root, "/<repository>" on
    GitHub Pages (next.config.ts sets it at build time). */
export const BASE_PATH = process.env.NEXT_PUBLIC_BASE_PATH ?? "";

export async function loadConfig(fetcher: typeof fetch = fetch): Promise<Config> {
  try {
    const response = await fetcher(`${BASE_PATH}/config.json`, { cache: "no-store" });
    if (!response.ok) return FALLBACK;
    const found = (await response.json()) as Partial<Config>;
    const apiUrl = typeof found.apiUrl === "string" && found.apiUrl ? found.apiUrl : FALLBACK.apiUrl;
    return { apiUrl };
  } catch {
    return FALLBACK;
  }
}
