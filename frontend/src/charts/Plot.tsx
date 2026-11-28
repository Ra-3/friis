"use client";

import {
  Bar,
  CartesianGrid,
  Cell,
  ComposedChart,
  LabelList,
  Line,
  LineChart,
  ReferenceLine,
  Tooltip,
  usePlotArea,
  XAxis,
  YAxis,
} from "recharts";

import type { BarsFigure, Figure, FigureRow, LinesFigure } from "../api/types";
import { dated, shown } from "../figures";

/**
 * The plots of an answer's figures, drawn by Recharts (ADR-017). This file is the only
 * one that imports the library, and the page fetches it when the first chart is drawn
 * (components/Figures.tsx), so no page's first load carries it.
 *
 * It draws and adds nothing: every number here arrived in the figure. Bars are thin,
 * round only at the data end and grow from one baseline. A row's limit or benchmark is
 * a tick on its own row, because the limits differ from row to row, and its value is
 * printed in a column at the right, where no tick and no name can cross it. A line is
 * 2px with its last value at its end. Colours are the page's own (tokens.css): cobalt
 * for what code computed, grey for what it is held against, red beside the words that
 * say why. Nothing moves: a figure is evidence, not a show.
 */

const INK = "var(--ink-2)";
const QUIET = "var(--ink-3)";
const GRID = "var(--line)";
const RULE = "var(--line-strong)";
const AXIS = { fill: QUIET, fontSize: 12, fontFamily: "var(--font-sans)" } as const;
const ROW = 34; // px a bar's row takes: a 14px bar and its air
const VALUES = 66; // px kept at the right of a bar chart for its column of values
const SERIES = ["var(--figure-a)", "var(--figure-b)"]; // the subject, then what it is held against
/** Two line ends nearer than this share of the plot's height would print over each other. */
const APART = 0.1;

/** A row's name at the left of its bar. A long one is cut, and said whole on hover. */
function Name({ x, y, payload }: { x?: number; y?: number; payload?: { value?: string } }) {
  const name = String(payload?.value ?? "");
  const cut = name.length > 30 ? `${name.slice(0, 29)}…` : name;
  return (
    <text x={x} y={y} dy={4} textAnchor="end" fill={INK} fontSize={12.5}>
      <title>{name}</title>
      {cut}
    </text>
  );
}

/** A row's value, in a column at the right of the plot. At the bar's tip it would be
    crossed by the row's own limit, and a negative bar's would land on the row's name. */
function Value({
  y = 0,
  height = 0,
  value,
  unit,
}: {
  y?: number | string;
  height?: number | string;
  value?: unknown;
  unit: string;
}) {
  const plot = usePlotArea();
  const amount = Number(value);
  if (!plot || !Number.isFinite(amount)) return null;
  return (
    <text
      className="fig__value"
      x={plot.x + plot.width + VALUES - 4}
      y={Number(y) + Number(height) / 2}
      dy={4}
      textAnchor="end"
      fill="var(--ink)"
      fontSize={12.5}
      fontWeight={600}
      style={{ fontVariantNumeric: "tabular-nums" }}
    >
      {shown(amount, unit)}
    </text>
  );
}

/** What a row is held against, as a tick across its own bar, with the surface around it
    so it stays legible where it crosses the bar. */
function Tick({ cx, cy }: { cx?: number; cy?: number }) {
  if (cx == null || cy == null || !Number.isFinite(cx) || !Number.isFinite(cy)) return null;
  return (
    <g className="fig__tick">
      <line x1={cx} x2={cx} y1={cy - 11} y2={cy + 11} stroke="var(--surface)" strokeWidth={6} />
      <line x1={cx} x2={cx} y1={cy - 11} y2={cy + 11} stroke="var(--ink)" strokeWidth={2} />
    </g>
  );
}

function Hover({ label, lines }: { label: string; lines: [string, string, string?][] }) {
  return (
    <div className="fig__tip">
      <span className="fig__tip-label">{label}</span>
      {lines.map(([value, name, colour]) => (
        <span key={name} className="fig__tip-row">
          {colour && <i style={{ background: colour }} />}
          {value && <strong>{value}</strong>}
          {name}
        </span>
      ))}
    </div>
  );
}

function BarsPlot({ figure }: { figure: BarsFigure }) {
  const rows = figure.rows;
  const held = rows.some((row) => row.against != null);
  const below = rows.some((row) => row.value < 0 || (row.against ?? 0) < 0);
  const longest = Math.max(...rows.map((row) => Math.min(row.label.length, 30)));
  const margin = { top: figure.line ? 22 : 6, right: VALUES, bottom: 2, left: 4 };
  return (
    <ComposedChart
      className="fig__plot"
      layout="vertical"
      data={rows}
      responsive
      style={{ width: "100%", height: rows.length * ROW + 34 + margin.top }}
      margin={margin}
      barCategoryGap={6}
    >
      <CartesianGrid horizontal={false} stroke={GRID} />
      <XAxis
        type="number"
        tick={AXIS}
        tickFormatter={(value: number) => shown(value, figure.unit)}
        axisLine={false}
        tickLine={false}
      />
      <YAxis
        type="category"
        dataKey="label"
        width={Math.min(230, Math.max(70, longest * 7 + 14))}
        tick={<Name />}
        // The bars grow from zero. Where a value is below zero, zero is inside the plot
        // and is drawn there; otherwise it is this axis.
        axisLine={below ? false : { stroke: RULE }}
        tickLine={false}
        interval={0}
      />
      {below && <ReferenceLine x={0} stroke={RULE} />}
      <Tooltip
        isAnimationActive={false}
        cursor={{ fill: "var(--surface-2)" }}
        content={({ active, payload }) => {
          const row = payload?.[0]?.payload as FigureRow | undefined;
          if (!active || !row) return null;
          const lines: [string, string, string?][] = [
            [shown(row.value, figure.unit), "value", row.marked ? "var(--figure-mark)" : SERIES[0]],
          ];
          if (row.against != null && figure.against)
            lines.push([shown(row.against, figure.unit), figure.against]);
          if (figure.line) lines.push([shown(figure.line.value, figure.unit), figure.line.label]);
          if (row.marked && figure.marked) lines.push(["", figure.marked, "var(--figure-mark)"]);
          return <Hover label={row.label} lines={lines} />;
        }}
      />
      <Bar dataKey="value" barSize={14} radius={[0, 4, 4, 0]} isAnimationActive={false}>
        {rows.map((row) => (
          <Cell key={row.label} fill={row.marked ? "var(--figure-mark)" : SERIES[0]} />
        ))}
        <LabelList dataKey="value" content={<Value unit={figure.unit} />} />
      </Bar>
      {held && (
        <Line
          dataKey="against"
          stroke="none"
          isAnimationActive={false}
          activeDot={false}
          legendType="none"
          dot={({ key, cx, cy }) => <Tick key={key} cx={cx} cy={cy} />}
        />
      )}
      {figure.line && (
        <ReferenceLine
          x={figure.line.value}
          stroke={INK}
          strokeWidth={1.5}
          ifOverflow="extendDomain"
          label={{ value: figure.line.label, position: "top", fill: INK, fontSize: 12 }}
        />
      )}
    </ComposedChart>
  );
}

function LinesPlot({ figure }: { figure: LinesFigure }) {
  const days = dated(figure.dates);
  // A series is keyed by its place, never by its name: a name may hold a dot, which the
  // library would read as a path into the row.
  const points = days.map((day, index) => ({
    day,
    ...Object.fromEntries(figure.series.map((series, n) => [`s${n}`, series.values[index]])),
  }));
  const values = figure.series.flatMap((series) => series.values);
  const [least, most] = [Math.min(...values), Math.max(...values)];
  const last = points.length - 1;
  // The last value is printed at a line's end. Where two lines end close together the
  // two would print over each other, so only the subject's is printed: the other's is
  // in the table and under the pointer.
  const ends = figure.series.map((series) => series.values.at(-1) ?? 0);
  const [first = 0, second = first] = ends;
  const crowded = ends.length > 1 && Math.abs(first - second) < (most - least || 1) * APART;
  return (
    <LineChart
      className="fig__plot"
      data={points}
      responsive
      style={{ width: "100%", height: 230 }}
      margin={{ top: 14, right: 58, bottom: 2, left: 4 }}
    >
      <CartesianGrid vertical={false} stroke={GRID} />
      <XAxis
        dataKey="day"
        tick={AXIS}
        axisLine={{ stroke: RULE }}
        tickLine={false}
        interval="preserveStartEnd"
        minTickGap={28}
      />
      <YAxis
        width="auto"
        tick={AXIS}
        tickFormatter={(value: number) => shown(value, figure.unit)}
        axisLine={false}
        tickLine={false}
      />
      {least < 0 && most > 0 && <ReferenceLine y={0} stroke={RULE} />}
      <Tooltip
        isAnimationActive={false}
        cursor={{ stroke: RULE }}
        content={({ active, payload, label }) => {
          if (!active || !payload?.length) return null;
          return (
            <Hover
              label={String(label ?? "")}
              lines={payload.map((entry, n) => [
                shown(Number(entry.value), figure.unit),
                String(entry.name ?? ""),
                SERIES[n] ?? SERIES[1],
              ])}
            />
          );
        }}
      />
      {figure.series.map((series, n) => {
        const colour = SERIES[n] ?? SERIES[1];
        return (
          <Line
            key={series.name}
            type="linear"
            dataKey={`s${n}`}
            name={series.name}
            stroke={colour}
            strokeWidth={2}
            strokeLinecap="round"
            strokeLinejoin="round"
            isAnimationActive={false}
            dot={{ r: 4, fill: colour, stroke: "var(--surface)", strokeWidth: 2 }}
            activeDot={{ r: 5, fill: colour, stroke: "var(--surface)", strokeWidth: 2 }}
          >
            {(n === 0 || !crowded) && (
              <LabelList
                dataKey={`s${n}`}
                content={({ x, y, value, index }) =>
                  index === last ? (
                    <text
                      x={Number(x) + 9}
                      y={Number(y)}
                      dy={4}
                      fill="var(--ink)"
                      fontSize={12.5}
                      fontWeight={600}
                    >
                      {shown(Number(value), figure.unit)}
                    </text>
                  ) : null
                }
              />
            )}
          </Line>
        );
      })}
    </LineChart>
  );
}

export default function Plot({ figure }: { figure: Figure }) {
  if (figure.kind === "bars") return <BarsPlot figure={figure} />;
  if (figure.kind === "lines") return <LinesPlot figure={figure} />;
  return null;
}
