/**
 * The words of a figure (ADR-017): how a value, a date and a whole figure are said.
 *
 * A figure arrives finished from the API: code built it from the rows the question read.
 * Nothing here computes a number. These functions only print what came, the same way in
 * the drawing, in its tooltip, in the table under it and in what a screen reader is told.
 */
import type { Figure } from "./api/types";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const ISO = /^(\d{4})-(\d{2})-(\d{2})$/;
const plain = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });
const money = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  notation: "compact",
  maximumFractionDigits: 2,
});

/** A value as a reader sees it: "31.2%", "72", "$1.25M". Two decimals at most. */
export function shown(value: number, unit: string): string {
  if (unit === "USD") return money.format(value);
  const text = plain.format(value);
  return unit === "%" ? `${text === "-0" ? "0" : text}%` : text;
}

/** Dates as a reader sees them: months when every date is a month's first day, days
    otherwise. A text that is no ISO date is shown as it came. */
export function dated(dates: string[]): string[] {
  const parts = dates.map((date) => ISO.exec(date));
  const monthly = parts.every((found) => found?.[3] === "01");
  return dates.map((date, index) => {
    const found = parts[index];
    const month = found ? MONTHS[Number(found[2]) - 1] : undefined;
    if (!found || !month) return date;
    return monthly ? `${month} ${found[1]}` : `${Number(found[3])} ${month} ${found[1]}`;
  });
}

/** A figure in a sentence or two: what a screen reader is told, and what stands under a
    pictograph, so no figure depends on its picture. */
export function said(figure: Figure): string {
  switch (figure.kind) {
    case "share":
      return `${figure.count} of ${figure.total} ${figure.noun} ${figure.says}.`;
    case "ladder": {
      const step = figure.steps[figure.at];
      const name = step?.detail ? `${step.label} (${step.detail})` : (step?.label ?? "");
      return `${name}, step ${figure.at + 1} of ${figure.steps.length}: ${figure.says}.`;
    }
    case "bars": {
      const marked = figure.rows.filter((row) => row.marked);
      const count = `${figure.rows.length} ${figure.rows.length === 1 ? "row" : "rows"}.`;
      if (marked.length === 0 || !figure.marked) return count;
      const names = marked.map((row) => `${row.label}, ${shown(row.value, figure.unit)},`);
      return `${count} ${names.join(" and ")} ${marked.length === 1 ? "is" : "are"} ${figure.marked}.`;
    }
    case "lines": {
      const days = dated(figure.dates);
      const ends = figure.series.map(
        (series) => `${series.name} ends at ${shown(series.values.at(-1) ?? 0, figure.unit)}`,
      );
      return `${days[0]} to ${days.at(-1)}. ${ends.join(", ")}.`;
    }
  }
}
