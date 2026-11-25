/**
 * Signing in (Task 43). The API says how (GET /api/v1/auth/config):
 *
 * - auth0: the user logs in on Auth0's own page (Authorization Code with PKCE). This
 *   page never sees a password. It gets an access token for the FRIIS API, held in
 *   memory only, and asks the API who that token is (GET /api/v1/auth/me).
 * - jwt: FRIIS's own email-and-password login (components/SignIn.tsx).
 * - header: development. No login; the role is chosen in the page.
 */
import type { Api } from "./api/client";
import type { Auth0Config, Role } from "./api/types";

/** Someone signed in: what to call them, their role, and how they leave. */
export interface Session {
  name: string;
  role: Role;
  signOut: () => void;
}

/** What this page needs of Auth0's client; a stand-in implements it in tests. */
export interface Auth0 {
  /** Finish a login that has just come back from Auth0; true when one is in place. */
  resume(): Promise<boolean>;
  /** Leave for Auth0's login page. */
  login(): Promise<void>;
  /** A valid access token for the FRIIS API (Auth0 renews it when it is due). */
  token(): Promise<string>;
  /** The email or name Auth0 gives for the user. */
  name(): Promise<string>;
  logout(): void;
}

/** This page's own address, without the login's return parameters. */
function here(): string {
  return window.location.origin + window.location.pathname;
}

export async function connectAuth0(config: Auth0Config): Promise<Auth0> {
  // Loaded only where the API asks for Auth0, so other deployments never download it.
  const { createAuth0Client } = await import("@auth0/auth0-spa-js");
  const client = await createAuth0Client({
    domain: config.domain,
    clientId: config.client_id,
    authorizationParams: { audience: config.audience, redirect_uri: here() },
    cacheLocation: "memory", // the token never touches disk
  });
  return {
    async resume() {
      const query = new URLSearchParams(window.location.search);
      if (query.has("code") && query.has("state")) {
        await client.handleRedirectCallback();
        // Drop the one-time code from the address bar; keep the view (#/queue).
        window.history.replaceState({}, "", here() + window.location.hash);
      }
      return client.isAuthenticated();
    },
    login: () => client.loginWithRedirect(),
    async token() {
      const token: string | undefined = await client.getTokenSilently();
      if (!token) throw new Error("Auth0 returned no access token");
      return token;
    },
    async name() {
      const user = await client.getUser();
      return user?.email ?? user?.name ?? "Signed in";
    },
    logout: () => void client.logout({ logoutParams: { returnTo: here() } }),
  };
}

/** With a login in place: send its token on every request, and ask the API who it is. */
export async function auth0Session(api: Api, auth0: Auth0): Promise<Session> {
  api.useToken(() => auth0.token());
  const [caller, name] = await Promise.all([api.me(), auth0.name()]);
  return {
    name,
    role: caller.role,
    signOut: () => {
      api.useToken(null);
      auth0.logout();
    },
  };
}
