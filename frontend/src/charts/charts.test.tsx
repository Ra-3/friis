import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { BarList } from "./BarList";
import { LatencyChart, type Point } from "./LatencyChart";

const POINTS: Point[] = [
  // newest first, as the API sends them
  { id: "c", at: "2026-11-25T06:10:16Z", ms: 4200, label: "Policy and data" },
  { id: "b", at: "2026-11-25T06:10:15Z", ms: 900, label: "Portfolio data" },
  { id: "a", at: "2026-11-25T06:10:14Z", ms: 2400, label: "Policy documents" },
];

describe("LatencyChart", () => {
  it("plots each question against the target, oldest first, and names the target", () => {
    render(<LatencyChart points={POINTS} targetMs={3000} />);
    const chart = screen.getByRole("img", { name: "Seconds each recent question took" });
    expect(within(chart).getByText("3 s target")).toBeInTheDocument();
    // The axis reaches past the slowest question (4.2 s), not just the target.
    expect(within(chart).getByText("6 s")).toBeInTheDocument();
    const dots = within(chart).getAllByRole("button");
    expect(dots.map((dot) => dot.getAttribute("aria-label"))).toEqual([
      "Policy documents, 2.40 seconds",
      "Portfolio data, 0.90 seconds",
      "Policy and data, 4.20 seconds",
    ]);
    // Position says which missed the target: the slow one is drawn above the line.
    const y = (dot: Element) => Number(dot.querySelector(".chart__dot")!.getAttribute("cy"));
    const line = Number(chart.querySelector(".chart__target")!.getAttribute("y1"));
    expect(y(dots[2]!)).toBeLessThan(line);
    expect(y(dots[0]!)).toBeGreaterThan(line);
  });

  it("shows a question's figures on hover and on focus, and opens it on click or Enter", async () => {
    const onPick = vi.fn();
    const user = userEvent.setup();
    render(<LatencyChart points={POINTS} targetMs={3000} onPick={onPick} />);
    const slow = screen.getByRole("button", { name: /4\.20 seconds/ });
    await user.hover(slow);
    expect(screen.getByRole("status")).toHaveTextContent(/^4\.20 sPolicy and data/);
    await user.unhover(slow);
    expect(screen.queryByRole("status")).not.toBeInTheDocument();

    await user.click(slow);
    expect(onPick).toHaveBeenLastCalledWith("c");
    const first = screen.getByRole("button", { name: /2\.40 seconds/ });
    act(() => first.focus()); // a keyboard reader gets the same figures
    expect(screen.getByRole("status")).toHaveTextContent("2.40 s");
    await user.keyboard("{Enter}");
    expect(onPick).toHaveBeenLastCalledWith("a");
  });

  it("draws one question in the middle, and says so when there is none", () => {
    const { rerender } = render(<LatencyChart points={[POINTS[0]!]} targetMs={6000} />);
    expect(screen.getAllByRole("button")).toHaveLength(1);
    rerender(<LatencyChart points={[]} targetMs={3000} />);
    expect(screen.getByText(/No question has been asked/)).toBeInTheDocument();
  });
});

describe("BarList", () => {
  it("sizes each bar against the largest and prints every value", () => {
    render(
      <BarList
        label="Questions by route"
        empty="No question yet."
        bars={[
          { label: "Policy documents", value: 8 },
          { label: "Portfolio data", value: 2 },
          { label: "Cost", value: 4, shown: "$0.0003" },
        ]}
      />,
    );
    const rows = within(screen.getByRole("list", { name: "Questions by route" })).getAllByRole("listitem");
    const width = (row: HTMLElement) => row.querySelector<HTMLElement>(".barlist__bar")!.style.width;
    expect(rows.map(width)).toEqual(["100%", "25%", "50%"]);
    expect(rows[0]).toHaveTextContent("Policy documents8");
    expect(rows[2]).toHaveTextContent("$0.0003"); // the caller's wording, when given
  });

  it("says there is nothing to show instead of drawing empty bars", () => {
    const { rerender } = render(<BarList label="Tickets" empty="No ticket has been opened." bars={[]} />);
    expect(screen.getByText("No ticket has been opened.")).toBeInTheDocument();
    rerender(<BarList label="Tickets" empty="No ticket has been opened." bars={[{ label: "E1", value: 0 }]} />);
    expect(screen.queryByRole("list")).not.toBeInTheDocument();
  });
});
