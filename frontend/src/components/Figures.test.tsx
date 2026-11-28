import { render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { Figure } from "../api/types";
import { Figures } from "./Figures";

// The plots are drawn by Recharts, which needs a real layout: the browser check looks
// at them. Here the plot is stood in for, and everything around it is the page's own:
// the title, the key, the values as a table, the note and the sources.
vi.mock("../charts/Plot", () => ({
  default: ({ figure }: { figure: Figure }) => <div data-testid="plot" data-kind={figure.kind} />,
}));

const BARS: Figure = {
  kind: "bars",
  title: "Test Fund: sector weights against the strictest limit",
  unit: "%",
  rows: [
    { label: "Technology", value: 31.2, against: 25, marked: true },
    { label: "Energy", value: 7, against: 25, marked: false },
  ],
  against: "strictest limit",
  marked: "over its limit",
  note: "12 of 31 shown, the marked ones first.",
  sources: ["limit_check", "FRIIS-DOC-001 §3"],
};
const LINES: Figure = {
  kind: "lines",
  title: "Alpha Fund: monthly return against its benchmark",
  unit: "%",
  dates: ["2025-01-01", "2025-02-01"],
  series: [
    { name: "Alpha Fund", values: [1, -2] },
    { name: "Benchmark", values: [0.5, 0.3] },
  ],
  sources: ["sql_query: portfolio_returns_monthly"],
};
const SHARE: Figure = {
  kind: "share",
  title: "Portfolios that breach a limit",
  count: 2,
  total: 5,
  noun: "portfolios",
  says: "breach at least one limit",
  sources: ["limit_check"],
};
const LADDER: Figure = {
  kind: "ladder",
  title: "Oil Futures: approval required",
  steps: [
    { label: "Level 1", detail: "Portfolio Manager" },
    { label: "Level 2", detail: "Portfolio Manager + Risk Manager" },
    { label: "Level 3", detail: "Investment Committee" },
  ],
  at: 1,
  says: "required for this decision",
  sources: ["approval_route", "FRIIS-DOC-007 §3"],
};

describe("the figures of an answer", () => {
  it("draws nothing for an answer that has none", () => {
    const { container } = render(<Figures figures={[]} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("says who drew them: code, from the rows the answer rests on", () => {
    render(<Figures figures={[SHARE]} />);
    expect(screen.getByRole("region", { name: "Figures" })).toHaveTextContent(
      "Drawn by code from the rows this answer rests on. GPT-5 Mini supplied no number here.",
    );
  });

  it("gives a bar chart its title, its key, its values as a table, its note and its sources", async () => {
    render(<Figures figures={[BARS]} />);
    const figure = screen.getByRole("figure", { name: BARS.title });
    expect(await within(figure).findByTestId("plot")).toHaveAttribute("data-kind", "bars");

    // The key says what each mark is, in words: nothing is told by colour alone.
    const key = within(figure).getByRole("list", { name: "Key" });
    expect(key).toHaveTextContent("Value");
    expect(key).toHaveTextContent("Strictest limit");
    expect(key).toHaveTextContent("Over its limit");

    const [head, first, second] = within(figure).getAllByRole("row", { hidden: true });
    expect(head).toHaveTextContent("NameValueStrictest limit");
    expect(first).toHaveTextContent("Technology31.2%25%Over its limit");
    expect(second).toHaveTextContent("Energy7%25%");
    expect(second).not.toHaveTextContent("Over its limit");

    expect(figure).toHaveTextContent("12 of 31 shown, the marked ones first.");
    expect(figure).toHaveTextContent("From limit_check and FRIIS-DOC-001 §3");
  });

  it("names both lines of a line chart, and lists every point in its table", async () => {
    render(<Figures figures={[LINES]} />);
    const figure = screen.getByRole("figure", { name: LINES.title });
    expect(await within(figure).findByTestId("plot")).toHaveAttribute("data-kind", "lines");
    const key = within(figure).getByRole("list", { name: "Key" });
    expect(within(key).getAllByRole("listitem").map((item) => item.textContent)).toEqual([
      "Alpha Fund",
      "Benchmark",
    ]);
    const rows = within(figure).getAllByRole("row", { hidden: true });
    expect(rows.map((row) => row.textContent)).toEqual([
      "DateAlpha FundBenchmark",
      "Jan 20251%0.5%",
      "Feb 2025-2%0.3%",
    ]);
  });

  it("draws one icon for each thing counted, and says the count in words", () => {
    render(<Figures figures={[SHARE]} />);
    const figure = screen.getByRole("figure", { name: SHARE.title });
    expect(figure.querySelectorAll(".picto__icon")).toHaveLength(5);
    expect(figure.querySelectorAll(".picto__icon--counted")).toHaveLength(2);
    expect(figure).toHaveTextContent("2 of 5 portfolios breach at least one limit.");
    expect(screen.queryByTestId("plot")).not.toBeInTheDocument(); // no chart library for it
  });

  it("marks one step of a ladder and says what the mark means", () => {
    render(<Figures figures={[LADDER]} />);
    const figure = screen.getByRole("figure", { name: LADDER.title });
    const steps = within(figure).getAllByRole("listitem");
    expect(steps.map((step) => step.getAttribute("aria-current"))).toEqual([null, "step", null]);
    expect(steps[1]).toHaveTextContent("Level 2");
    expect(steps[1]).toHaveTextContent("Portfolio Manager + Risk Manager");
    expect(steps[1]).toHaveTextContent("required for this decision");
    expect(steps[0]).not.toHaveTextContent("required for this decision");
  });

  it("keeps a long count to a readable row of icons, and still says the real numbers", () => {
    const many: Figure = { ...SHARE, count: 30, total: 120 };
    render(<Figures figures={[many]} />);
    const figure = screen.getByRole("figure", { name: SHARE.title });
    // One icon stands for several once there are too many to count at a glance.
    expect(figure.querySelectorAll(".picto__icon")).toHaveLength(30);
    expect(figure.querySelectorAll(".picto__icon--counted")).toHaveLength(8);
    expect(figure).toHaveTextContent("30 of 120 portfolios breach at least one limit.");
    expect(figure).toHaveTextContent("Each icon stands for 4.");
  });
});
