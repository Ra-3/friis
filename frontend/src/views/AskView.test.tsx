import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { type Api, ApiProblem } from "../api/client";
import type { PlanPreview, QueryEvent } from "../api/types";
import { failClosed, summarisedAnswer } from "../test/contract";
import { EXAMPLES } from "../suggestions";
import { AskView, type Conversation } from "./AskView";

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

/** A policy question's plan, as previewPlan returns it: one specialist out, three left. */
function policyPlan(overrides: Partial<PlanPreview> = {}): PlanPreview {
  const left = { runs: false, stage: null, by: null, why: "Left out: this question does not need it", will: [] };
  return {
    question: "What is the maximum drawdown for a Medium-risk portfolio?",
    outcome: "answer",
    says: "FRIIS read this as a question the policy documents answer. 1 of 4 specialists work on it: A3.",
    route: "rag",
    intent: "policy_question",
    use_case: "UC-01",
    decided_by: "model",
    rules: [],
    names: { risk_category: "Medium" },
    specialists: [
      {
        agent: "A3",
        specialist: "document_retrieval",
        runs: true,
        stage: 1,
        by: "model",
        why: "GPT-5 Mini named it for this question",
        will: ['Search the seven policy documents for "maximum drawdown"'],
      },
      { agent: "A4", specialist: "portfolio_analytics", ...left },
      { agent: "A5", specialist: "risk_assessment", ...left },
      { agent: "A6", specialist: "compliance_validation", ...left },
    ],
    model_calls: ["A2 asked GPT-5 Mini for the specialists: once for this preview, and again when it runs"],
    follow_ups: [],
    cost_usd: 0.0001,
    ...overrides,
  };
}

describe("AskView, reviewing the plan first", () => {
  afterEach(() => window.localStorage.clear());

  it("shows the plan and runs nothing until the reader says so", async () => {
    const api = fakeApi({ plan: vi.fn(async () => policyPlan()) });
    const user = userEvent.setup();
    render(<AskView api={api} role="portfolio_manager" />);

    await user.click(screen.getByRole("checkbox", { name: "Review the plan first" }));
    await user.type(screen.getByLabelText("Your question"), "What is the maximum drawdown for a Medium-risk portfolio?");
    await user.click(screen.getByRole("button", { name: "See the plan" }));

    const card = await screen.findByRole("region", { name: "The plan, before it runs" });
    expect(card).toHaveTextContent("1 of 4 specialists work on it: A3.");
    expect(card).toHaveTextContent("Stage 1");
    expect(card).toHaveTextContent("GPT-5 Mini named it for this question");
    expect(within(card).getAllByText("Left out")).toHaveLength(3); // the orchestrator leaves three out
    expect(card).toHaveTextContent("Nothing has been read or sent to a specialist yet.");
    expect(api.ask).not.toHaveBeenCalled();

    await user.click(within(card).getByRole("button", { name: "Run this plan" }));
    await waitFor(() => expect(api.ask).toHaveBeenCalledTimes(1));
    const [request] = vi.mocked(api.ask).mock.calls[0]!;
    expect(request.question).toBe("What is the maximum drawdown for a Medium-risk portfolio?");
    // The model is asked again when it runs: the plan the reader confirmed is the least
    // that run may do, so the specialists shown go with the question.
    expect(request.also).toEqual(["document_retrieval"]);
    expect(screen.queryByRole("region", { name: "The plan, before it runs" })).not.toBeInTheDocument();
  });

  it("lets the reader add a specialist, and the run carries it", async () => {
    const first = policyPlan();
    const [a3, a4, a5, a6] = first.specialists!;
    const wider: PlanPreview = {
      ...first,
      says: "FRIIS read this as a check of the data against the policy documents. 3 of 4 specialists work on it: A3, A4, A5.",
      specialists: [
        a3!,
        { ...a4!, runs: true, stage: 1, by: "asker", why: "You added it" },
        { ...a5!, runs: true, stage: 2, by: "needed", why: "A4 cannot work without it" },
        a6!,
      ],
    };
    const plan = vi.fn(async (request: { also?: string[] }) => (request.also?.length ? wider : first));
    const api = fakeApi({ plan: plan as unknown as Api["plan"] });
    const user = userEvent.setup();
    render(<AskView api={api} role="risk_manager" />);
    await user.click(screen.getByRole("checkbox", { name: "Review the plan first" }));
    await user.type(screen.getByLabelText("Your question"), "What is the drawdown limit?");
    await user.click(screen.getByRole("button", { name: "See the plan" }));

    await user.click(await screen.findByRole("button", { name: "Add A4 to the plan" }));
    expect(await screen.findByText(/3 of 4 specialists work on it/)).toBeInTheDocument();
    expect(plan.mock.calls[1]![0].also).toEqual(["portfolio_analytics"]);
    // There is no way to take one out: a plan only grows.
    expect(screen.queryByRole("button", { name: /remove/i })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Run this plan" }));
    await waitFor(() => expect(api.ask).toHaveBeenCalledTimes(1));
    // The whole confirmed plan: the one added, the one it needs, and the one the model named.
    expect(vi.mocked(api.ask).mock.calls[0]![0].also).toEqual([
      "document_retrieval",
      "portfolio_analytics",
      "risk_assessment",
    ]);
  });

  it("puts a follow-up's answer into the question and reads the plan again", async () => {
    const plan = vi.fn(async () =>
      policyPlan({
        follow_ups: [
          {
            ask: "Which portfolio? As asked, every portfolio is read.",
            options: ["Global Growth Fund", "Income Shield"],
            phrase: "For the {option}.",
            needed: false,
          },
        ],
      }),
    );
    const api = fakeApi({ plan: plan as unknown as Api["plan"] });
    const user = userEvent.setup();
    render(<AskView api={api} role="risk_manager" />);
    await user.click(screen.getByRole("checkbox", { name: "Review the plan first" }));
    await user.type(screen.getByLabelText("Your question"), "Are we within limits?");
    await user.click(screen.getByRole("button", { name: "See the plan" }));

    await user.click(await screen.findByRole("button", { name: "Global Growth Fund" }));
    await waitFor(() => expect(plan).toHaveBeenCalledTimes(2));
    const said = "What is the maximum drawdown for a Medium-risk portfolio? For the Global Growth Fund.";
    expect((plan.mock.calls as unknown as [{ question: string }][])[1]![0].question).toBe(said);
    // The box is closed while a plan is read; opened, it holds what was said.
    await user.click(screen.getByRole("button", { name: "Ask a question" }));
    expect(screen.getByLabelText("Your question")).toHaveValue(said);
    expect(api.ask).not.toHaveBeenCalled();
  });

  it("says what a run would do when a guard would stop it, and lets the reader go back", async () => {
    const api = fakeApi({
      plan: vi.fn(async () =>
        policyPlan({ outcome: "refused", says: "FRIIS cannot do this. It gives no buy or sell advice.", route: "refused", specialists: [], model_calls: [] }),
      ),
    });
    const user = userEvent.setup();
    render(<AskView api={api} role="portfolio_manager" />);
    await user.click(screen.getByRole("checkbox", { name: "Review the plan first" }));
    await user.type(screen.getByLabelText("Your question"), "Which stock should I buy?");
    await user.click(screen.getByRole("button", { name: "See the plan" }));

    const card = await screen.findByRole("region", { name: "The plan, before it runs" });
    expect(card).toHaveTextContent("It gives no buy or sell advice.");
    expect(within(card).queryByText("The specialists")).not.toBeInTheDocument();
    await user.click(within(card).getByRole("button", { name: "Change the question" }));
    expect(screen.queryByRole("region", { name: "The plan, before it runs" })).not.toBeInTheDocument();
    expect(api.ask).not.toHaveBeenCalled();
  });

  it("asks the model to reason as the two sliders say, and says what that costs", async () => {
    const api = fakeApi({ plan: vi.fn(async () => policyPlan()) });
    const user = userEvent.setup();
    render(<AskView api={api} role="risk_manager" />);
    const orchestrator = screen.getByRole("slider", { name: /Orchestrator/ });
    const specialists = screen.getByRole("slider", { name: /Specialists/ });
    expect(orchestrator).toHaveAttribute("aria-valuetext", "minimal"); // what was measured
    expect(screen.queryByText(/Every measured figure is for minimal/)).not.toBeInTheDocument();

    fireEvent.change(orchestrator, { target: { value: "1" } });
    fireEvent.change(specialists, { target: { value: "2" } });
    expect(screen.getByRole("slider", { name: /Orchestrator/ })).toHaveAttribute("aria-valuetext", "low");
    const note = screen.getByText(/Above minimal an answer costs more and takes longer/);
    // The plan is never made with more effort (D23): the note says what a slider does reach.
    expect(note).toHaveTextContent("The plan is always made at minimal");
    expect(note).toHaveTextContent("the orchestrator's setting reaches the summary and its check");
    expect(note).toHaveTextContent("a specialist asks the model only to reword a weak search (A3)");

    await user.type(screen.getByLabelText("Your question"), "What is the drawdown limit?");
    await user.click(screen.getByRole("button", { name: "Ask FRIIS" }));
    await waitFor(() => expect(api.ask).toHaveBeenCalledTimes(1));
    expect(vi.mocked(api.ask).mock.calls[0]![0].reasoning).toEqual({ orchestrator: "low", specialists: "medium" });
  });

  it("runs at once in auto mode, with no plan asked for", async () => {
    const api = fakeApi({ plan: vi.fn() });
    const user = userEvent.setup();
    render(<AskView api={api} role="cio" />);
    expect(screen.getByRole("checkbox", { name: "Review the plan first" })).not.toBeChecked();
    await user.type(screen.getByLabelText("Your question"), "What is the drawdown limit?");
    await user.click(screen.getByRole("button", { name: "Ask FRIIS" }));
    await waitFor(() => expect(api.ask).toHaveBeenCalledTimes(1));
    expect(api.plan).not.toHaveBeenCalled();
    expect(vi.mocked(api.ask).mock.calls[0]![0].reasoning).toEqual({ orchestrator: "minimal", specialists: "minimal" });
  });
});

describe("AskView, the question box once there is an answer", () => {
  /** A conversation with one answer on the page. */
  async function answered(api: Api = fakeApi()) {
    const user = userEvent.setup();
    render(<AskView api={api} role="risk_manager" />);
    await user.type(screen.getByLabelText("Your question"), "Is the fund within its limits?");
    await user.click(screen.getByRole("button", { name: "Ask FRIIS" }));
    await screen.findByText("With a person");
    return { api, user };
  }

  it("is on the page in a new conversation, with no button to open it", () => {
    render(<AskView api={fakeApi()} role="risk_manager" />);

    expect(screen.getByLabelText("Your question")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Ask a question" })).not.toBeInTheDocument();
  });

  it("leaves the page to the answer, behind one button at the corner", async () => {
    await answered();

    expect(screen.queryByLabelText("Your question")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Ask a question" })).toHaveAttribute("aria-expanded", "false");
  });

  it("opens with that button, with the reader in the box, and closes with it", async () => {
    const { user } = await answered();

    await user.click(screen.getByRole("button", { name: "Ask a question" }));
    expect(screen.getByLabelText("Your question")).toHaveFocus();
    expect(screen.getByLabelText("Your question")).toHaveValue(""); // ready for a follow-up

    const close = screen.getByRole("button", { name: "Close the question box" });
    expect(close).toHaveAttribute("aria-expanded", "true");
    await user.click(close);
    expect(screen.queryByLabelText("Your question")).not.toBeInTheDocument();
  });

  it("closes on Escape, gives the button the focus back, and keeps what was typed", async () => {
    const { user } = await answered();
    await user.click(screen.getByRole("button", { name: "Ask a question" }));
    await user.type(screen.getByLabelText("Your question"), "And its technology");

    await user.keyboard("{Escape}");

    expect(screen.queryByLabelText("Your question")).not.toBeInTheDocument();
    const button = screen.getByRole("button", { name: "Ask a question" });
    expect(button).toHaveFocus();
    await user.click(button);
    expect(screen.getByLabelText("Your question")).toHaveValue("And its technology");
  });

  it("closes when the question is sent, so the run and its answer are not covered", async () => {
    let finish: (() => void) | undefined;
    const api = fakeApi();
    const { user } = await answered(api);
    vi.mocked(api.ask).mockImplementation(
      () =>
        new Promise((resolve) => {
          finish = () => resolve({ response: failClosed(), requestId: "req-10" });
        }),
    );
    await user.click(screen.getByRole("button", { name: "Ask a question" }));
    await user.type(screen.getByLabelText("Your question"), "And its technology exposure?");

    await user.click(screen.getByRole("button", { name: "Ask FRIIS" }));

    expect(screen.queryByLabelText("Your question")).not.toBeInTheDocument(); // while it runs
    finish?.();
    expect(await screen.findByText("Earlier in this conversation")).toBeInTheDocument();
    expect(screen.queryByLabelText("Your question")).not.toBeInTheDocument(); // and after
  });

  it("offers the next question where the answer ends", async () => {
    const { user } = await answered();

    await user.click(screen.getByRole("button", { name: "Ask another question" }));

    expect(screen.getByLabelText("Your question")).toHaveFocus();
  });
});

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

    await user.click(screen.getByRole("button", { name: "Ask a question" })); // the box, at the corner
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
    // The run has not ended: the box, opened, will not send a second question yet.
    await user.click(screen.getByRole("button", { name: "Ask a question" }));
    expect(screen.getByRole("button", { name: /Asking/ })).toBeDisabled();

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

describe("AskView, a conversation the reader comes back to", () => {
  /** The desk's part: what is kept while another screen is open. */
  function desk() {
    let kept: Conversation | null = null;
    return {
      recall: () => kept,
      keep: vi.fn((conversation: Conversation) => {
        kept = conversation;
      }),
    };
  }

  async function askFirst(api: Api, held: ReturnType<typeof desk>) {
    const view = render(<AskView api={api} role="risk_manager" {...held} />);
    await userEvent.click(screen.getByRole("button", { name: EXAMPLES[2] }));
    await userEvent.click(screen.getByRole("button", { name: "Ask FRIIS" }));
    await screen.findByText("With a person");
    return view;
  }

  it("shows its answers again, and the next question is asked in the same conversation", async () => {
    const api = fakeApi();
    const held = desk();
    const { unmount } = await askFirst(api, held);
    const [request] = vi.mocked(api.ask).mock.calls[0]!;
    unmount(); // to the Documents screen, to add a PDF

    render(<AskView api={api} role="risk_manager" {...held} />);
    expect(screen.getByText("With a person")).toBeInTheDocument();
    expect(screen.getByText(EXAMPLES[2]!)).toBeInTheDocument(); // the question that was asked
    expect(screen.queryByRole("region", { name: "Example questions" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Ask a question" }));
    await userEvent.type(screen.getByLabelText("Your question"), "And its technology exposure?");
    await userEvent.click(screen.getByRole("button", { name: "Ask FRIIS" }));
    await waitFor(() => expect(api.ask).toHaveBeenCalledTimes(2));
    expect(vi.mocked(api.ask).mock.calls[1]![0].thread_id).toBe(request.thread_id);
    expect(await screen.findByText("Earlier in this conversation")).toBeInTheDocument();
  });

  it("is gone once the reader starts a new one", async () => {
    const api = fakeApi();
    const held = desk();
    const { unmount } = await askFirst(api, held);
    const [request] = vi.mocked(api.ask).mock.calls[0]!;
    await userEvent.click(screen.getByRole("button", { name: "New conversation" }));
    unmount();
    render(<AskView api={api} role="risk_manager" {...held} />);
    expect(screen.getByRole("region", { name: "Example questions" })).toBeInTheDocument();
    expect(screen.queryByText("With a person")).not.toBeInTheDocument();
    expect(held.recall()!.thread).not.toBe(request.thread_id);
  });
});

describe("AskView, the documents FRIIS searches", () => {
  const on = {
    uploads: "on" as const,
    may_share: false,
    limits: { megabytes: 5, pages: 40, passages: 400, each: 5, keep_hours: 24 },
    documents: [],
  };

  it("names the way to the documents under the question box where uploads are switched on", async () => {
    render(<AskView api={fakeApi({ documents: vi.fn(async () => on) })} role="portfolio_manager" />);
    const line = within(await screen.findByRole("region", { name: "Documents" }));
    expect(line.getByRole("link", { name: "See the documents or add one" })).toHaveAttribute("href", "/documents/");
    expect(screen.getByRole("region", { name: "Documents" }).closest("form")).toHaveClass("composer");
    // A document is added on the Documents screen, and nothing here sends the question.
    expect(line.queryByRole("button")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("PDFs to ingest")).not.toBeInTheDocument();
  });

  it("is the question box it always was where uploads are off", async () => {
    const api = fakeApi({ documents: vi.fn(async () => ({ ...on, uploads: "off" as const })) });
    render(<AskView api={api} role="portfolio_manager" />);
    await waitFor(() => expect(api.documents).toHaveBeenCalled());
    expect(screen.queryByRole("region", { name: "Documents" })).not.toBeInTheDocument();
    expect(screen.getByLabelText("Your question")).toBeInTheDocument();
  });
});
