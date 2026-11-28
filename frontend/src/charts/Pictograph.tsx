import type { CSSProperties } from "react";

import type { LadderFigure, ShareFigure } from "../api/types";

/**
 * The two pictographs of an answer (ADR-017), drawn by hand: no chart library has them.
 *
 * `Share` is a row of icons, one for each thing counted, with the counted ones filled:
 * "2 of 5 portfolios breach at least one limit". `Ladder` is a flight of steps with one
 * marked: the approval levels, the risk tiers. Both say in words what they show, so
 * neither depends on its picture or on a colour.
 */

/** More icons than this cannot be counted at a glance: one icon then stands for several. */
const MOST_ICONS = 30;

/** What is counted, as a glyph on a 24-unit square. Anything unnamed is a plain tile. */
const GLYPHS: Record<string, string> = {
  // A briefcase: a fund's holdings.
  portfolios: "M9 6V4.5h6V6h4.5a1.5 1.5 0 0 1 1.5 1.5v11A1.5 1.5 0 0 1 19.5 20h-15A1.5 1.5 0 0 1 3 18.5v-11A1.5 1.5 0 0 1 4.5 6Zm-4 6.5h14v-2H5Z",
  // A coin: one holding.
  holdings: "M12 3.5a8.5 8.5 0 1 1 0 17 8.5 8.5 0 0 1 0-17Zm-1 4v9h2v-9Z",
};
const TILE = "M5.5 4h13A1.5 1.5 0 0 1 20 5.5v13a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 18.5v-13A1.5 1.5 0 0 1 5.5 4Z";

export function Share({ figure }: { figure: ShareFigure }) {
  const each = Math.max(1, Math.ceil(figure.total / MOST_ICONS)); // what one icon stands for
  const icons = Math.ceil(figure.total / each);
  // Something counted is never drawn as nothing, and never as more than there is.
  const least = figure.count > 0 ? 1 : 0;
  const counted = Math.min(icons, Math.max(least, Math.round(figure.count / each)));
  const glyph = GLYPHS[figure.noun] ?? TILE;
  return (
    <div className="picto">
      <div className="picto__icons" aria-hidden="true">
        {Array.from({ length: icons }, (_, index) => (
          <svg
            key={index}
            className={`picto__icon${index < counted ? " picto__icon--counted" : ""}`}
            viewBox="0 0 24 24"
            width="24"
            height="24"
          >
            <path d={glyph} fillRule="evenodd" />
          </svg>
        ))}
      </div>
      <p className="picto__says">
        <strong className="picto__count">{figure.count}</strong> of {figure.total} {figure.noun}{" "}
        {figure.says}.
      </p>
      {each > 1 && <p className="fig__note">Each icon stands for {each}.</p>}
    </div>
  );
}

export function Ladder({ figure }: { figure: LadderFigure }) {
  return (
    <ol className="ladder" role="list" style={{ "--steps": figure.steps.length } as CSSProperties}>
      {figure.steps.map((step, index) => {
        const at = index === figure.at;
        return (
          <li
            key={step.label}
            className={`ladder__step${at ? " ladder__step--at" : ""}`}
            aria-current={at ? "step" : undefined}
            style={{ "--n": index + 1 } as CSSProperties}
          >
            <span className="ladder__tread" aria-hidden="true" />
            <span className="ladder__words">
              <span className="ladder__label">{step.label}</span>
              {step.detail && <span className="ladder__detail">{step.detail}</span>}
              {at && <span className="ladder__says">{figure.says}</span>}
            </span>
          </li>
        );
      })}
    </ol>
  );
}
