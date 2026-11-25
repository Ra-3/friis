import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { opsTrace } from "../test/contract";
import { TraceDrawer } from "./TraceDrawer";

describe("TraceDrawer", () => {
  it("shows a request's steps as a timeline and links to its Langfuse trace", async () => {
    const trace = opsTrace(); // the contract's example: a policy question
    render(<TraceDrawer trace={trace} problem={null} onClose={() => undefined} />);

    const drawer = within(screen.getByRole("dialog", { name: "Request trace" }));
    expect(drawer.getByText(trace.request_id)).toBeInTheDocument();
    expect(drawer.getAllByText("2.41 s")).toHaveLength(2); // the request, and its root step
    expect(drawer.getByText("1, $0.00024")).toBeInTheDocument(); // model calls and cost
    expect(drawer.getByText("route:rag")).toBeInTheDocument();
    expect(drawer.getByRole("link", { name: "Open in Langfuse" })).toHaveAttribute(
      "href",
      trace.langfuse_url,
    );

    const steps = within(drawer.getByRole("list", { name: "Steps of the request" }));
    expect(steps.getAllByRole("listitem")).toHaveLength(trace.steps.length);
    // A model call, a tool and an embedding are told apart from the graph's own steps.
    expect(steps.getByText("generation")).toBeInTheDocument();
    expect(steps.getByText("tool")).toBeInTheDocument();
    expect(steps.getByText("embedding")).toBeInTheDocument();

    // Opened, a step says what it decided: the model, the prompt version, the tokens.
    await userEvent.click(steps.getByRole("button", { name: /llm\.complete/ }));
    expect(steps.getByText("a2_intent_classifier.v4")).toBeInTheDocument();
    expect(steps.getByText('{"input":1042,"output":18}')).toBeInTheDocument();
  });

  it("says so when a request has no trace in Langfuse, and a step with nothing to show cannot open", () => {
    const trace = { ...opsTrace(), langfuse_url: null };
    trace.steps[1] = { ...trace.steps[1]!, decided: {} };
    render(<TraceDrawer trace={trace} problem={null} onClose={() => undefined} />);
    // A page load is never sent to Langfuse, connected or not: only a question or a decision is.
    expect(screen.getByText(/No trace in Langfuse to link to/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Open in Langfuse" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /graph\.guard/ })).toBeDisabled();
  });

  it("marks a step that failed, with the error's name", () => {
    const trace = opsTrace();
    trace.steps[5] = { ...trace.steps[5]!, status: "error", error: "ReadTimeout" };
    render(<TraceDrawer trace={trace} problem={null} onClose={() => undefined} />);
    expect(screen.getByText("ReadTimeout").closest("li")).toHaveClass("waterfall__row--error");
  });

  it("waits, reports a trace that is gone, and closes on Escape", async () => {
    const onClose = vi.fn();
    const { rerender } = render(<TraceDrawer trace={null} problem={null} onClose={onClose} />);
    expect(screen.getByText("Loading the trace…")).toBeInTheDocument();
    rerender(<TraceDrawer trace={null} problem="No recent request 'req-1'." onClose={onClose} />);
    expect(screen.getByRole("alert")).toHaveTextContent("No recent request 'req-1'.");
    await userEvent.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledTimes(1);
    await userEvent.click(screen.getByRole("button", { name: "Close the trace" }));
    expect(onClose).toHaveBeenCalledTimes(2);
  });
});
