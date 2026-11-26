import type { CSSProperties } from "react";

/**
 * Magnitude by category: one row per category, one hue, the value at the bar's tip.
 * Bars grow from a shared baseline, are 12px thick and round only at the data end.
 * The value is always printed, so nothing depends on hovering.
 */
export interface Bar {
  label: string;
  value: number;
  /** Shown in place of the number, e.g. "$0.0003". */
  shown?: string;
  /** Said under the label, e.g. "8 sections". */
  note?: string;
}

export function BarList({ bars, label, empty }: { bars: Bar[]; label: string; empty: string }) {
  const most = Math.max(...bars.map((bar) => bar.value), 0);
  if (bars.length === 0 || most === 0) return <p className="quiet">{empty}</p>;
  return (
    <ul className="barlist" aria-label={label}>
      {bars.map((bar, index) => (
        <li key={bar.label} className="barlist__row" style={{ "--i": index } as CSSProperties}>
          <span className="barlist__label">
            {bar.label}
            {bar.note && <span className="barlist__note">{bar.note}</span>}
          </span>
          <span className="barlist__track">
            <span className="barlist__bar" style={{ width: `${(bar.value / most) * 100}%` }} />
          </span>
          <span className="barlist__value">{bar.shown ?? bar.value}</span>
        </li>
      ))}
    </ul>
  );
}
