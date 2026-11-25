import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ApiProblem, LIST_LIMIT, type Api } from "./api/client";
import type { LoginConfig } from "./api/types";
import { opsLogs, opsRequests, opsSummary, opsTrace, pendingTicket } from "./test/contract";
import { App } from "./App";
import type { Auth0 } from "./auth";
import { loadConfig } from "./config";

const AUTH0 = { domain: "friis.eu.auth0.com", client_id: "spa-1", audience: "https://friis-api" };

function fakeApi(mode: LoginConfig["mode"] = "header"): Api {
  return {
    loginConfig: vi.fn(async () => ({ mode, auth0: mode === "auth0" ? AUTH0 : null })),
    me: vi.fn(async () => ({ role: "risk_manager" as const, user_id: "auth0|7", email: null })),
    ask: vi.fn(),
    listTickets: vi.fn(async () => []),
    decide: vi.fn(),
    triggers: vi.fn(async () => []),
    readiness: vi.fn(async () => ({
      status: "ready" as const,
      checks: { policy: "ok" },
    })),
    version: vi.fn(async () => ({
      name: "friis",
      version: "0.1.0",
      environment: "test",
      api_prefix: "/api/v1",
    })),
    login: vi.fn(async () => ({
      access_token: "token-1",
      token_type: "bearer" as const,
      expires_in: 1800,
      role: "risk_manager" as const,
    })),
    useToken: vi.fn(),
    opsSummary: vi.fn(async () => opsSummary()),
    opsRequests: vi.fn(async () => opsRequests()),
    opsTrace: vi.fn(async () => opsTrace()),
    opsLogs: vi.fn(async () => opsLogs()),
    opsStream: vi.fn(async () => undefined),
  } as Api;
}

/** Render the app and let what it loads on opening (the trigger meanings) settle. */
async function open() {
  const view = render(<App api={fakeApi()} apiUrl="http://friis.test" />);
  await act(async () => {});
  return view;
}

describe("App", () => {
  it("opens on the ask screen and remembers the chosen role", async () => {
    const user = userEvent.setup();
    const { unmount } = await open();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "Ask about portfolio risk",
    );
    await user.selectOptions(
      screen.getByLabelText("Your role"),
      "compliance_officer",
    );
    unmount();
    await open();
    expect(screen.getByLabelText("Your role")).toHaveValue(
      "compliance_officer",
    );
  });

  it("follows the address bar to the queue and the status page", async () => {
    window.location.hash = "#/status";
    render(<App api={fakeApi()} apiUrl="http://friis.test" />);
    expect(
      await screen.findByText("Ready to answer questions."),
    ).toBeInTheDocument();
    expect(screen.getByText("http://friis.test")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Service status" }),
    ).toHaveAttribute("aria-current", "page");
  });
});

describe("App, for a reviewer", () => {
  function asReviewer() {
    window.localStorage.setItem("friis.role", "risk_manager");
  }

  it("shows how many tickets wait, and says so when the list is capped", async () => {
    asReviewer();
    const api = fakeApi();
    vi.mocked(api.listTickets).mockResolvedValue([pendingTicket(), pendingTicket()]);
    const { unmount } = render(<App api={api} apiUrl="http://friis.test" />);
    expect(await screen.findByLabelText("2 waiting")).toHaveTextContent("2");
    expect(api.listTickets).toHaveBeenCalledWith("risk_manager", "pending");
    unmount();

    // A full page of tickets may not be all of them: "50+", never a wrong "50".
    vi.mocked(api.listTickets).mockResolvedValue(Array.from({ length: LIST_LIMIT }, pendingTicket));
    render(<App api={api} apiUrl="http://friis.test" />);
    expect(await screen.findByLabelText("50 or more waiting")).toHaveTextContent("50+");
  });

  it("opens the request named in the address on the operations dashboard", async () => {
    asReviewer();
    const api = fakeApi();
    window.location.hash = "#/operations?request=req-7";
    render(<App api={api} apiUrl="http://friis.test" />);
    expect(await screen.findByRole("dialog", { name: "Request trace" })).toBeInTheDocument();
    expect(api.opsTrace).toHaveBeenCalledWith("risk_manager", "req-7");
    expect(screen.getByRole("link", { name: "Operations" })).toHaveAttribute("aria-current", "page");
  });

  it("follows the device until the reader picks a theme, shows the one in force, and remembers it", async () => {
    const user = userEvent.setup();
    const { unmount } = await open();
    const theme = () => within(screen.getByRole("radiogroup", { name: "Theme" }));
    // Nothing chosen: no data-theme, so the stylesheet follows the device.
    expect(theme().getByRole("radio", { name: "System" })).toBeChecked();
    expect(document.documentElement.dataset.theme).toBeUndefined();

    await user.click(theme().getByRole("radio", { name: "Dark" }));
    expect(document.documentElement.dataset.theme).toBe("dark");
    unmount();
    await open(); // a later visit
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(theme().getByRole("radio", { name: "Dark" })).toBeChecked();

    // Light is a choice of its own, whatever the device prefers (the fault of Nov 25).
    await user.click(theme().getByRole("radio", { name: "Light" }));
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(theme().getByRole("radio", { name: "Light" })).toBeChecked();
    await user.click(theme().getByRole("radio", { name: "System" }));
    expect(document.documentElement.dataset.theme).toBeUndefined();
  });
});

describe("loadConfig", () => {
  it("reads the API address from config.json beside the page", async () => {
    const fetcher = vi.fn(
      async () =>
        new Response(JSON.stringify({ apiUrl: "https://api.example.test" })),
    );
    expect(await loadConfig(fetcher)).toEqual({ apiUrl: "https://api.example.test" });
    expect(fetcher).toHaveBeenCalledWith("config.json", { cache: "no-store" }); // a relative path
  });

  it("falls back to a local API when the file is missing or broken", async () => {
    const missing = vi.fn(
      async () => new Response("not found", { status: 404 }),
    );
    const broken = vi.fn(async () => new Response("{"));
    expect(await loadConfig(missing)).toEqual({ apiUrl: "http://localhost:8000" });
    expect(await loadConfig(broken)).toEqual({ apiUrl: "http://localhost:8000" });
  });
});

describe("Sign-in (FRIIS_AUTH_MODE=jwt)", () => {
  it("with login on, signs in, asks as the token's role and signs out", async () => {
    window.location.hash = "#/ask";
    window.sessionStorage.clear();
    const user = userEvent.setup();
    const api = fakeApi("jwt"); // the API says how to log in; the page does not decide
    render(<App api={api} apiUrl="http://friis.test" />);
    await user.type(await screen.findByLabelText("Email"), "Risk@Example.com");
    expect(screen.queryByLabelText("Your role")).not.toBeInTheDocument(); // no role picker
    await user.type(
      screen.getByLabelText("Password"),
      "a long enough password",
    );
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(api.login).toHaveBeenCalledWith(
      "Risk@Example.com",
      "a long enough password",
    );
    expect(await screen.findByText("risk@example.com")).toBeInTheDocument();
    expect(window.sessionStorage.getItem("friis.session")).toContain("token-1"); // this tab only
    await user.click(screen.getByRole("button", { name: "Sign out" }));
    expect(api.useToken).toHaveBeenLastCalledWith(null);
    expect(screen.getByRole("form", { name: "Sign in" })).toBeInTheDocument();
    expect(window.sessionStorage.getItem("friis.session")).toBeNull();
  });
});

describe("Sign-in with Auth0 (FRIIS_AUTH_MODE=auth0)", () => {
  function fakeAuth0(loggedIn: boolean): Auth0 {
    return {
      resume: vi.fn(async () => loggedIn),
      login: vi.fn(async () => undefined),
      token: vi.fn(async () => "auth0-access-token"),
      name: vi.fn(async () => "risk@example.com"),
      logout: vi.fn(),
    };
  }

  it("sends a visitor to Auth0, and never shows a password field", async () => {
    window.location.hash = "#/ask";
    const user = userEvent.setup();
    const auth0 = fakeAuth0(false);
    const connect = vi.fn(async () => auth0);
    render(<App api={fakeApi("auth0")} apiUrl="http://friis.test" connect={connect} />);
    await user.click(await screen.findByRole("button", { name: "Log in with Auth0" }));
    expect(connect).toHaveBeenCalledWith(AUTH0); // the tenant the API named
    expect(auth0.login).toHaveBeenCalled();
    expect(screen.queryByLabelText("Password")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Your role")).not.toBeInTheDocument();
  });

  it("back from Auth0, takes the role from the API and sends the token with each request", async () => {
    const user = userEvent.setup();
    const api = fakeApi("auth0");
    const auth0 = fakeAuth0(true);
    render(<App api={api} apiUrl="http://friis.test" connect={async () => auth0} />);
    expect(await screen.findByText("risk@example.com")).toBeInTheDocument();
    expect(screen.getByText("Risk manager")).toBeInTheDocument(); // from GET /auth/me
    const source = vi.mocked(api.useToken).mock.calls[0]![0];
    expect(typeof source).toBe("function"); // a fresh token each time, never a stored one
    expect(await (source as () => Promise<string>)()).toBe("auth0-access-token");
    await user.click(screen.getByRole("button", { name: "Sign out" }));
    expect(api.useToken).toHaveBeenLastCalledWith(null);
    expect(auth0.logout).toHaveBeenCalled();
  });

  it("says so when Auth0 let the user in and FRIIS gave them no role", async () => {
    const api = fakeApi("auth0");
    vi.mocked(api.me).mockRejectedValue(
      new ApiProblem("Forbidden", 403, "This login has no FRIIS role."),
    );
    const auth0 = fakeAuth0(true);
    const user = userEvent.setup();
    render(<App api={api} apiUrl="http://friis.test" connect={async () => auth0} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("This login has no FRIIS role.");
    await user.click(screen.getByRole("button", { name: "Log out of Auth0" }));
    expect(auth0.logout).toHaveBeenCalled();
  });

  it("offers to try again when the API cannot say how to log in", async () => {
    const api = fakeApi();
    vi.mocked(api.loginConfig)
      .mockRejectedValueOnce(new ApiProblem("FRIIS is not reachable", null, "No answer."))
      .mockResolvedValue({ mode: "header", auth0: null });
    const user = userEvent.setup();
    render(<App api={api} apiUrl="http://friis.test" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("No answer.");
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByLabelText("Your role")).toBeInTheDocument();
  });
});
