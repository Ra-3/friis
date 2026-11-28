"use client";

import { lazy, Suspense } from "react";

import type { BarsFigure, Figure, LinesFigure } from "../api/types";
import { Ladder, Share } from "../charts/Pictograph";
import { dated, said, shown } from "../figures";
import { Icon } from "./Icon";

/**
 * The figures of an answer (ADR-017): its numbers, drawn. Code built each one from the
 * rows the question read, beside the finding it illustrates; the model supplied nothing.
 *
 * Bars and lines are drawn by Recharts, which is fetched when the first chart is drawn
 * and never with the page. The two pictographs are FRIIS's own. Around every drawing the
 * page says the same thing in words: a title, a key, the values as a table, what was
 * left out and where the numbers are from. So no figure depends on a colour, on a
 * pointer or on the library having arrived.
 */
const Plot = lazy(() => import("../charts/Plot"));

function capital(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** "a", "a and b", "a, b and c". */
function listed(names: string[]): string {
  if (names.length < 2) return names.join("");
  return `${names.slice(0, -1).join(", ")} and ${names.at(-1)}`;
}

/** What each mark of a bar chart is, in words. */
function BarsKey({ figure }: { figure: BarsFigure }) {
  const marked = figure.marked && figure.rows.some((row) => row.marked);
  return (
    <ul className="fig__key" role="list" aria-label="Key">
      <li>
        <span className="key key--bar" aria-hidden="true" />
        Value
      </li>
      {figure.against && (
        <li>
          <span className="key key--tick" aria-hidden="true" />
          {capital(figure.against)}
        </li>
      )}
      {figure.line && (
        <li>
          <span className="key key--rule" aria-hidden="true" />
          {capital(figure.line.label)}
        </li>
      )}
      {marked && (
        <li>
          <span className="key key--bar key--marked" aria-hidden="true" />
          {capital(figure.marked ?? "")}
        </li>
      )}
    </ul>
  );
}

function BarsTable({ figure }: { figure: BarsFigure }) {
  return (
    <table className="fig__table">
      <thead>
        <tr>
          <th scope="col">Name</th>
          <th scope="col" className="figure">
            Value
          </th>
          {figure.against && (
            <th scope="col" className="figure">
              {capital(figure.against)}
            </th>
          )}
          <td />
        </tr>
      </thead>
      <tbody>
        {figure.rows.map((row) => (
          <tr key={row.label}>
            <th scope="row">{row.label}</th>
            <td className="figure">{shown(row.value, figure.unit)}</td>
            {figure.against && (
              <td className="figure">{row.against != null && shown(row.against, figure.unit)}</td>
            )}
            <td>{row.marked && figure.marked && capital(figure.marked)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function LinesKey({ figure }: { figure: LinesFigure }) {
  return (
    <ul className="fig__key" role="list" aria-label="Key">
      {figure.series.map((series, index) => (
        <li key={series.name}>
          <span className={`key key--line key--series-${index}`} aria-hidden="true" />
          {series.name}
        </li>
      ))}
    </ul>
  );
}

function LinesTable({ figure }: { figure: LinesFigure }) {
  const days = dated(figure.dates);
  return (
    <table className="fig__table">
      <thead>
        <tr>
          <th scope="col">Date</th>
          {figure.series.map((series) => (
            <th key={series.name} scope="col" className="figure">
              {series.name}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {days.map((day, index) => (
          <tr key={`${day}-${index}`}>
            <th scope="row">{day}</th>
            {figure.series.map((series) => (
              <td key={series.name} className="figure">
                {series.values[index] != null && shown(series.values[index], figure.unit)}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function FigureCard({ figure }: { figure: Figure }) {
  const chart = figure.kind === "bars" || figure.kind === "lines";
  return (
    <figure className={`fig fig--${figure.kind}`} aria-label={figure.title}>
      <figcaption className="fig__title">{figure.title}</figcaption>
      {figure.kind === "bars" && <BarsKey figure={figure} />}
      {/* One line is named by the title; two need a key. */}
      {figure.kind === "lines" && figure.series.length > 1 && <LinesKey figure={figure} />}
      {chart && (
        <>
          <p className="visually-hidden">{said(figure)}</p>
          <Suspense fallback={<div className="fig__wait" aria-hidden="true" />}>
            <Plot figure={figure} />
          </Suspense>
        </>
      )}
      {figure.kind === "share" && <Share figure={figure} />}
      {figure.kind === "ladder" && <Ladder figure={figure} />}
      {chart && figure.note && <p className="fig__note">{figure.note}</p>}
      {chart && (
        <details className="fig__values">
          <summary>Values</summary>
          {figure.kind === "bars" ? <BarsTable figure={figure} /> : <LinesTable figure={figure} />}
        </details>
      )}
      <p className="fig__from">From {listed(figure.sources)}</p>
    </figure>
  );
}

export function Figures({ figures }: { figures: Figure[] }) {
  if (figures.length === 0) return null;
  return (
    <section className="figures" aria-label="Figures">
      <h3 className="evidence__title">Figures</h3>
      <p className="figures__by">
        <Icon name="code" size={14} />
        Drawn by code from the rows this answer rests on. GPT-5 Mini supplied no number here.
      </p>
      <div className="figures__grid">
        {figures.map((figure) => (
          <FigureCard key={`${figure.kind}-${figure.title}`} figure={figure} />
        ))}
      </div>
    </section>
  );
}
