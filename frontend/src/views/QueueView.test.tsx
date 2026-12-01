import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { type Api, ApiProblem, LIST_LIMIT } from "../api/client";
import type { EscalationTicket } from "../api/types";
import { pendingTicket } from "../test/contract";
import { QueueView } from "./QueueView";

function fakeApi(tickets: EscalationTicket[], overrides: Partial<Api> = {}): Api {
  return {
    ask: vi.fn(),
    listTickets: vi.fn(async () => tickets),
    decide: vi.fn(async (_role, _id, decision) => ({
      ...tickets[0]!,
      status: decision.outcome,
      decision: { ...decision, decided_by: "risk_manager", decided_at: "2026-11-14T10:05:00Z" },
    })),
    triggers: vi.fn(async () => []),
    readiness: vi.fn(),
    version: vi.fn(),
    ...overrides,
  } as Api;
}

describe("QueueView", () => {
  it("keeps the queue closed to a portfolio manager and asks for nothing", () => {
    const api = fakeApi([pendingTicket()]);
    render(<QueueView api={api} role="portfolio_manager" />);
    expect(screen.getByText(/Only a risk manager, a compliance officer/)).toBeInTheDocument();
    expect(api.listTickets).not.toHaveBeenCalled();
  });

  it("shows a reviewer the ticket's packet and records the decision once", async () => {
    const ticket = pendingTicket(); // the contract's example ticket
    const api = fakeApi([ticket]);
    const user = userEvent.setup();
    render(<QueueView api={api} role="risk_manager" />);

    const question = (ticket.context as { question: string }).question;
    await user.click(await screen.findByRole("button", { name: new RegExp(question.slice(0, 30)) }));

    const packet = within(screen.getByRole("article", { name: `Ticket ${ticket.ticket_id}` }));
    for (const part of [
      "Why it was sent to a person",
      "The conversation",
      "Policy clauses quoted",
      "Data read",
      "Risk tier",
      "Confidence",
      "How FRIIS got here",
    ]) {
      expect(packet.getByRole("heading", { name: part })).toBeInTheDocument();
    }
    expect(packet.getByText(/the sources give different rules/)).toBeInTheDocument();
    expect(packet.getByText(/required data is missing/)).toBeInTheDocument();
    expect(packet.getByText(/Could not be established: the policy documents are not indexed/)).toBeInTheDocument();

    // The decision box is closed until the reviewer opens it: nothing lies over the ticket.
    expect(screen.queryByLabelText("Note for the record")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Decide this ticket" }));
    const box = within(screen.getByRole("dialog", { name: "Your decision" }));
    expect(box.getByLabelText("Note for the record")).toHaveFocus();
    const approve = box.getByRole("button", { name: "Approve" });
    expect(approve).toBeDisabled(); // a decision needs a note for the record
    await user.type(box.getByLabelText("Note for the record"), "Needs a current risk assessment first.");
    await user.click(box.getByRole("button", { name: "Reject" }));

    expect(api.decide).toHaveBeenCalledWith("risk_manager", ticket.ticket_id, {
      outcome: "rejected",
      note: "Needs a current risk assessment first.",
    });
    expect(await screen.findByText(/Rejected by risk manager/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
    // A decided ticket has nothing to decide: the box and its button are gone.
    expect(screen.queryByRole("dialog", { name: "Your decision" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Decide this ticket" })).not.toBeInTheDocument();
  });

  it("keeps the decision box behind the corner button, and Escape closes it", async () => {
    const api = fakeApi([pendingTicket()]);
    const user = userEvent.setup();
    render(<QueueView api={api} role="cio" />);
    await user.click(await screen.findByRole("button", { name: /Global Growth Fund/ }));
    const opener = screen.getByRole("button", { name: "Decide this ticket" });
    expect(opener).toHaveAttribute("aria-expanded", "false");
    // The link where the ticket ends opens the same box.
    await user.click(screen.getByRole("button", { name: "Give your decision" }));
    expect(screen.getByRole("dialog", { name: "Your decision" })).toBeInTheDocument();
    await user.type(screen.getByLabelText("Note for the record"), "Half a note");
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: "Your decision" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Decide this ticket" })).toHaveFocus();
    // What was written is kept while the ticket stays open.
    await user.click(screen.getByRole("button", { name: "Decide this ticket" }));
    expect(screen.getByLabelText("Note for the record")).toHaveValue("Half a note");
    await user.click(screen.getByRole("button", { name: "Close the decision box" }));
    expect(screen.queryByRole("dialog", { name: "Your decision" })).not.toBeInTheDocument();
    expect(api.decide).not.toHaveBeenCalled();
  });

  it("says so when someone else decided the ticket first", async () => {
    const ticket = pendingTicket();
    const api = fakeApi([ticket], {
      decide: vi.fn(async () => {
        throw new ApiProblem("Conflict", 409, "This ticket was already decided.");
      }),
    });
    const user = userEvent.setup();
    render(<QueueView api={api} role="cio" />);
    await user.click(await screen.findByRole("button", { name: /Global Growth Fund/ }));
    await user.click(screen.getByRole("button", { name: "Give your decision" }));
    await user.type(screen.getByLabelText("Note for the record"), "Approved after review.");
    await user.click(screen.getByRole("button", { name: "Approve" }));
    // The refusal is shown in the box, which stays open.
    const box = within(screen.getByRole("dialog", { name: "Your decision" }));
    expect(await box.findByRole("alert")).toHaveTextContent("Conflict: This ticket was already decided.");
  });

  it("filters by state and searches by question, trigger or ticket ID", async () => {
    const waiting = pendingTicket();
    const decided: EscalationTicket = {
      ...pendingTicket(),
      ticket_id: "9a1b2c3d-0000-4000-8000-000000000001",
      status: "approved",
      triggers: ["E2"],
      context: { question: "Approve the Emerging Market ETF position?" },
    };
    const user = userEvent.setup();
    render(<QueueView api={fakeApi([waiting, decided])} role="risk_manager" />);

    const tickets = () => within(screen.getByRole("list", { name: "Tickets" })).queryAllByRole("button");
    await screen.findByRole("list", { name: "Tickets" });
    expect(tickets()).toHaveLength(1); // opens on what is waiting
    expect(screen.getByRole("button", { name: /Waiting 1/ })).toHaveAttribute("aria-pressed", "true");
    await user.click(screen.getByRole("button", { name: /Decided 1/ }));
    expect(tickets()[0]).toHaveTextContent("Approve the Emerging Market ETF position?E2Approved, ");
    await user.click(screen.getByRole("button", { name: /All 2/ }));
    expect(tickets()).toHaveLength(2);

    const search = screen.getByLabelText("Search tickets");
    await user.type(search, "emerging");
    expect(tickets()).toHaveLength(1);
    await user.clear(search);
    await user.type(search, "E2");
    expect(tickets()).toHaveLength(1);
    await user.clear(search);
    await user.type(search, "no such ticket");
    expect(screen.getByText("No ticket matches.")).toBeInTheDocument();
  });

  it("opens a long reply in the conversation on its first lines", async () => {
    const ticket = pendingTicket();
    const reply = ["FRIIS-DOC-002 §4: first clause", "FRIIS-DOC-002 §7: second clause", "FRIIS-DOC-005 §4: third clause"];
    ticket.context = {
      ...ticket.context,
      conversation: [
        { speaker: "user", text: "What is the drawdown limit?" },
        { speaker: "assistant", text: reply.join("\n") },
      ],
    };
    const user = userEvent.setup();
    render(<QueueView api={fakeApi([ticket])} role="risk_manager" />);
    await user.click(await screen.findByRole("button", { name: /Global Growth Fund/ }));
    expect(screen.getByText(reply[1]!)).toBeInTheDocument();
    expect(screen.queryByText(reply[2]!)).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Show all 3 lines" }));
    expect(screen.getByText(reply[2]!)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Show less" }));
    expect(screen.queryByText(reply[2]!)).not.toBeInTheDocument();
  });

  it("says so when the list may not be every ticket", async () => {
    const many = Array.from({ length: LIST_LIMIT }, (_, n) => ({ ...pendingTicket(), ticket_id: `ticket-${n}` }));
    render(<QueueView api={fakeApi(many)} role="cio" />);
    expect(await screen.findByText(/The newest 50 tickets are listed/)).toBeInTheDocument();
  });

  it("says the queue did not load, and loads it again on Refresh", async () => {
    const api = fakeApi([pendingTicket()]);
    vi.mocked(api.listTickets).mockRejectedValueOnce(new ApiProblem("FRIIS is not reachable", null, "No answer."));
    const user = userEvent.setup();
    render(<QueueView api={api} role="risk_manager" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("FRIIS is not reachable. No answer.");
    await user.click(screen.getByRole("button", { name: "Refresh" }));
    expect(await screen.findByRole("list", { name: "Tickets" })).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("marks a quoted clause that comes from an uploaded document, and names the document", async () => {
    // A reviewer decides from the ticket: an upload must not read as a reviewed policy.
    const base = pendingTicket();
    const ticket = {
      ...base,
      context: {
        ...(base.context as object),
        clauses: [
          { citation: "FRIIS-DOC-001 §2", title: "Diversification", page: 2, text: "No single holding may exceed 5% of NAV." },
          {
            citation: "FRIIS-DOC-101 §p1",
            title: "Vendor Risk Policy",
            page: 1,
            text: "A single vendor may hold at most 15% of client records.",
            uploaded: true,
            document: "Vendor Risk Policy.pdf",
          },
        ],
      },
    } as EscalationTicket;
    const user = userEvent.setup();
    render(<QueueView api={fakeApi([ticket])} role="risk_manager" />);
    const question = (ticket.context as { question: string }).question;
    await user.click(await screen.findByRole("button", { name: new RegExp(question.slice(0, 30)) }));

    const packet = within(screen.getByRole("article", { name: `Ticket ${ticket.ticket_id}` }));
    const part = packet.getByRole("heading", { name: "Policy clauses quoted" }).closest("section")!;
    const [shipped, uploaded] = within(part).getAllByRole("listitem");
    expect(within(shipped!).queryByText("Uploaded")).not.toBeInTheDocument();
    expect(within(uploaded!).getByText("Uploaded")).toBeInTheDocument();
    expect(within(uploaded!).getByText(/Vendor Risk Policy\.pdf/)).toBeInTheDocument();
    // The part says what the mark means, once, and only when a clause carries it.
    expect(within(part).getByRole("note")).toHaveTextContent(
      "A clause marked Uploaded is from a document somebody added, not from the policies that ship with FRIIS",
    );
  });

  it("says nothing about uploads on a ticket that quotes none", async () => {
    const ticket = pendingTicket();
    const user = userEvent.setup();
    render(<QueueView api={fakeApi([ticket])} role="risk_manager" />);
    const question = (ticket.context as { question: string }).question;
    await user.click(await screen.findByRole("button", { name: new RegExp(question.slice(0, 30)) }));
    const packet = within(screen.getByRole("article", { name: `Ticket ${ticket.ticket_id}` }));
    const part = packet.getByRole("heading", { name: "Policy clauses quoted" }).closest("section")!;
    expect(within(part).queryByText("Uploaded")).not.toBeInTheDocument();
    expect(within(part).queryByRole("note")).not.toBeInTheDocument();
  });

  it("tells a reviewer when nothing is waiting", async () => {
    render(<QueueView api={fakeApi([])} role="compliance_officer" />);
    expect(await screen.findByText("No tickets. Nothing is waiting for a decision.")).toBeInTheDocument();
  });
});

describe("QueueView, for a visitor in the protected view", () => {
  it("says whose tickets these are, with some and with none", async () => {
    const some = render(<QueueView api={fakeApi([pendingTicket()])} role="cio" protectedView />);
    expect(await screen.findByText(/You see the tickets your own questions opened, and no other\./)).toBeInTheDocument();
    some.unmount();
    render(<QueueView api={fakeApi([])} role="cio" protectedView />);
    expect(await screen.findByText("No tickets. None of your questions was handed to a person.")).toBeInTheDocument();
  });

  it("does not say so to a reviewer, who sees them all", async () => {
    render(<QueueView api={fakeApi([pendingTicket()])} role="cio" />);
    await screen.findByRole("list", { name: "Tickets" });
    expect(screen.queryByText(/your own questions opened/)).not.toBeInTheDocument();
  });

  it("shows the ticket and its packet, and offers no decision", async () => {
    const ticket = pendingTicket();
    const api = fakeApi([ticket]);
    const user = userEvent.setup();
    const { container } = render(<QueueView api={api} role="cio" protectedView />);
    const question = (ticket.context as { question: string }).question;
    await user.click(await screen.findByRole("button", { name: new RegExp(question.slice(0, 30)) }));

    const packet = within(screen.getByRole("article", { name: `Ticket ${ticket.ticket_id}` }));
    expect(packet.getByRole("heading", { name: "Why it was sent to a person" })).toBeInTheDocument();
    // No way to the decision box, at the ticket's end or at the corner.
    expect(screen.queryByRole("button", { name: "Give your decision" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Decide this ticket" })).not.toBeInTheDocument();
    expect(packet.getByRole("note")).toHaveTextContent("Protected view");
    expect(packet.getByRole("note")).toHaveTextContent("a reviewer with a full role");
    // Nothing stands at the corner, so the screen keeps its whole width.
    expect(container.querySelector(".view--deciding")).toBeNull();
    expect(api.decide).not.toHaveBeenCalled();
  });
});
