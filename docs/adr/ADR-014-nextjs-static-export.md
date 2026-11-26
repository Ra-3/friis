# ADR-014: The web client on Next.js, exported as static files

- Date: Nov 25, 2026
- Status: Implemented at the owner's request; checked in a browser that night (40 of 40, Nov 26); not deployed
- Related: ADR-003 (the API), ADR-009 (deployment and vendor neutrality), ADR-011 (login with Auth0), review findings F52, F53, F62 to F67

## Context

The web client was a React single-page application built with Vite. Its screens were named in the URL's hash (`#/queue`), it had four screens, and its look had been rebuilt twice on Nov 25 and still did not satisfy the owner. The owner asked for three things: move it to Next.js with Turbopack, make it as interactive and animated as it can be, and add an Admin page.

What must not change: the client is plain static files that any web server can serve (ADR-009), it learns the API's address at run time from `config.json`, the API stays FastAPI, and no vendor is named.

## Decision

1. **Next.js 16 (App Router) is the build tool and the router; Turbopack builds it.** `next dev --turbopack` in development, `next build --turbopack` for the build.
2. **The build is a static export** (`output: "export"` in `frontend/next.config.ts`): `frontend/out/`, plain files. There is no Node.js process in production. nginx or GitHub Pages serves it, as before.
3. **Every screen has a real address:** `/`, `/queue/`, `/operations/`, `/admin/`, `/status/`. Each is a folder with its own `index.html` (`trailingSlash: true`), so a link can be shared and a reload works with no rewrite rule on the host. A ticket and a request are named in the query (`/queue/?ticket=<id>`, `/operations/?request=<id>`), because a static export cannot have an address for each ticket.
4. **Nothing about a deployment is compiled in except the base path.** The API's address is still read from `config.json` at the site's root. A site served under a sub-path (GitHub Pages: `/<repository>/`) is built with `FRIIS_BASE_PATH` set; the Pages workflow takes it from GitHub's own answer.
5. **The page is drawn in the browser.** At build time there is no API and no reader, so every address's HTML is the opening screen and the rest happens after it loads. Next.js's server features (server-side data, route handlers, middleware, image optimisation) are not used.
6. **Movement is done with `motion` and CSS, and can be switched off.** A reader who asks their device for less motion gets none, and the tests run with none. Since Nov 26 an element that moves is written `m.div` (`src/ui/motion.tsx`), and what makes it move is loaded after the page is shown (`LazyMotion`, strict: the full `motion.div` is refused at run time).
7. **An Admin screen for reviewers**, read-only, over two new operations, `GET /api/v1/admin/configuration` and `/admin/data` (27 operations now). It shows what the service runs on and holds; it changes nothing, because the configuration is files changed by a commit and a restart.

## Consequences

Measured on Nov 25 on the owner's laptop.

- **A screen is a place.** `/queue/` opens the queue, reloads to the queue, and can be linked to. The address follows an open request on the dashboard, so a trace can be linked to.
- **The first load is heavier.** A current browser downloads about 212 kB of scripts (gzip) for a page, where the Vite build was one script of 90 kB. The Next.js runtime and the animation library are the difference. Since Nov 26 it is 196 kB: the animation library's features load after the page is shown (review log F76). Styles went from 7 kB to 14 kB. The Auth0 SDK (62 kB) is still downloaded only where the API asks for Auth0.
- **The build is slower:** about 8 s, where Vite took 1 s. Both are short.
- **One build no longer runs under any path.** The Vite build used relative paths. A Next.js build knows its base path, so a GitHub Pages project site is built for its own path. The API's address is unaffected.
- **Auth0 returns to one address,** the site's root, which must be listed in the Auth0 application's Allowed Callback URLs and Allowed Logout URLs (deploy/README.md). With hash routes every screen shared one path; with real addresses a fixed return address is needed.
- **The tests still run on Vitest,** with stand-ins for Next.js's router and link (`src/test/setup.ts`). They test the screens, not Next.js; `next build` and the browser check (`scripts/ui_e2e.mjs`) cover the rest.
- **Building needs Node.js 20.9 or later.** CI uses 24.
- **`next dev` would write its own `AGENTS.md` into `frontend/`.** It is switched off (`agentRules: false`): the repository's notes for coding agents are the one file at its root (F62).
- **Next.js reports usage to its maker by default.** It is switched off in `next.config.ts`; a probe measured 18 requests from a build before and none after (F67).
- **Not deployed.** The Dockerfile, the nginx template and the Pages workflow are updated for `out/`. The web image was built and run on the laptop on Nov 26 (browser check 41 of 41 against it), and so was the image that holds the web client and the API together (ADR-009, decision 6). The Pages workflow has never run.

## Alternatives

| Option | Why not |
| --- | --- |
| Stay on Vite | It worked, and it is lighter. The owner asked for Next.js |
| Next.js with its own server (server-side rendering, route handlers) | A second server to run, secure and deploy beside FastAPI. Every screen needs the API and the reader's role, so there is nothing to draw on a server; and static hosting would no longer be possible (ADR-009) |
| Next.js on its vendor's hosting | Names a vendor in the deployment, which ADR-009 rules out. The static export runs anywhere |
| Keep hash routes inside Next.js | Works against the router: no per-screen files, no titles, links that cannot be opened in a new tab as an address |
| A dynamic address for each ticket (`/queue/<id>/`) | A static export needs every address at build time, and tickets are not known then. A query parameter needs no server |
