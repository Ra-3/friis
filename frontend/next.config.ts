import type { NextConfig } from "next";

/**
 * The web client is built as a static export: plain files in `out/` that any web
 * server can serve (nginx in the container, GitHub Pages), with no Node.js process in
 * production. Next.js is the build tool and the router; the API stays FastAPI.
 *
 * Nothing about a deployment is compiled in. The API's address is read at run time
 * from config.json at the site's root (src/config.ts), so one build serves any backend.
 */

// Next.js reports anonymous usage to its maker on every build and dev run unless told
// not to. FRIIS's tools report nothing (the security scan runs with its metrics off
// too), so it is switched off here, for every machine and for CI, before Next.js looks.
process.env.NEXT_TELEMETRY_DISABLED ??= "1";

// The path the site is served under. Empty at a host's root; GitHub Pages serves a
// repository at /<repository>, so its workflow sets FRIIS_BASE_PATH.
const basePath = process.env.FRIIS_BASE_PATH ?? "";

const config: NextConfig = {
  output: "export",
  // Every screen is a folder with its own index.html (/queue/index.html), which any
  // static file server finds without a rewrite rule.
  trailingSlash: true,
  basePath,
  // The page fetches config.json itself, so it needs to know the base path.
  env: { NEXT_PUBLIC_BASE_PATH: basePath },
  // No image optimisation server exists in a static export.
  images: { unoptimized: true },
  reactStrictMode: true,
  devIndicators: false,
  // The repository's notes for coding agents are its own AGENTS.md, at the root:
  // `next dev` is not to write a second one here.
  agentRules: false,
  // This folder is the whole project for the bundler; the repository root has its own
  // package.json (the Neon tooling), which is not part of the web client.
  turbopack: { root: import.meta.dirname },
};

export default config;
