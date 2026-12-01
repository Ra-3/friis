import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { type ReactNode, StrictMode } from "react";
import { describe, expect, it, vi } from "vitest";

import { ApiProblem, LIST_LIMIT, type Api } from "../api/client";
import type { LoginConfig, Role } from "../api/types";
import type { Auth0 } from "../auth";
import { loadConfig } from "../config";
import { screenOf, SCREENS } from "../screens";
import {
  adminConfiguration,
  adminData,
  failClosed,
  opsLogs,
  opsRequests,
  opsSummary,
  opsTrace,
  pendingTicket,
  waitingAccess,
} from "../test/contract";
import { goTo, router } from "../test/navigation";
import { Desk } from "./Desk";
import { AccessScreen } from "./screens/AccessScreen";
import { AdminScreen } from "./screens/AdminScreen";
import { AskScreen } from "./screens/AskScreen";
import { OperationsScreen } from "./screens/OperationsScreen";
import { QueueScreen } from "./screens/QueueScreen";
import { StatusScreen } from "./screens/StatusScreen";

const AUTH0 = { domain: "friis.eu.auth0.com", client_id: "spa-1", audience: "https://friis-api" };

function fakeApi(mode: LoginConfig["mode"] = "header"): Api {
  return {
    loginConfig: vi.fn(async () => ({
      mode,
      auth0: mode === "auth0" ? AUTH0 : null,
      approval: "dashboard" as "dashboard" | "email",
    })),
    me: vi.fn(async () => ({
      role: "risk_manager" as Role,
      user_id: "auth0|7",
      email: null,
      protected: false,
    })),
    ask: vi.fn(async () => ({ response: failClosed(), requestId: "req-9" })),
    plan: vi.fn(),
    ingest: vi.fn(),
    // Uploads are off here, as they are unless FRIIS_UPLOADS=on (ADR-018).
    documents: vi.fn(async () => ({
      uploads: "off" as const,
      may_share: false,
      limits: { megabytes: 5, pages: 40, passages: 400, each: 5, keep_hours: 24 },
      documents: [],
    })),
    uploadDocument: vi.fn(),
    checkDocument: vi.fn(),
    readDocument: vi.fn(),
    documentFile: vi.fn(),
    documentChanges: vi.fn(async () => ({ changes: [], total: 0 })),
    shareDocument: vi.fn(),
    removeDocument: vi.fn(),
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
    adminConfiguration: vi.fn(async () => adminConfiguration()),
    adminData: vi.fn(async () => adminData()),
    policyLimits: vi.fn(async () => ({})),
    readAccess: vi.fn(),
    decideAccess: vi.fn(),
  } as Api;
}

/** Draw a screen inside the desk, as the address's page does. */
function show(page: ReactNode, api: Api = fakeApi(), connect?: () => Promise<Auth0>) {
  return render(
    <Desk api={api} apiUrl="http://friis.test" connect={connect}>
      {page}
    </Desk>,
  );
}

/** Draw the Ask screen and let what it loads on opening (the trigger meanings) settle. */
async function open(api: Api = fakeApi()) {
  const view = show(<AskScreen />, api);
  await act(async () => {});
  return view;
}

function asReviewer() {
  window.localStorage.setItem("friis.role", "risk_manager");
}

describe("Desk", () => {
  it("opens on the ask screen and remembers the chosen role", async () => {
    const user = userEvent.setup();
    const { unmount } = await open();
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Ask about portfolio risk");
    await user.selectOptions(screen.getByLabelText("Your role"), "compliance_officer");
    unmount();
    await open();
    expect(screen.getByLabelText("Your role")).toHaveValue("compliance_officer");
  });

  it("marks the screen the address names, and draws it", async () => {
    goTo("/status/");
    show(<StatusScreen />);
    expect(await screen.findByText("Ready to answer questions.")).toBeInTheDocument();
    expect(screen.getByText("http://friis.test")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Service status" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Ask" })).not.toHaveAttribute("aria-current");
  });

  it("gives every screen a real address, and reads the screen from it", () => {
    expect(SCREENS.map((screen) => screen.href)).toEqual([
      "/",
      "/documents/",
      "/queue/",
      "/operations/",
      "/admin/",
      "/status/",
    ]);
    // Every role opens the documents: whoever may ask may see what is searched, and upload.
    expect(SCREENS.find((screen) => screen.view === "documents")!.reviewers).toBeUndefined();
    expect(new Set(SCREENS.map((screen) => screen.key)).size).toBe(SCREENS.length); // one key each
    expect(screenOf("/documents/")).toBe("documents");
    expect(screenOf("/queue/")).toBe("queue");
    expect(screenOf("/admin")).toBe("admin");
    expect(screenOf("/")).toBe("ask");
    expect(screenOf(null)).toBe("ask");
  });

  it("puts a question from the address in the box, without sending it", async () => {
    goTo("/?ask=Show%20assets%20with%20risk_score%20above%2070.");
    const api = fakeApi();
    await open(api);
    expect(screen.getByLabelText("Your question")).toHaveValue("Show assets with risk_score above 70.");
    expect(api.ask).not.toHaveBeenCalled(); // a question costs a model call: the reader sends it
    expect(router.replace).toHaveBeenCalledWith("/"); // so the same example can be chosen again
  });
});

describe("Desk, for a reviewer", () => {
  it("shows how many tickets wait, and says so when the list is capped", async () => {
    asReviewer();
    const api = fakeApi();
    vi.mocked(api.listTickets).mockResolvedValue([pendingTicket(), pendingTicket()]);
    const { unmount } = show(<AskScreen />, api);
    expect(await screen.findByLabelText("2 waiting")).toHaveTextContent("2");
    expect(api.listTickets).toHaveBeenCalledWith("risk_manager", "pending");
    unmount();

    // A full page of tickets may not be all of them: "50+", never a wrong "50".
    vi.mocked(api.listTickets).mockResolvedValue(Array.from({ length: LIST_LIMIT }, pendingTicket));
    show(<AskScreen />, api);
    expect(await screen.findByLabelText("50 or more waiting")).toHaveTextContent("50+");
  });

  it("counts the waiting tickets again when an answer goes to a person", async () => {
    asReviewer();
    const api = fakeApi();
    const user = userEvent.setup();
    await open(api);
    expect(api.listTickets).toHaveBeenCalledTimes(1);
    vi.mocked(api.listTickets).mockResolvedValue([pendingTicket()]);
    await user.type(screen.getByLabelText("Your question"), "Is the fund within its limits?");
    await user.click(screen.getByRole("button", { name: "Ask FRIIS" }));
    expect(await screen.findByLabelText("1 waiting")).toBeInTheDocument();
    // The answer names its ticket, and a reviewer can open it in the queue.
    const ticket = failClosed().escalation.ticket_id!;
    expect(screen.getByRole("link", { name: "Open it in the queue" })).toHaveAttribute(
      "href",
      `/queue/?ticket=${ticket}`,
    );
  });

  it("opens the request named in the address on the operations dashboard", async () => {
    asReviewer();
    const api = fakeApi();
    goTo("/operations/?request=req-7");
    show(<OperationsScreen />, api);
    expect(await screen.findByRole("dialog", { name: "Request trace" })).toBeInTheDocument();
    expect(api.opsTrace).toHaveBeenCalledWith("risk_manager", "req-7");
    expect(screen.getByRole("link", { name: "Operations" })).toHaveAttribute("aria-current", "page");
    // Closing it takes the request out of the address too.
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Close the trace" }));
    expect(router.replace).toHaveBeenLastCalledWith("/operations/");
  });

  it("opens the ticket named in the address in the queue", async () => {
    asReviewer();
    const api = fakeApi();
    const ticket = pendingTicket();
    vi.mocked(api.listTickets).mockResolvedValue([ticket]);
    goTo(`/queue/?ticket=${ticket.ticket_id}`);
    show(<QueueScreen />, api);
    expect(await screen.findByRole("article", { name: `Ticket ${ticket.ticket_id}` })).toBeInTheDocument();
  });

  it("draws the Admin screen from what the API says it runs on", async () => {
    asReviewer();
    const api = fakeApi();
    goTo("/admin/");
    show(<AdminScreen />, api);
    expect(await screen.findByRole("region", { name: "Service" })).toHaveTextContent("friis 0.1.0");
    expect(api.adminConfiguration).toHaveBeenCalledWith("risk_manager");
    expect(screen.getByRole("link", { name: "Admin" })).toHaveAttribute("aria-current", "page");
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
    delete document.documentElement.dataset.theme; // a later visit starts from a new page
    await open();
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

describe("The command palette and the keys", () => {
  /** The open palette. Its search box and options are asked for inside it: the rail's
      role picker is a combobox with options too. */
  const palette = () => within(screen.getByRole("dialog", { name: "Command palette" }));
  const box = () => palette().getByRole("combobox");

  it("opens on Ctrl+K, finds a screen by its name and goes there", async () => {
    const user = userEvent.setup();
    await open();
    expect(screen.queryByRole("dialog", { name: "Command palette" })).not.toBeInTheDocument();
    await user.keyboard("{Control>}k{/Control}");
    expect(box()).toHaveFocus();
    // Everything is listed until something is typed: screens, examples, themes, roles.
    expect(palette().getAllByRole("option").length).toBeGreaterThan(12);

    await user.type(box(), "stat");
    expect(palette().getAllByRole("option")).toHaveLength(1);
    expect(palette().getByRole("option", { name: /Service status/ })).toHaveAttribute("aria-selected", "true");
    await user.keyboard("{Enter}");
    expect(router.push).toHaveBeenCalledWith("/status/");
    expect(screen.queryByRole("dialog", { name: "Command palette" })).not.toBeInTheDocument();
  });

  it("starts from an example question, changes the theme and the role, and closes on Escape", async () => {
    const user = userEvent.setup();
    await open();
    const find = () => screen.getByRole("button", { name: /Find or jump to/ });

    await user.click(find());
    await user.type(box(), "override");
    await user.keyboard("{Enter}");
    expect(router.push).toHaveBeenCalledWith(
      `/?ask=${encodeURIComponent("Proceed with investment despite escalation_flag = TRUE.")}`,
    );

    await user.click(find());
    await user.type(box(), "dark");
    await user.keyboard("{Enter}");
    expect(document.documentElement.dataset.theme).toBe("dark");

    await user.click(find());
    await user.type(box(), "compliance");
    await user.keyboard("{Enter}");
    expect(screen.getByLabelText("Your role")).toHaveValue("compliance_officer");

    await user.click(find());
    await user.type(box(), "no such thing");
    expect(screen.getByText(/Nothing matches/)).toBeInTheDocument();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: "Command palette" })).not.toBeInTheDocument();
    expect(find()).toHaveFocus(); // the focus goes back to where it was
  });

  it("moves through the list with the arrow keys, and offers a request by its ID to reviewers", async () => {
    asReviewer();
    const user = userEvent.setup();
    await open();
    await user.keyboard("{Control>}k{/Control}");
    const options = () => palette().getAllByRole("option");
    expect(options()[0]).toHaveAttribute("aria-selected", "true");
    await user.keyboard("{ArrowDown}");
    expect(options()[1]).toHaveAttribute("aria-selected", "true");
    await user.keyboard("{ArrowUp}{ArrowUp}"); // round to the last
    expect(options().at(-1)).toHaveAttribute("aria-selected", "true");

    await user.type(box(), "8f1c2d3e-req-0042");
    await user.keyboard("{Enter}");
    expect(router.push).toHaveBeenCalledWith("/operations/?request=8f1c2d3e-req-0042");
  });

  it("goes to a screen on g and its key, and to the question box on /, never while typing", async () => {
    const user = userEvent.setup();
    await open();
    await user.keyboard("go");
    expect(router.push).toHaveBeenLastCalledWith("/operations/");
    await user.keyboard("gs");
    expect(router.push).toHaveBeenLastCalledWith("/status/");

    await user.keyboard("/");
    const box = screen.getByLabelText("Your question");
    expect(box).toHaveFocus();
    router.push.mockClear();
    await user.keyboard("go"); // typed into the question, not a shortcut
    expect(box).toHaveValue("go");
    expect(router.push).not.toHaveBeenCalled();
  });

  it("opens the question box on / once a conversation has closed it", async () => {
    const user = userEvent.setup();
    await open();
    await user.type(screen.getByLabelText("Your question"), "Is the fund within its limits?");
    await user.click(screen.getByRole("button", { name: "Ask FRIIS" }));
    await screen.findByText("With a person");
    expect(screen.queryByLabelText("Your question")).not.toBeInTheDocument();
    await user.click(screen.getByRole("heading", { level: 1 })); // the reader is somewhere on the page

    await user.keyboard("/");

    expect(screen.getByLabelText("Your question")).toHaveFocus();
    expect(screen.getByLabelText("Your question")).toHaveValue(""); // the key itself is not typed
  });
});

describe("Desk, a conversation while another screen is open", () => {
  async function askOne(user: ReturnType<typeof userEvent.setup>) {
    await user.type(await screen.findByLabelText("Your question"), "What is the drawdown limit?");
    await user.click(screen.getByRole("button", { name: "Ask FRIIS" }));
    await screen.findByText("With a person");
  }

  it("is there again when the reader comes back", async () => {
    const user = userEvent.setup();
    const api = fakeApi();
    const at = (page: ReactNode) => (
      <Desk api={api} apiUrl="http://friis.test">
        {page}
      </Desk>
    );
    const { rerender } = render(at(<AskScreen />));
    await askOne(user);
    rerender(at(<StatusScreen />)); // as the rail's link does: the desk stays, the screen changes
    expect(await screen.findByText("Ready to answer questions.")).toBeInTheDocument();
    expect(screen.queryByText("With a person")).not.toBeInTheDocument();
    rerender(at(<AskScreen />));
    expect(await screen.findByText("With a person")).toBeInTheDocument();
    expect(api.ask).toHaveBeenCalledOnce(); // shown again, never asked again
  });

  it("is one reader's: another role in development starts a conversation of its own", async () => {
    const user = userEvent.setup();
    const api = fakeApi();
    const at = (page: ReactNode) => (
      <Desk api={api} apiUrl="http://friis.test">
        {page}
      </Desk>
    );
    const { rerender } = render(at(<AskScreen />));
    await askOne(user);
    rerender(at(<StatusScreen />));
    await user.selectOptions(await screen.findByLabelText("Your role"), "cio");
    rerender(at(<AskScreen />));
    expect(await screen.findByRole("region", { name: "Example questions" })).toBeInTheDocument();
    expect(screen.queryByText("With a person")).not.toBeInTheDocument();
  });

  it("is never shown to the next person who logs in on the same page", async () => {
    const user = userEvent.setup();
    const api = fakeApi("jwt");
    show(<AskScreen />, api);
    const signIn = async () => {
      await user.type(await screen.findByLabelText("Email"), "risk@example.com");
      await user.type(screen.getByLabelText("Password"), "a long enough password");
      await user.click(screen.getByRole("button", { name: "Sign in" }));
    };
    await signIn();
    await askOne(user);
    await user.click(screen.getByRole("button", { name: "Sign out" }));
    await signIn(); // the same address or another: another login is another reader
    expect(await screen.findByRole("region", { name: "Example questions" })).toBeInTheDocument();
    expect(screen.queryByText("With a person")).not.toBeInTheDocument();
  });
});

describe("loadConfig", () => {
  it("reads the API address from config.json at the site's root", async () => {
    const fetcher = vi.fn(async () => new Response(JSON.stringify({ apiUrl: "https://api.example.test" })));
    expect(await loadConfig(fetcher)).toEqual({ apiUrl: "https://api.example.test" });
    // From the root, so it is found from /queue/ as from /: one file for every screen.
    expect(fetcher).toHaveBeenCalledWith("/config.json", { cache: "no-store" });
  });

  it("falls back to a local API when the file is missing or broken", async () => {
    const missing = vi.fn(async () => new Response("not found", { status: 404 }));
    const broken = vi.fn(async () => new Response("{"));
    expect(await loadConfig(missing)).toEqual({ apiUrl: "http://localhost:8000" });
    expect(await loadConfig(broken)).toEqual({ apiUrl: "http://localhost:8000" });
  });

  it("reads an address without a host as this site's own, for one container that serves both", async () => {
    // deploy/single: nginx serves the page and passes /api on, so the API is at the
    // page's own address, whatever that address turns out to be on the host.
    const same = vi.fn(async () => new Response(JSON.stringify({ apiUrl: "/" })));
    expect(await loadConfig(same)).toEqual({ apiUrl: window.location.origin });
    const under = vi.fn(async () => new Response(JSON.stringify({ apiUrl: "/friis/" })));
    expect(await loadConfig(under)).toEqual({ apiUrl: `${window.location.origin}/friis` });
    // A full address is used as it is, less a final slash.
    const full = vi.fn(async () => new Response(JSON.stringify({ apiUrl: "https://api.example.test/" })));
    expect(await loadConfig(full)).toEqual({ apiUrl: "https://api.example.test" });
  });
});

describe("Sign-in (FRIIS_AUTH_MODE=jwt)", () => {
  it("with login on, signs in, asks as the token's role and signs out", async () => {
    const user = userEvent.setup();
    const api = fakeApi("jwt"); // the API says how to log in; the page does not decide
    show(<AskScreen />, api);
    await user.type(await screen.findByLabelText("Email"), "Risk@Example.com");
    expect(screen.queryByLabelText("Your role")).not.toBeInTheDocument(); // no role picker
    await user.type(screen.getByLabelText("Password"), "a long enough password");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(api.login).toHaveBeenCalledWith("Risk@Example.com", "a long enough password");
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
      signup: vi.fn(async () => undefined),
      token: vi.fn(async () => "auth0-access-token"),
      name: vi.fn(async () => "risk@example.com"),
      logout: vi.fn(),
    };
  }

  it("sends a visitor to Auth0, and never shows a password field", async () => {
    const user = userEvent.setup();
    const auth0 = fakeAuth0(false);
    const connect = vi.fn(async () => auth0);
    show(<AskScreen />, fakeApi("auth0"), connect);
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
    show(<AskScreen />, api, async () => auth0);
    expect(await screen.findByText("risk@example.com")).toBeInTheDocument();
    expect(screen.getByText("Risk manager")).toBeInTheDocument(); // from GET /auth/me
    const source = vi.mocked(api.useToken).mock.calls[0]![0];
    expect(typeof source).toBe("function"); // a fresh token each time, never a stored one
    expect(await (source as () => Promise<string>)()).toBe("auth0-access-token");
    await waitFor(() => expect(api.listTickets).toHaveBeenCalledWith("risk_manager", "pending"));
    await user.click(screen.getByRole("button", { name: "Sign out" }));
    expect(api.useToken).toHaveBeenLastCalledWith(null);
    expect(auth0.logout).toHaveBeenCalled();
  });

  it("says so when Auth0 let the user in and FRIIS gave them no role", async () => {
    const api = fakeApi("auth0");
    vi.mocked(api.me).mockRejectedValue(new ApiProblem("Forbidden", 403, "This login has no FRIIS role."));
    const auth0 = fakeAuth0(true);
    const user = userEvent.setup();
    show(<AskScreen />, api, async () => auth0);
    expect(await screen.findByRole("alert")).toHaveTextContent("This login has no FRIIS role.");
    await user.click(screen.getByRole("button", { name: "Log out of Auth0" }));
    expect(auth0.logout).toHaveBeenCalled();
  });

  it("offers a new user Auth0's sign-up page", async () => {
    const user = userEvent.setup();
    const auth0 = fakeAuth0(false);
    show(<AskScreen />, fakeApi("auth0"), async () => auth0);
    await user.click(await screen.findByRole("button", { name: "Create an account" }));
    expect(auth0.signup).toHaveBeenCalled();
    expect(auth0.login).not.toHaveBeenCalled();
    expect(screen.getByText(/An administrator approves a new account/)).toBeInTheDocument();
  });

  it("tells someone whose account has no role yet that it is waiting for approval", async () => {
    // A new account at Auth0 has no FRIIS role. Giving it one is how the owner approves
    // it; until then the page says to wait, in its own words, and who is waiting.
    const api = fakeApi("auth0");
    vi.mocked(api.me).mockRejectedValue(
      new ApiProblem(
        "Forbidden",
        403,
        "This login has no FRIIS role: the role claim in its token is empty.",
        "r-1",
        "urn:friis:problem:awaiting-approval",
      ),
    );
    const auth0 = fakeAuth0(true);
    const user = userEvent.setup();
    show(<AskScreen />, api, async () => auth0);
    expect(await screen.findByRole("heading", { name: "Your account is waiting for approval" })).toBeInTheDocument();
    const notice = screen.getByRole("status");
    expect(notice).toHaveTextContent("risk@example.com"); // whom the administrator approves
    expect(notice).toHaveTextContent("has no FRIIS role yet");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument(); // nothing went wrong
    await user.click(screen.getByRole("button", { name: "Check again" }));
    expect(auth0.login).toHaveBeenCalled(); // a new token, once a role has been given
    await user.click(screen.getByRole("button", { name: "Log out of Auth0" }));
    expect(auth0.logout).toHaveBeenCalled();
  });

  it("exchanges the one-time code once, though React runs every effect twice in development", async () => {
    // `./start.sh` serves the page in development, where React repeats effects on
    // purpose. A code from Auth0 can be exchanged once: the second try fails the login.
    const api = fakeApi("auth0");
    const auth0 = fakeAuth0(true);
    const connect = vi.fn(async () => auth0);
    render(
      <StrictMode>
        <Desk api={api} apiUrl="http://friis.test" connect={connect}>
          <AskScreen />
        </Desk>
      </StrictMode>,
    );
    expect(await screen.findByText("risk@example.com")).toBeInTheDocument();
    expect(api.loginConfig).toHaveBeenCalledTimes(1);
    expect(connect).toHaveBeenCalledTimes(1);
    expect(auth0.resume).toHaveBeenCalledTimes(1);
  });

  it("says what Auth0 said when it sent the user back with an error, and lets them try again", async () => {
    const user = userEvent.setup();
    const auth0 = fakeAuth0(false);
    vi.mocked(auth0.resume).mockRejectedValue(new Error("Service not found: https://friis-api"));
    show(<AskScreen />, fakeApi("auth0"), async () => auth0);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Auth0 did not complete the login: Service not found: https://friis-api",
    );
    await user.click(screen.getByRole("button", { name: "Log in again" }));
    expect(auth0.login).toHaveBeenCalled();
  });

  it("goes back to the login screen when Auth0 will not renew the token", async () => {
    const api = fakeApi("auth0");
    const auth0 = fakeAuth0(true);
    show(<AskScreen />, api, async () => auth0);
    await screen.findByText("risk@example.com");
    const source = vi.mocked(api.useToken).mock.calls[0]![0] as () => Promise<string>;
    vi.mocked(auth0.token).mockRejectedValue(new Error("login_required"));
    // The request that needed the token fails with a reason a person can act on.
    const failed = await act(() => source().catch((problem: unknown) => problem));
    expect(failed).toMatchObject({ title: "Your login has ended", status: 401 });
    expect(await screen.findByRole("alert")).toHaveTextContent("Your login has ended. Log in again to continue.");
    expect(screen.getByRole("button", { name: "Log in again" })).toBeInTheDocument();
    expect(screen.queryByLabelText("Your question")).not.toBeInTheDocument();
  });

  it("says so in its own words when the page is not at a secure address", async () => {
    const connect = async (): Promise<Auth0> => {
      throw new ApiProblem(
        "Login needs a secure address",
        null,
        "This page is open at http://192.168.1.20:8080. Auth0 login works only over HTTPS, or on localhost.",
      );
    };
    show(<AskScreen />, fakeApi("auth0"), connect);
    expect(await screen.findByRole("heading", { name: "Login needs a secure address" })).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("only over HTTPS, or on localhost");
  });

  it("offers to try again when the API cannot say how to log in", async () => {
    const api = fakeApi();
    vi.mocked(api.loginConfig)
      .mockRejectedValueOnce(new ApiProblem("FRIIS is not reachable", null, "No answer."))
      .mockResolvedValue({ mode: "header", auth0: null, approval: "dashboard" });
    const user = userEvent.setup();
    show(<AskScreen />, api);
    expect(await screen.findByRole("alert")).toHaveTextContent("No answer.");
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByLabelText("Your role")).toBeInTheDocument();
  });
});

describe("Open seats and approval by email (ADR-016)", () => {
  function fakeAuth0(loggedIn: boolean): Auth0 {
    return {
      resume: vi.fn(async () => loggedIn),
      login: vi.fn(async () => undefined),
      signup: vi.fn(async () => undefined),
      token: vi.fn(async () => "auth0-access-token"),
      name: vi.fn(async () => "visitor@example.com"),
      logout: vi.fn(),
    };
  }

  it("draws the page behind an email's button without a login, and asks nothing about one", async () => {
    goTo("/access/");
    window.history.replaceState(null, "", "/access/#t=tok.sig&do=deny");
    const api = fakeApi("auth0");
    api.readAccess = vi.fn(async () => waitingAccess());
    const connect = vi.fn(async () => fakeAuth0(false));
    show(<AccessScreen />, api, connect);
    expect(await screen.findByRole("heading", { name: /asks to get in/ })).toBeInTheDocument();
    expect(api.readAccess).toHaveBeenCalledWith("tok.sig");
    // The owner is not sent to Auth0, and nothing of the desk is drawn around the page.
    expect(api.loginConfig).not.toHaveBeenCalled();
    expect(connect).not.toHaveBeenCalled();
    expect(screen.queryByRole("navigation")).not.toBeInTheDocument();
    // The link's token does not stay in the address bar or in the history.
    expect(window.location.hash).toBe("");
    window.history.replaceState(null, "", "/");
  });

  it("says where the page opens from when its address carries no link", async () => {
    goTo("/access/");
    const api = fakeApi("auth0");
    api.readAccess = vi.fn();
    show(<AccessScreen />, api);
    expect(await screen.findByRole("heading", { name: "This page opens from an email" })).toBeInTheDocument();
    expect(api.readAccess).not.toHaveBeenCalled();
  });

  it("shows a visitor that their login is a protected view", async () => {
    const api = fakeApi("auth0");
    vi.mocked(api.me).mockResolvedValue({ role: "cio", user_id: "google-oauth2|1", email: null, protected: true });
    show(<AskScreen />, api, async () => fakeAuth0(true));
    expect(await screen.findByText("visitor@example.com")).toBeInTheDocument();
    expect(screen.getByText("Chief investment officer")).toBeInTheDocument();
    expect(screen.getByText("Protected view")).toHaveAttribute(
      "title",
      "You read and ask as a Chief Investment Officer. Deciding a ticket and running the ingestion are for a reviewer with a full role.",
    );
  });

  it("shows no such mark on a role the owner gave at Auth0", async () => {
    show(<AskScreen />, fakeApi("auth0"), async () => fakeAuth0(true));
    expect(await screen.findByText("Risk manager")).toBeInTheDocument();
    expect(screen.queryByText("Protected view")).not.toBeInTheDocument();
  });

  it("tells somebody who waits that the owner has an email, where approval is by email", async () => {
    const api = fakeApi("auth0");
    vi.mocked(api.loginConfig).mockResolvedValue({ mode: "auth0", auth0: AUTH0, approval: "email" });
    vi.mocked(api.me).mockRejectedValue(
      new ApiProblem("Forbidden", 403, "The role claim is empty.", "r-1", "urn:friis:problem:awaiting-approval"),
    );
    show(<AskScreen />, api, async () => fakeAuth0(true));
    expect(await screen.findByRole("heading", { name: "Your account is waiting for approval" })).toBeInTheDocument();
    const notice = screen.getByRole("status");
    expect(notice).toHaveTextContent("visitor@example.com");
    expect(notice).toHaveTextContent("The owner has been sent an email");
    expect(notice).toHaveTextContent("confirm your address");
    expect(notice).not.toHaveTextContent("Tell them which account it is");
  });
});
