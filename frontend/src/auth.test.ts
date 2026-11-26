import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiProblem } from "./api/client";
import { connectAuth0 } from "./auth";

/**
 * Auth0's own library is stood in for: these tests are about what FRIIS asks of it and
 * what FRIIS does with its answers. No test reaches Auth0.
 */
const client = {
  handleRedirectCallback: vi.fn(async () => undefined),
  isAuthenticated: vi.fn(async () => true),
  loginWithRedirect: vi.fn(async () => undefined),
  getTokenSilently: vi.fn(async (): Promise<string | undefined> => "access-token"),
  getUser: vi.fn(async (): Promise<{ email?: string; name?: string } | undefined> => ({ email: "risk@example.com" })),
  logout: vi.fn(async () => undefined),
};
const createAuth0Client = vi.fn<(options: unknown) => Promise<typeof client>>(async () => client);
vi.mock("@auth0/auth0-spa-js", () => ({ createAuth0Client: (options: unknown) => createAuth0Client(options) }));

const TENANT = { domain: "dev-friis-test.us.auth0.com", client_id: "spa-1", audience: "https://friis-api" };
const ROOT = `${window.location.origin}/`;

beforeEach(() => {
  vi.clearAllMocks();
  window.history.replaceState({}, "", "/");
});
afterEach(() => {
  Object.defineProperty(window, "isSecureContext", { value: true, configurable: true });
});

describe("connectAuth0", () => {
  it("asks for a login that returns to the site's root, with the token kept in memory only", async () => {
    window.history.replaceState({}, "", "/queue/?ticket=t-1"); // wherever the reader was
    await connectAuth0(TENANT);
    expect(createAuth0Client).toHaveBeenCalledWith({
      domain: TENANT.domain,
      clientId: TENANT.client_id,
      // One fixed address: Auth0 returns only to addresses listed for the application.
      authorizationParams: { audience: TENANT.audience, redirect_uri: ROOT },
      cacheLocation: "memory",
      authorizeTimeoutInSeconds: 10,
    });
    // No client secret is among what the browser sends: it has none.
    expect(JSON.stringify(createAuth0Client.mock.calls[0])).not.toMatch(/secret/i);
  });

  it("exchanges the one-time code when the user comes back, and takes it out of the address", async () => {
    window.history.replaceState({}, "", "/?code=one-time-code&state=xyz");
    const auth0 = await connectAuth0(TENANT);
    expect(await auth0.resume()).toBe(true);
    expect(client.handleRedirectCallback).toHaveBeenCalledTimes(1);
    expect(window.location.href).toBe(ROOT); // a reload cannot try the same code again
  });

  it("passes on Auth0's reason when it sends the user back with an error, and still cleans the address", async () => {
    window.history.replaceState({}, "", "/?error=access_denied&error_description=Service+not+found&state=xyz");
    client.handleRedirectCallback.mockRejectedValueOnce(new Error("Service not found: https://friis-api"));
    const auth0 = await connectAuth0(TENANT);
    await expect(auth0.resume()).rejects.toThrow("Service not found: https://friis-api");
    expect(window.location.href).toBe(ROOT);
  });

  it("leaves an address alone that is not a return from Auth0", async () => {
    client.isAuthenticated.mockResolvedValue(false);
    const auth0 = await connectAuth0(TENANT);
    for (const address of ["/", "/?ask=What+is+the+limit%3F", "/operations/?request=req-7", "/?state=only"]) {
      window.history.replaceState({}, "", address);
      expect(await auth0.resume()).toBe(false);
      expect(window.location.pathname + window.location.search).toBe(address);
    }
    expect(client.handleRedirectCallback).not.toHaveBeenCalled();
  });

  it("says in plain words that login needs HTTPS or localhost, before Auth0's library is loaded", async () => {
    Object.defineProperty(window, "isSecureContext", { value: false, configurable: true });
    const refused = await connectAuth0(TENANT).catch((problem: unknown) => problem);
    expect(refused).toBeInstanceOf(ApiProblem);
    expect((refused as ApiProblem).title).toBe("Login needs a secure address");
    expect((refused as ApiProblem).detail).toContain("only over HTTPS, or on localhost");
    expect(createAuth0Client).not.toHaveBeenCalled();
  });

  it("hands over the token, the user's name and the way out", async () => {
    const auth0 = await connectAuth0(TENANT);
    expect(await auth0.token()).toBe("access-token");
    client.getTokenSilently.mockResolvedValueOnce(undefined);
    await expect(auth0.token()).rejects.toThrow("no access token");

    expect(await auth0.name()).toBe("risk@example.com");
    client.getUser.mockResolvedValueOnce({ name: "Risk Manager" });
    expect(await auth0.name()).toBe("Risk Manager");
    client.getUser.mockResolvedValueOnce(undefined);
    expect(await auth0.name()).toBe("Signed in");

    await auth0.login();
    expect(client.loginWithRedirect).toHaveBeenLastCalledWith();
    // A new user leaves for Auth0's sign-up page, and comes back the same way.
    await auth0.signup();
    expect(client.loginWithRedirect).toHaveBeenLastCalledWith({
      authorizationParams: { screen_hint: "signup" },
    });
    auth0.logout();
    expect(client.logout).toHaveBeenCalledWith({ logoutParams: { returnTo: ROOT } });
  });
});
