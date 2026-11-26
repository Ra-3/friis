"use client";

import { type CSSProperties, useState } from "react";

import type { AgentCard, Configuration } from "../api/types";
import { ROUTE_LABELS } from "../roles";
import { Icon } from "./Icon";

/** The agents that take part in every question, in the order a question meets them.
    The specialists are the plan's own (configuration.graph.stages). */
const ALWAYS = ["A2", "A1", "A8", "A7"];
const TIER_WORDS: Record<AgentCard["model_tier"], string> = {
  router: "Asks GPT-5 Mini for a short, structured reply",
  writer: "Asks GPT-5 Mini to write",
  none: "Code only: never asks the model",
};
/** The routes by a short name, for the row of buttons above the map. */
const ROUTE_SHORT: Record<string, string> = {
  rag: "Documents",
  sql: "Data",
  hybrid: "Documents and data",
  multi_agent: "Full review",
  escalation: "To a person",
};

/** A budget figure beside the largest any agent has, so the eight can be compared. */
function Budget({ label, value, most, unit = "" }: { label: string; value: number; most: number; unit?: string }) {
  return (
    <div className="budget">
      <dt>{label}</dt>
      <dd>
        <span className="budget__value">
          {value.toLocaleString()}
          {unit}
        </span>
        <span className="budget__track" aria-hidden="true">
          <span style={{ width: `${most > 0 ? (value / most) * 100 : 0}%` }} />
        </span>
      </dd>
    </div>
  );
}

/**
 * Who works for whom: the supervisor over its four specialists, with the classifier
 * before it and the two checkers after. Choose an agent to see what it may do and what
 * it may spend; choose a route to see which specialists its plan sends out.
 */
export function AgentMap({ configuration }: { configuration: Configuration }) {
  const { agents, graph, tools, prompts } = configuration;
  // An agent asks the model when the graph calls one of its prompts. A budget for a
  // model call is not enough: A6 has one, and its step runs as code.
  const asking = new Set(prompts.filter((prompt) => prompt.called).map((prompt) => prompt.agent));
  const asks = (card: AgentCard) => asking.has(card.id);
  const byShort = new Map(agents.map((agent) => [agent.short, agent]));
  const specialists = graph.stages.flat();
  const [picked, setPicked] = useState<string>(byShort.has("A1") ? "A1" : (agents[0]?.short ?? ""));
  const [route, setRoute] = useState<string | null>(null);
  const sent = route === null ? null : new Set(graph.routes[route] ?? []);
  const agent = byShort.get(picked) ?? agents[0];
  const most = (key: "max_steps" | "max_llm_calls" | "max_tool_calls" | "max_input_tokens" | "max_output_tokens" | "timeout_s") =>
    Math.max(...agents.map((each) => each[key]), 0);

  /** Whether an agent takes part in the chosen route: the four fixed ones always do. */
  const runs = (short: string) => sent === null || !specialists.includes(short) || sent.has(short);

  function node(short: string, column: number, row: number) {
    const card = byShort.get(short);
    if (!card) return null;
    return (
      <button
        key={short}
        type="button"
        className={`map__node${asks(card) ? " map__node--asks" : ""}${runs(short) ? "" : " map__node--out"}`}
        style={{ gridColumn: column, gridRow: row } as CSSProperties}
        aria-pressed={picked === short}
        aria-label={`${short} ${card.name}`}
        onClick={() => setPicked(short)}
      >
        <span className="map__id">{short}</span>
        <span className="map__name">{card.name}</span>
        {asks(card) && (
          <span className="map__asks" aria-hidden="true">
            <Icon name="spark" size={12} />
          </span>
        )}
      </button>
    );
  }

  // The column each stage starts in: the specialists before it, counted.
  const starts = graph.stages.map((_, index) =>
    graph.stages.slice(0, index).reduce((count, stage) => count + stage.length, 0),
  );
  return (
    <div className="agents">
      <div className="agents__map panel">
        <div className="agents__routes">
          <span className="quiet" id="route-label">
            Show the plan for
          </span>
          <div className="segmented" role="group" aria-labelledby="route-label">
            <button type="button" aria-pressed={route === null} onClick={() => setRoute(null)}>
              Every agent
            </button>
            {Object.keys(graph.routes).map((name) => (
              <button key={name} type="button" aria-pressed={route === name} onClick={() => setRoute(name)}>
                {ROUTE_SHORT[name] ?? name}
              </button>
            ))}
          </div>
        </div>

        <div className="map" role="group" aria-label="Agents">
          {ALWAYS.map((short, index) => node(short, index + 1, 1))}
          {/* The supervisor's four lines down to its specialists. */}
          <svg className="map__spokes" viewBox="0 0 400 44" preserveAspectRatio="none" aria-hidden="true">
            {specialists.map((short, index) => {
              const x = 50 + index * 100;
              return (
                <path
                  key={short}
                  className={`map__spoke${sent?.has(short) ? " map__spoke--on" : ""}${runs(short) ? "" : " map__spoke--out"}`}
                  d={`M150 0 C150 26 ${x} 18 ${x} 44`}
                />
              );
            })}
          </svg>
          {specialists.map((short, index) => node(short, index + 1, 3))}
          {graph.stages.map((stage, index) => (
            <p
              key={index}
              className="map__stage"
              style={{ gridColumn: `${starts[index]! + 1} / span ${stage.length}`, gridRow: 4 } as CSSProperties}
            >
              Stage {index + 1}
              {stage.length > 1 && graph.execution === "parallel" ? ": at the same time" : ""}
            </p>
          ))}
        </div>
        <p className="quiet agents__says">
          {route === null
            ? "The supervisor (A1) plans once and sends out one stage at a time. Every specialist reports back to it."
            : sent && sent.size > 0
              ? `For ${(ROUTE_LABELS[route as keyof typeof ROUTE_LABELS] ?? route).toLowerCase()}, the plan sends out ${[...sent].join(", ")}.`
              : "No specialist is sent out: the question goes to a person as it stands."}
        </p>
      </div>

      {agent && (
        <section className="agents__card panel" aria-label={`${agent.short} ${agent.name}`} key={agent.id}>
          <header className="agents__head">
            <span className="agents__badge">{agent.short}</span>
            <div>
              <h2>{agent.name}</h2>
              <p className="mono quiet">{agent.id}</p>
            </div>
          </header>
          <p className={`chip ${asks(agent) ? "chip--model" : "chip--code"}`}>
            <Icon name={asks(agent) ? "spark" : "code"} size={13} />
            {asks(agent)
              ? TIER_WORDS[agent.model_tier]
              : agent.model_tier === "none"
                ? TIER_WORDS.none
                : "Runs as code: the graph calls none of its prompts"}
          </p>

          <h3>Steps of the graph</h3>
          <p className="agents__chips">
            {agent.steps.length === 0 && <span className="quiet">None.</span>}
            {agent.steps.map((step) => (
              <span key={step} className="chip">
                {step}
              </span>
            ))}
          </p>

          <h3>Tools it may call</h3>
          {agent.tools.length === 0 ? (
            <p className="quiet">None.</p>
          ) : (
            <ul className="agents__tools">
              {agent.tools.map((name) => (
                <li key={name}>
                  <span className="mono">{name}</span>
                  <span className="quiet">{tools.find((tool) => tool.name === name)?.summary}</span>
                </li>
              ))}
            </ul>
          )}

          <h3>Prompts pinned</h3>
          <p className="agents__chips">
            {agent.prompts.length === 0 && <span className="quiet">None: this agent never asks the model.</span>}
            {agent.prompts.map((key) => (
              <span key={key} className="chip chip--model mono">
                {key}
              </span>
            ))}
          </p>

          <h3>What it may spend on one question</h3>
          <dl className="budgets">
            <Budget label="Steps" value={agent.max_steps} most={most("max_steps")} />
            <Budget label="Model calls" value={agent.max_llm_calls} most={most("max_llm_calls")} />
            <Budget label="Tool calls" value={agent.max_tool_calls} most={most("max_tool_calls")} />
            <Budget label="Tokens in" value={agent.max_input_tokens} most={most("max_input_tokens")} />
            <Budget label="Tokens out" value={agent.max_output_tokens} most={most("max_output_tokens")} />
            <Budget label="Time" value={agent.timeout_s} most={most("timeout_s")} unit=" s" />
          </dl>
        </section>
      )}
    </div>
  );
}
