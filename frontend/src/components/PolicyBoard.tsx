import type { CSSProperties } from "react";

import type { LimitRule, PolicyLimits, TriggerRule } from "../api/types";
import { BarList } from "../charts/BarList";

/** The portfolio risk categories, from the least risk to the most. */
const CATEGORIES = ["Low", "Medium", "High"];

function percent(value: number): string {
  return `${value}%`;
}

function money(amount: number): string {
  if (amount >= 1_000_000) return `$${amount / 1_000_000} million`;
  return amount === 0 ? "any amount" : `$${amount.toLocaleString()}`;
}

/** Limits that several documents state, side by side: one row a document, one column a
    portfolio category. Where two rows differ, the tools apply the strictest (E8). */
function ByCategory({ rules, caption }: { rules: LimitRule[]; caption: string }) {
  const stated = rules.filter((rule) => rule.by_portfolio_category);
  // Low, Medium, High, whatever order a document happens to list them in.
  const categories = [...new Set(stated.flatMap((rule) => Object.keys(rule.by_portfolio_category ?? {})))].sort(
    (a, b) => CATEGORIES.indexOf(a) - CATEGORIES.indexOf(b),
  );
  if (stated.length === 0) return null;
  return (
    <div className="rows__scroll">
      <table className="rows">
        <caption>{caption}</caption>
        <thead>
          <tr>
            <th scope="col">Rule</th>
            <th scope="col">Source</th>
            {categories.map((category) => (
              <th key={category} scope="col" className="figure">
                {category} risk
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {stated.map((rule) => (
            <tr key={`${rule.source}-${rule.rule}`}>
              <th scope="row">{rule.rule}</th>
              <td className="mono">{rule.source}</td>
              {categories.map((category) => (
                <td key={category} className="figure">
                  {rule.by_portfolio_category?.[category] != null ? percent(rule.by_portfolio_category[category]) : "—"}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/**
 * The numbers the deterministic tools apply, each beside the clause it was copied from
 * (config/policy_limits.yaml), and the nine triggers that send a question to a person.
 * Where documents disagree both rows are shown: the tools apply the strictest.
 */
export function PolicyBoard({ limits, triggers }: { limits: PolicyLimits | null; triggers: TriggerRule[] }) {
  const tiers = limits?.risk_tiers?.tiers ?? [];
  const perSector = (limits?.sector ?? []).find((rule) => rule.per_sector);
  const levels = limits?.approval?.levels ?? {};
  const byScore = limits?.approval?.by_risk_score;
  const byAmount = limits?.approval?.by_amount;
  const drawdown = limits?.drawdown;

  return (
    <div className="policy">
      {tiers.length > 0 && (
        <section className="panel" aria-label="Risk tiers">
          <h2>Risk tiers, by risk score</h2>
          {/* One hue, light to dark: the tier is a magnitude. Every band is labelled. */}
          <ol className="tiers">
            {tiers.map((tier, index) => (
              <li
                key={tier.tier}
                className="tiers__band"
                style={{ "--share": tier.max_score - tier.min_score + 1, "--depth": index / Math.max(tiers.length - 1, 1) } as CSSProperties}
              >
                <span className="tiers__name">
                  Tier {tier.tier}: {tier.level}
                </span>
                <span className="tiers__range">
                  {tier.min_score} to {tier.max_score}
                </span>
                <span className="tiers__cap">one position at most {percent(tier.max_position_pct)}</span>
              </li>
            ))}
          </ol>
          {limits?.risk_tiers?.source && <p className="quiet">Source: <span className="mono">{limits.risk_tiers.source}</span></p>}
        </section>
      )}

      {(limits?.single_holding ?? []).length > 0 && (
        <section className="panel" aria-label="Limits on one holding and one sector">
          <h2>Limits, as a share of portfolio value</h2>
          <ByCategory rules={limits?.single_holding ?? []} caption="One holding" />
          <ByCategory rules={limits?.sector ?? []} caption="One sector" />
          <p className="quiet">
            Where two documents state different limits, both are quoted and the strictest applies; the
            question then goes to a person (E8).
          </p>
        </section>
      )}

      <div className="policy__pair">
        {perSector?.per_sector && (
          <section className="panel" aria-label="Sector limits">
            <h2>Sector allocation limits</h2>
            <BarList
              label="Sector allocation limits"
              empty="None."
              bars={Object.entries(perSector.per_sector).map(([sector, value]) => ({
                label: sector,
                value,
                shown: percent(value),
              }))}
            />
            <p className="quiet">Source: <span className="mono">{perSector.source}</span></p>
          </section>
        )}
        {drawdown?.max_drawdown_pct && (
          <section className="panel" aria-label="Drawdown limits">
            <h2>Maximum drawdown</h2>
            <BarList
              label="Maximum drawdown"
              empty="None."
              bars={Object.entries(drawdown.max_drawdown_pct).map(([category, value]) => ({
                label: `${category}-risk portfolio`,
                value,
                shown: percent(value),
              }))}
            />
            {drawdown.source && <p className="quiet">Source: <span className="mono">{drawdown.source}</span></p>}
          </section>
        )}
      </div>

      {Object.keys(levels).length > 0 && (
        <section className="panel" aria-label="Approval">
          <h2>Who must approve</h2>
          <ol className="ladder">
            {Object.entries(levels).map(([level, who]) => (
              <li key={level}>
                <span className="ladder__level">{level}</span>
                {who}
              </li>
            ))}
          </ol>
          <div className="policy__pair">
            {byScore?.bands && (
              <div className="rows__scroll">
                <table className="rows">
                  <caption>
                    By risk score (<span className="mono">{byScore.source}</span>)
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col">Risk score</th>
                      <th scope="col">From</th>
                      <th scope="col" className="figure">
                        Level
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {byScore.bands.map((band, index) => (
                      <tr key={index}>
                        <td>
                          {band.min_score} to {band.max_score}
                        </td>
                        <td>{money(band.min_amount)}</td>
                        <td className="figure">{band.level}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {byAmount?.bands && (
              <div className="rows__scroll">
                <table className="rows">
                  <caption>
                    By amount (<span className="mono">{byAmount.source}</span>)
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col">From</th>
                      <th scope="col" className="figure">
                        Level
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {byAmount.bands.map((band, index) => (
                      <tr key={index}>
                        <td>{money(band.min_amount)}</td>
                        <td className="figure">{band.level}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
          <p className="quiet">
            FRIIS approves nothing: it names the approver. Where the two tables disagree, the higher
            level is required.
          </p>
        </section>
      )}

      <section className="panel" aria-label="Escalation triggers">
        <h2>What sends a question to a person</h2>
        {triggers.length === 0 ? (
          <p className="quiet">The triggers did not load.</p>
        ) : (
          <ul className="triggers">
            {triggers.map((rule, index) => (
              <li key={rule.id} className="rise" style={{ "--i": index } as CSSProperties}>
                <span className="trigger">{rule.id}</span>
                <span className="triggers__when">{rule.when}</span>
                <span className="triggers__to">{rule.goes_to}</span>
                <span className="triggers__source mono">{rule.source}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
