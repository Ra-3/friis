import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { type Api, ApiProblem } from "../api/client";
import type { AccessRequestView } from "../api/types";
import { approvedAccess, waitingAccess } from "../test/contract";
import { AccessView } from "./AccessView";

const TOKEN = "eyJzIjoiYSJ9.c2lnbmF0dXJl";

function fakeApi(overrides: Partial<Api> = {}): Api {
  return {
    readAccess: vi.fn(async () => waitingAccess()),
    decideAccess: vi.fn(async () => approvedAccess()),
    ...overrides,
  } as Api;
}

describe("AccessView, the page behind a button of FRIIS's email", () => {
  it("shows who is asking, and decides nothing until a button is pressed here", async () => {
    const api = fakeApi();
    // The owner pressed Deny in the email: that only opened this page.
    render(<AccessView api={api} token={TOKEN} wanted="deny" />);
    expect(
      await screen.findByRole("heading", { name: "priya.nair@example.com asks to get in" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Priya Nair")).toBeInTheDocument();
    expect(screen.getByText("Google")).toBeInTheDocument();
    expect(screen.getByText(/protected view/)).toBeInTheDocument();
    expect(api.readAccess).toHaveBeenCalledWith(TOKEN);
    expect(api.decideAccess).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Approve" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Deny" })).toBeInTheDocument();
  });

  it("approves when Approve is pressed, once, and says what follows", async () => {
    const api = fakeApi();
    const user = userEvent.setup();
    render(<AccessView api={api} token={TOKEN} wanted="approve" />);
    await user.click(await screen.findByRole("button", { name: "Approve" }));
    expect(api.decideAccess).toHaveBeenCalledTimes(1);
    expect(api.decideAccess).toHaveBeenCalledWith(TOKEN, "approve");
    expect(
      await screen.findByRole("heading", { name: "priya.nair@example.com is approved" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("at their next login");
    // What is left to do about somebody who is in: take it back.
    expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Remove this visitor" })).toBeInTheDocument();
  });

  it("offers only to remove somebody who took an open seat", async () => {
    const seated: AccessRequestView = { ...waitingAccess(), state: "seated", seat: 3, choices: ["deny"] };
    const denied: AccessRequestView = { ...seated, state: "denied", choices: ["approve"] };
    const api = fakeApi({
      readAccess: vi.fn(async () => seated),
      decideAccess: vi.fn(async () => denied),
    });
    const user = userEvent.setup();
    render(<AccessView api={api} token={TOKEN} wanted="deny" />);
    expect(
      await screen.findByRole("heading", { name: "priya.nair@example.com is in, on seat 3 of 5" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Remove this visitor" }));
    expect(api.decideAccess).toHaveBeenCalledWith(TOKEN, "deny");
    expect(
      await screen.findByRole("heading", { name: "priya.nair@example.com is refused" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("two hours at most");
  });

  it("says so when the address carries no link, and asks the API nothing", () => {
    const api = fakeApi();
    render(<AccessView api={api} token={null} wanted={null} />);
    expect(screen.getByRole("heading", { name: "This page opens from an email" })).toBeInTheDocument();
    expect(api.readAccess).not.toHaveBeenCalled();
  });

  it("shows the API's own words for a link that has ended, and no button", async () => {
    const ended = new ApiProblem("Gone", 410, "This link has ended: a link lasts seven days.");
    const api = fakeApi({ readAccess: vi.fn(async () => Promise.reject(ended)) });
    render(<AccessView api={api} token={TOKEN} wanted="approve" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("a link lasts seven days");
    expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
  });

  it("keeps the request on the page when a decision could not be recorded", async () => {
    const down = new ApiProblem("Service Unavailable", 503, "The database is unavailable.");
    const api = fakeApi({ decideAccess: vi.fn(async () => Promise.reject(down)) });
    const user = userEvent.setup();
    render(<AccessView api={api} token={TOKEN} wanted="approve" />);
    await user.click(await screen.findByRole("button", { name: "Approve" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The database is unavailable.");
    // Nothing was decided: the two buttons are still there to try again.
    expect(screen.getByRole("heading", { name: /asks to get in/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Deny" })).toBeEnabled();
  });
});
