import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { type Api, ApiProblem } from "../api/client";
import type { QueryEvent } from "../api/types";
import { failClosed, summarisedAnswer } from "../test/contract";
import { EXAMPLES } from "../suggestions";
import { AskView } from "./AskView";

function fakeApi(overrides: Partial<Api> = {}): Api {
  return {
    ask: vi.fn(async () => ({ response: failClosed(), requestId: "req-9" })),
    listTickets: vi.fn(async () => []),
    decide: vi.fn(),
    triggers: vi.fn(async () => []),
    readiness: vi.fn(),
    version: vi.fn(),
    ...overrides,
  } as Api;
}

describe("AskView", () => {
  it("asks with the chosen role in one conversation thread and shows the reply", async () => {
    const api = fakeApi();
    const user = userEvent.setup();
    render(<AskView api={api} role="risk_manager" />);

    await user.click(screen.getByRole("button", { name: EXAMPLES[2] }));
    await user.click(screen.getByRole("button", { name: "Ask FRIIS" }));

    expect(await screen.findByText("With a person")).toBeInTheDocument();
    const [request, role] = vi.mocked(api.ask).mock.calls[0]!;
    expect(request.question).toBe(EXAMPLES[2]);
    expect(request.thread_id).toMatch(/^web-[A-Za-z0-9_.:-]+$/); // the API's thread ID rule
    expect(role).toBe("risk_manager");
    expect(screen.getByLabelText("Your question")).toHaveValue(""); // ready for a follow-up

    await user.type(screen.getByLabelText("Your question"), "And its technology exposure?");
    await user.click(screen.getByRole("button", { name: "Ask FRIIS" }));
    await waitFor(() => expect(api.ask).toHaveBeenCalledTimes(2));
    const [followUp] = vi.mocked(api.ask).mock.calls[1]!;
    expect(followUp.thread_id).toBe(request.thread_id); // the same conversation
    expect(await screen.findByText("Earlier in this conversation")).toBeInTheDocument();
  });

  it("does not send a question shorter than the API accepts", async () => {
    const api = fakeApi();
    const user = userEvent.setup();
    render(<AskView api={api} role="cio" />);
    await user.type(screen.getByLabelText("Your question"), "Hi");
    expect(screen.getByRole("button", { name: "Ask FRIIS" })).toBeDisabled();
    expect(api.ask).not.toHaveBeenCalled();
  });

  it("shows each step while the question runs", async () => {
    let finish: (() => void) | undefined;
    const api = fakeApi({
      ask: vi.fn(async (_request, _role, onEvent) => {
        const steps: QueryEvent[] = [
          { seq: 1, type: "received", thread_id: null },
          { seq: 2, type: "routed", route: "hybrid", risk_level: null, decided_by: "rule" },
          { seq: 3, type: "planned", stages: [["A3", "A4"], ["A5"]], proposed: ["A3", "A4", "A5"] },
          { seq: 4, type: "evidence", agent: "A3", items: 5 },
        ];
        steps.forEach((step) => onEvent?.(step));
        await new Promise<void>((resolve) => (finish = resolve));
        return { response: failClosed(), requestId: "req-9" };
      }),
    });
    const user = userEvent.setup();
    render(<AskView api={api} role="cio" />);
    await user.type(screen.getByLabelText("Your question"), "Is the fund within its limits?");
    await user.click(screen.getByRole("button", { name: "Ask FRIIS" }));

    expect(await screen.findByText("Reading: policy documents and portfolio data")).toBeInTheDocument();
    expect(screen.getByText("5 policy clauses found")).toBeInTheDocument();
    // While it runs, the pipeline shows which agent is working and which wait.
    expect(screen.getByLabelText("A3 Retrieve: done")).toBeInTheDocument();
    expect(screen.getByLabelText("A4 Query data: working")).toBeInTheDocument();
    expect(screen.getByLabelText("A8 Verify: waiting")).toBeInTheDocument();
    expect(screen.getByLabelText("A6 Compliance: not needed")).toBeInTheDocument();
    expect(screen.getByText("Working…")).toBeInTheDocument();
    finish?.();
    expect(await screen.findByText("With a person")).toBeInTheDocument();
    expect(screen.queryByText("Working…")).not.toBeInTheDocument();
    // The pipeline stays with the answer, and its Trace tab keeps the routing slip:
    // who did each step, and the ID to quote.
    expect(screen.getByLabelText("A3 Retrieve: done")).toHaveTextContent("5 clauses");
    await user.click(screen.getByRole("tab", { name: "Trace" }));
    const slip = screen.getByRole("list", { name: "How FRIIS got here" });
    expect(slip).toHaveTextContent("A2Reading: policy documents and portfolio data (a routing rule decided)");
    expect(slip).toHaveTextContent("A1Plan: A3 with A4, then A5 (GPT-5 Mini proposed A3, A4, A5)");
    expect(slip).toHaveTextContent("A35 policy clauses found");
    expect(screen.getByText("req-9")).toBeInTheDocument();
  });

  it("shows the checked answer as soon as it is released, and adds the summary when it arrives", async () => {
    const complete = summarisedAnswer();
    const checked = { ...complete, summary: null };
    let finish: (() => void) | undefined;
    const api = fakeApi({
      ask: vi.fn(async (_request, _role, onEvent) => {
        const steps: QueryEvent[] = [
          { seq: 1, type: "received", thread_id: null },
          { seq: 2, type: "routed", route: "rag", risk_level: null, decided_by: "model" },
          { seq: 3, type: "planned", stages: [["A3"]], proposed: ["A3"] },
          { seq: 4, type: "evidence", agent: "A3", items: 2 },
          { seq: 5, type: "drafted", attempt: 1 },
          { seq: 6, type: "verified", verdict: "pass", confidence: 1 },
          { seq: 7, type: "released", response: checked },
        ];
        steps.forEach((step) => onEvent?.(step));
        await new Promise<void>((resolve) => (finish = resolve));
        onEvent?.({ seq: 8, type: "summarised", attempt: 1 });
        onEvent?.({ seq: 9, type: "critiqued", attempt: 1, verdict: "pass", checked_by: "model", problems: 0 });
        return { response: complete, requestId: "req-10" };
      }),
    });
    const user = userEvent.setup();
    render(<AskView api={api} role="portfolio_manager" />);
    await user.type(screen.getByLabelText("Your question"), "What is the maximum drawdown?");
    await user.click(screen.getByRole("button", { name: "Ask FRIIS" }));

    // Released: the evidence can be read while the summary is still being written.
    expect(await screen.findByText("Answered by FRIIS")).toBeInTheDocument();
    expect(screen.getByText(/Max Drawdown Limit/)).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Summary" })).toHaveAttribute("aria-busy", "true");
    expect(screen.getByLabelText("A1 Summarise: working")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Asking/ })).toBeDisabled(); // the run has not ended

    finish?.();
    expect(await screen.findByText(/A Medium-risk portfolio may draw down at most 8%\./)).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Summary" })).not.toHaveAttribute("aria-busy");
    expect(screen.getByLabelText("A8 Critique: done")).toHaveTextContent("passed");
    await user.click(screen.getByRole("tab", { name: "Trace" }));
    const slip = screen.getByRole("list", { name: "How FRIIS got here" });
    expect(slip).toHaveTextContent("A1Summary written");
    expect(slip).toHaveTextContent("A8Summary passed its check (code, then GPT-5 Mini)");
  });

  it("explains a failure and gives the request ID to quote", async () => {
    const api = fakeApi({
      ask: vi.fn(async () => {
        throw new ApiProblem("Nothing was answered", null, "Quote the request ID.", "req-42");
      }),
    });
    const user = userEvent.setup();
    render(<AskView api={api} role="cio" />);
    await user.type(screen.getByLabelText("Your question"), "What is the drawdown limit?");
    await user.click(screen.getByRole("button", { name: "Ask FRIIS" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Nothing was answered.");
    expect(alert).toHaveTextContent("Request ID: req-42");
    expect(screen.getByLabelText("Your question")).toHaveValue("What is the drawdown limit?");
  });
});
