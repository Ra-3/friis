/**
 * Where the API is. The address is read at run time from config.json, next to
 * index.html, so one build can be pointed at any backend (a laptop, AWS, Azure)
 * by replacing that one small file; nothing is compiled in.
 */
export interface Config {
  apiUrl: string;
}

const FALLBACK: Config = { apiUrl: "http://localhost:8000" };

export async function loadConfig(fetcher: typeof fetch = fetch): Promise<Config> {
  try {
    const response = await fetcher("config.json", { cache: "no-store" });
    if (!response.ok) return FALLBACK;
    const found = (await response.json()) as Partial<Config>;
    return typeof found.apiUrl === "string" && found.apiUrl ? { apiUrl: found.apiUrl } : FALLBACK;
  } catch {
    return FALLBACK;
  }
}
