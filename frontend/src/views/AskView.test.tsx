import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { type Api, ApiProblem } from "../api/client";
import type { QueryEvent } from "../api/types";
import { failClosed } from "../test/contract";
import { AskView, EXAMPLES } from "./AskView";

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
          { seq: 3, type: "evidence", agent: "A3", items: 5 },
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
    expect(screen.getByText("Working…")).toBeInTheDocument();
    finish?.();
    expect(await screen.findByText("With a person")).toBeInTheDocument();
    expect(screen.queryByText("Working…")).not.toBeInTheDocument();
    // The routing slip stays with the answer: who did each step, and the ID to quote.
    const slip = screen.getByRole("list", { name: "How FRIIS got here" });
    expect(slip).toHaveTextContent("A2Reading: policy documents and portfolio data (a routing rule decided)");
    expect(slip).toHaveTextContent("A35 policy clauses found");
    expect(screen.getByText("req-9")).toBeInTheDocument();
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
