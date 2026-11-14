import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { Api } from "./api/client";
import { App } from "./App";
import { loadConfig } from "./config";

function fakeApi(): Api {
  return {
    ask: vi.fn(),
    listTickets: vi.fn(async () => []),
    decide: vi.fn(),
    triggers: vi.fn(async () => []),
    readiness: vi.fn(async () => ({ status: "ready" as const, checks: { policy: "ok" } })),
    version: vi.fn(async () => ({ name: "friis", version: "0.1.0", environment: "test", api_prefix: "/api/v1" })),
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
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Ask about portfolio risk");
    await user.selectOptions(screen.getByLabelText("Your role"), "compliance_officer");
    unmount();
    await open();
    expect(screen.getByLabelText("Your role")).toHaveValue("compliance_officer");
  });

  it("follows the address bar to the queue and the status page", async () => {
    window.location.hash = "#/status";
    render(<App api={fakeApi()} apiUrl="http://friis.test" />);
    expect(await screen.findByText("Ready to answer questions.")).toBeInTheDocument();
    expect(screen.getByText("http://friis.test")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Service status" })).toHaveAttribute("aria-current", "page");
  });
});

describe("loadConfig", () => {
  it("reads the API address from config.json beside the page", async () => {
    const fetcher = vi.fn(async () => new Response(JSON.stringify({ apiUrl: "https://api.example.test" })));
    expect(await loadConfig(fetcher)).toEqual({ apiUrl: "https://api.example.test" });
    expect(fetcher).toHaveBeenCalledWith("config.json", { cache: "no-store" }); // a relative path
  });

  it("falls back to a local API when the file is missing or broken", async () => {
    const missing = vi.fn(async () => new Response("not found", { status: 404 }));
    const broken = vi.fn(async () => new Response("{"));
    expect(await loadConfig(missing)).toEqual({ apiUrl: "http://localhost:8000" });
    expect(await loadConfig(broken)).toEqual({ apiUrl: "http://localhost:8000" });
  });
});
