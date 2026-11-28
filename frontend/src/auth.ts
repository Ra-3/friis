/**
 * Signing in (Task 43). The API says how (GET /api/v1/auth/config):
 *
 * - auth0: the user logs in on Auth0's own page (Authorization Code with PKCE). This
 *   page never sees a password. It gets an access token for the FRIIS API, held in
 *   memory only, and asks the API who that token is (GET /api/v1/auth/me).
 * - jwt: FRIIS's own email-and-password login (components/SignIn.tsx).
 * - header: development. No login; the role is chosen in the page.
 *
 * No secret is involved in the Auth0 login. This page is static files, where nothing
 * can be kept secret, so the Auth0 application is a Single Page Application: it proves
 * itself with a one-time PKCE code it makes for each login, never with a client
 * secret. `python -m friis.auth check-auth0` says whether the tenant is set up so.
 */
import { ApiProblem, type Api } from "./api/client";
import type { Auth0Config, Role } from "./api/types";
import { BASE_PATH } from "./config";

/** Someone signed in: what to call them, their role, and how they leave. */
export interface Session {
  name: string;
  role: Role;
  /** A visitor's login (ADR-016): it reads and asks as its role does, and changes nothing. */
  protected?: boolean;
  signOut: () => void;
}

/** What this page needs of Auth0's client; a stand-in implements it in tests. */
export interface Auth0 {
  /**
   * Finish a login that has just come back from Auth0; true when one is in place.
   * It throws, in Auth0's own words, when Auth0 sent the user back with an error.
   */
  resume(): Promise<boolean>;
  /** Leave for Auth0's login page. */
  login(): Promise<void>;
  /** Leave for Auth0's sign-up page: a new user creates their account there. */
  signup(): Promise<void>;
  /** A valid access token for the FRIIS API (Auth0 renews it when it is due). */
  token(): Promise<string>;
  /** The email or name Auth0 gives for the user. */
  name(): Promise<string>;
  logout(): void;
}

/** How long a reload waits for Auth0 to say whether the user is still logged in. */
const SILENT_CHECK_S = 10;

/**
 * Where Auth0 sends the user back to, and where they land after logging out: the
 * site's own root, one fixed address, because Auth0 returns only to addresses listed
 * for the application (Allowed Callback URLs and Allowed Logout URLs). It is read from
 * where the page is served, so nothing changes here when the site moves: the new
 * address is added to those two lists at Auth0.
 */
function siteRoot(): string {
  return `${window.location.origin}${BASE_PATH}/`;
}

export async function connectAuth0(config: Auth0Config): Promise<Auth0> {
  // The browser makes the PKCE code with its cryptography, which it offers only to a
  // page served over HTTPS or from localhost. Said here, before Auth0's library fails
  // on it with words about itself.
  if (window.isSecureContext === false) {
    throw new ApiProblem(
      "Login needs a secure address",
      null,
      `This page is open at ${window.location.origin}. Auth0 login works only over HTTPS, or on localhost.`,
    );
  }
  // Loaded only where the API asks for Auth0, so other deployments never download it.
  const { createAuth0Client } = await import("@auth0/auth0-spa-js");
  const client = await createAuth0Client({
    domain: config.domain,
    clientId: config.client_id,
    authorizationParams: { audience: config.audience, redirect_uri: siteRoot() },
    cacheLocation: "memory", // the token never touches disk
    // On a reload the library asks Auth0, unseen, whether the user is still logged in.
    // Where that question gets no answer (this address is not among the application's
    // Allowed Web Origins), the page would wait a minute: ten seconds is enough.
    authorizeTimeoutInSeconds: SILENT_CHECK_S,
  });
  return {
    async resume() {
      const query = new URLSearchParams(window.location.search);
      // Auth0 comes back with a one-time code, or with an error and its reason.
      if (query.has("state") && (query.has("code") || query.has("error"))) {
        try {
          await client.handleRedirectCallback();
        } finally {
          // Out of the address bar either way: a reload must not try the same code again.
          window.history.replaceState({}, "", siteRoot());
        }
      }
      return client.isAuthenticated();
    },
    login: () => client.loginWithRedirect(),
    // The same journey, opened on Auth0's sign-up page. A new account comes back with
    // no FRIIS role, and waits until an administrator gives it one.
    signup: () => client.loginWithRedirect({ authorizationParams: { screen_hint: "signup" } }),
    async token() {
      const token: string | undefined = await client.getTokenSilently();
      if (!token) throw new Error("Auth0 returned no access token");
      return token;
    },
    async name() {
      const user = await client.getUser();
      return user?.email ?? user?.name ?? "Signed in";
    },
    logout: () => void client.logout({ logoutParams: { returnTo: siteRoot() } }),
  };
}

/**
 * With a login in place: send its token on every request, and ask the API who it is.
 * A token lasts a couple of hours; when Auth0 will not renew it unseen (the user
 * logged out elsewhere, or the browser keeps Auth0's cookie from it), the request
 * fails with a reason a person can act on, and `onEnded` takes the page back to the
 * login screen.
 */
export async function auth0Session(api: Api, auth0: Auth0, onEnded?: () => void): Promise<Session> {
  api.useToken(async () => {
    try {
      return await auth0.token();
    } catch {
      onEnded?.();
      throw new ApiProblem("Your login has ended", 401, "Log in again to continue.");
    }
  });
  const [caller, name] = await Promise.all([api.me(), auth0.name()]);
  return {
    name,
    role: caller.role,
    protected: caller.protected === true,
    signOut: () => {
      api.useToken(null);
      auth0.logout();
    },
  };
}
