"use client";

import { type CSSProperties, useEffect, useState } from "react";

import { type Api, ApiProblem } from "../api/client";
import type {
  Configuration,
  DataOverview,
  GraphFacts,
  OperationAccess,
  PolicyLimits,
  Role,
  ServiceFacts,
  SloTarget,
  TriggerRule,
} from "../api/types";
import { BarList } from "../charts/BarList";
import { AgentMap } from "../components/AgentMap";
import { ArchitectureDiagram } from "../components/ArchitectureDiagram";
import { Icon, type IconName } from "../components/Icon";
import { DocumentsPanel } from "../components/DocumentsPanel";
import { IngestionPanel } from "../components/IngestionPanel";
import { PolicyBoard } from "../components/PolicyBoard";
import { Tabs, type Tab } from "../components/Tabs";
import { REVIEWERS, ROLES } from "../roles";
import { CountUp, Overlay, useNow } from "../ui/motion";

type TabId =
  | "overview"
  | "agents"
  | "prompts"
  | "policy"
  | "access"
  | "data"
  | "ingestion"
  | "documents";

const SIGN_IN: Record<ServiceFacts["auth_mode"], string> = {
  header: "None: the role is chosen in the page (development)",
  jwt: "FRIIS's own accounts, by email and password",
  auth0: "Auth0",
};

/** The graph's four switches (config/agents.yaml, `graph:`): every setting each can
    take, and what the one in force means. */
const SWITCHES: {
  key: "answer_writer" | "summary_critic" | "execution" | "classify_with_model";
  label: string;
  means: Record<string, string>;
}[] = [
  {
    key: "answer_writer",
    label: "Who writes the answer",
    means: {
      evidence: "Code renders the evidence; no summary",
      hybrid: "Code renders the evidence; GPT-5 Mini adds a checked summary",
      model: "GPT-5 Mini writes it (experiments only)",
    },
  },
  {
    key: "summary_critic",
    label: "Who checks the summary",
    means: { code: "Code alone", model: "Code first, then GPT-5 Mini" },
  },
  {
    key: "execution",
    label: "How specialists run",
    means: { parallel: "A stage's specialists run at the same time", sequential: "One specialist at a time" },
  },
  {
    key: "classify_with_model",
    label: "When the planner asks the model",
    means: {
      always: "On every question an agent sees",
      when_rules_do_not_settle: "Only where no rule settles the route",
    },
  },
];

const GROUPS: Record<string, string> = {
  answer_quality: "Answer quality",
  retrieval: "Retrieval",
  routing: "Routing and classification",
  performance: "Performance and cost",
  safety: "Safety and hand-off",
  determinism: "Repeatability",
};

const ACCESS_WORDS: Record<OperationAccess["access"], string> = {
  anyone: "Anyone",
  every_role: "Any role",
  reviewers: "Reviewers",
  acting_reviewers: "Reviewers who may act",
};

const TABLES: Record<string, string> = {
  portfolios: "Portfolios",
  assets: "Assets",
  portfolio_holdings: "Holdings",
  asset_risk_logs: "Risk logs",
  investment_decisions: "Investment decisions",
  market_indicators: "Market indicators",
  portfolio_returns_monthly: "Monthly returns",
};

function since(started: string, now: number | null): string | null {
  if (now == null) return null;
  const seconds = Math.max(0, Math.round((now - new Date(started).getTime()) / 1000));
  const [h, m, s] = [Math.floor(seconds / 3600), Math.floor((seconds % 3600) / 60), seconds % 60];
  return h > 0 ? `${h} h ${m} min` : m > 0 ? `${m} min ${s} s` : `${s} s`;
}

const OPS: Record<string, string> = { ">=": "at least", "<=": "at most", "==": "exactly", "<": "under", ">": "over" };

/** A target in words: "at least 0.8", or one line for each part of a target that has
    several ("single route at most 3"). */
function targetOf(slo: SloTarget): string[] {
  const op = OPS[slo.op] ?? slo.op;
  if (typeof slo.target === "number") return [`${op} ${slo.target}`];
  return Object.entries(slo.target).map(([name, value]) => `${name.replaceAll("_", " ")}: ${op} ${value}`);
}

/** May this role call the operation? The same three rules the API enforces. */
function may(access: OperationAccess["access"], role: Role | null): boolean {
  if (access === "anyone") return true;
  if (role === null) return false;
  return access === "every_role" || REVIEWERS.has(role);
}

function Fact({ icon, label, value, note }: { icon: IconName; label: string; value: string; note?: string | null }) {
  return (
    <div className="fact">
      <span className="fact__icon" aria-hidden="true">
        <Icon name={icon} size={16} />
      </span>
      <dt>{label}</dt>
      <dd>
        {value}
        {note && <span className="fact__note">{note}</span>}
      </dd>
    </div>
  );
}

function Overview({ service, graph, slos }: { service: ServiceFacts; graph: GraphFacts; slos: SloTarget[] }) {
  const now = useNow();
  const up = since(service.started_at, now);
  const groups = [...new Set(slos.map((slo) => slo.group))];
  const stops = [
    { at: graph.timeout_s.single_route, label: "Single-route target" },
    { at: graph.timeout_s.multi_agent, label: "Full-review target" },
    { at: graph.timeout_s.summary, label: "Summary, in all" },
    { at: graph.timeout_s.hard_stop, label: "Hard stop" },
  ];
  const longest = Math.max(...stops.map((stop) => stop.at), 1);

  return (
    <div className="overview">
      <section className="panel" aria-label="Service">
        <h2>What this process runs on</h2>
        <dl className="factgrid">
          <Fact icon="layers" label="Service" value={`${service.name} ${service.version}`} note={`${service.environment} environment`} />
          <Fact
            icon="clock"
            label="Started"
            value={new Date(service.started_at).toLocaleString()}
            note={up ? `up for ${up}` : null}
          />
          <Fact icon="key" label="Sign-in" value={SIGN_IN[service.auth_mode]} />
          <Fact icon="spark" label="Language model" value={service.llm} note={service.model} />
          <Fact icon="graph" label="Embeddings" value={service.embedding_model} />
          <Fact icon="database" label="Database" value={service.database ?? "None: tickets are kept in memory"} />
          <Fact icon="search" label="Document search" value={service.search_index ?? "Not used"} />
          <Fact
            icon="operations"
            label="Traces go to"
            value={service.tracing}
            note={service.trace_content ? "with question and answer text" : "without question or answer text"}
          />
          <Fact
            icon="external"
            label="External tools"
            value={service.external_tools ? "On: web search and market data" : "Off"}
          />
        </dl>
      </section>

      <section className="panel" aria-label="Graph switches">
        <h2>How the graph is set</h2>
        <ul className="switches">
          {SWITCHES.map((item) => {
            const value = graph[item.key];
            return (
              <li key={item.key} className="switch">
                <p className="switch__label">{item.label}</p>
                {/* Every setting the switch can take; the one in force is lit. */}
                <p className="switch__options" aria-hidden="true">
                  {Object.keys(item.means).map((option) => (
                    <span key={option} className={option === value ? "switch__on" : undefined}>
                      {option.replaceAll("_", " ")}
                    </span>
                  ))}
                </p>
                <p className="switch__means">
                  <span className="visually-hidden">{value.replaceAll("_", " ")}: </span>
                  {item.means[value] ?? value}
                </p>
              </li>
            );
          })}
        </ul>
      </section>

      <section className="panel" aria-label="Budget for one question">
        <h2>What one question may spend</h2>
        <div className="spend">
          <div>
            <p className="spend__value">{graph.max_llm_calls}</p>
            <p className="spend__label">model calls at most</p>
          </div>
          <div>
            <p className="spend__value">${graph.max_cost_usd.toFixed(2)}</p>
            <p className="spend__label">at most</p>
          </div>
          <div>
            <p className="spend__value">{graph.recursion_limit}</p>
            <p className="spend__label">graph steps at most</p>
          </div>
          <div>
            <p className="spend__value">{graph.reflection_retries}</p>
            <p className="spend__label">redraft after a failed check</p>
          </div>
          <div>
            <p className="spend__value">{graph.step_retries_on_error}</p>
            <p className="spend__label">retry of a step that errors</p>
          </div>
        </div>
        <h3>Time, in seconds</h3>
        <ol className="ruler" aria-label="Time limits">
          {stops.map((stop) => (
            <li key={stop.label} style={{ "--at": stop.at / longest } as CSSProperties}>
              <span className="ruler__at">{stop.at} s</span>
              <span className="ruler__label">{stop.label}</span>
            </li>
          ))}
        </ol>
      </section>

      <section className="panel" aria-label="Targets">
        <h2>The targets FRIIS is held to</h2>
        <div className="slos">
          {groups.map((group) => (
            <div key={group} className="slos__group">
              <h3>{GROUPS[group] ?? group.replaceAll("_", " ")}</h3>
              <ul>
                {slos
                  .filter((slo) => slo.group === group)
                  .map((slo) => (
                    <li key={slo.name}>
                      <span>{slo.name}</span>
                      <span className="slos__target">
                        {targetOf(slo).map((line) => (
                          <span key={line}>{line}</span>
                        ))}
                      </span>
                    </li>
                  ))}
              </ul>
            </div>
          ))}
        </div>
        <p className="quiet">
          Ratios run from 0 to 1, latency is in seconds and cost in US dollars a question. The
          Operations screen shows the ones this process can measure live.
        </p>
      </section>
    </div>
  );
}

/** What a prompt is for. The note in its file can run to a page (it keeps the reasons
    for each version), so the card opens on its first sentence. */
function Technique({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  const end = text.indexOf(". ");
  const first = end < 0 ? text : text.slice(0, end + 1);
  return (
    <p className="prompt__technique">
      {open ? text : first}
      {first.length < text.length && (
        <>
          {" "}
          <button type="button" className="link" aria-expanded={open} onClick={() => setOpen(!open)}>
            {open ? "Show less" : "Show the whole note"}
          </button>
        </>
      )}
    </p>
  );
}

/** The agents outside a question's run. An API older than this page lists none: the
 * page reloads when it changes and the API does not, so the page must not need them. */
function uploadAgentsOf(configuration: Configuration): Configuration["upload_agents"] {
  return (configuration as Partial<Configuration>).upload_agents ?? [];
}

/**
 * The agents outside a question's run (ADR-019): the document screener, which works on
 * an uploaded document before anything of it is stored. It has the same card as the
 * eight, and stands apart from their map because no route sends it out.
 */
function UploadAgents({ configuration }: { configuration: Configuration }) {
  return (
    <>
      {uploadAgentsOf(configuration).map((agent) => (
        <section key={agent.id} className="prompt panel screener" aria-label={`${agent.short} ${agent.name}`}>
          <p className="prompt__key">
            <span className="chip">{agent.short}</span>
            <strong>{agent.name}</strong>
          </p>
          <p>
            Outside a question&apos;s run: it works on an uploaded policy document, before anything of it
            is stored. It takes out text that gives its reader an order, masks personal data and keys,
            and measures the document against the ones that ship with FRIIS. Where that measure does
            not settle the subject it asks GPT-5 Mini once, for one of two labels. It rewrites nothing.
          </p>
          <p className="prompt__facts">
            {agent.tools.map((tool) => (
              <span key={tool} className="chip mono">
                {tool}
              </span>
            ))}
          </p>
          <p className="prompt__facts">
            <span className="chip chip--model">
              {agent.max_llm_calls} model call{agent.max_llm_calls === 1 ? "" : "s"} at most
            </span>
            <span className="chip">{agent.max_tool_calls} tool calls at most</span>
            <span className="chip">{agent.max_output_tokens} tokens out at most</span>
            {agent.prompts.map((prompt) => (
              <span key={prompt} className="chip mono">
                {prompt}
              </span>
            ))}
          </p>
        </section>
      ))}
    </>
  );
}

function PromptsAndTools({ configuration }: { configuration: Configuration }) {
  const everyAgent = [...configuration.agents, ...uploadAgentsOf(configuration)];
  const short = new Map(everyAgent.map((agent) => [agent.id, agent.short]));
  return (
    <div className="prompts">
      <section aria-label="Prompts">
        <h2>Prompts pinned</h2>
        <ul className="prompts__list">
          {configuration.prompts.map((prompt, index) => (
            <li
              key={prompt.key}
              className={`prompt panel rise${prompt.called ? "" : " prompt--idle"}`}
              style={{ "--i": Math.min(index, 10) } as CSSProperties}
            >
              <p className="prompt__key">
                <span className="mono">{prompt.key}</span>
                <span className="chip">{short.get(prompt.agent) ?? prompt.agent}</span>
              </p>
              <Technique text={prompt.technique} />
              <p className={`prompt__called${prompt.called ? "" : " quiet"}`}>
                <Icon name={prompt.called ? "bolt" : "pause"} size={14} />
                {prompt.called ?? "Not called by the graph: the step runs as code"}
              </p>
              <p className="prompt__facts">
                <span className="chip chip--model">{prompt.model_tier} tier</span>
                <span className="chip">{prompt.max_output_tokens} tokens out at most</span>
                <span className="chip">
                  {prompt.examples === 0 ? "No worked example" : `${prompt.examples} worked example${prompt.examples === 1 ? "" : "s"}`}
                </span>
                <span className="chip">{prompt.strict_schema ? "Reply held to a JSON Schema" : "Reply parsed as JSON"}</span>
              </p>
              <p className="prompt__variables">
                <span className="quiet">Filled with</span>
                {prompt.variables.map((variable) => (
                  <span key={variable} className="mono">
                    {variable}
                  </span>
                ))}
              </p>
            </li>
          ))}
        </ul>
        <p className="quiet">A prompt&apos;s text is in the repository (src/friis/prompts), never sent to this page.</p>
      </section>

      <section className="panel" aria-label="Tools">
        <h2>Tools registered</h2>
        <div className="rows__scroll">
          <table className="rows">
            <thead>
              <tr>
                <th scope="col">Tool</th>
                <th scope="col">What it returns</th>
                <th scope="col">May be called by</th>
              </tr>
            </thead>
            <tbody>
              {configuration.tools.map((tool) => (
                <tr key={tool.name}>
                  <th scope="row" className="mono">
                    {tool.name}
                  </th>
                  <td>{tool.summary}</td>
                  <td>
                    {tool.used_by.length === 0
                      ? "No agent"
                      : tool.used_by.map((agent) => (
                          <span key={agent} className="chip chip--code">
                            {agent}
                          </span>
                        ))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}

type AccessFilter = "all" | OperationAccess["access"];

function Access({ configuration }: { configuration: Configuration }) {
  const [filter, setFilter] = useState<AccessFilter>("all");
  const [words, setWords] = useState("");
  const operations = configuration.operations;
  const asked = words.trim().toLowerCase();
  const shown = operations.filter(
    (operation) =>
      (filter === "all" || operation.access === filter) &&
      (!asked || `${operation.method} ${operation.path} ${operation.summary}`.toLowerCase().includes(asked)),
  );
  const count = (access: AccessFilter) =>
    access === "all" ? operations.length : operations.filter((operation) => operation.access === access).length;
  const columns: { role: Role | null; label: string }[] = [
    { role: null, label: "No role" },
    ...configuration.roles.map((card) => ({
      role: card.role,
      label: ROLES.find((role) => role.value === card.role)?.label ?? card.role,
    })),
  ];

  return (
    <section className="panel access" aria-label="Access">
      <h2>Who may call what</h2>
      <p className="quiet">
        Read from each operation&apos;s own checks, so this table cannot differ from what the API
        enforces. Reviewers are{" "}
        {configuration.roles
          .filter((card) => card.reviewer)
          .map((card) => ROLES.find((role) => role.value === card.role)?.label.toLowerCase() ?? card.role)
          .join(", ")}
        .
      </p>
      <div className="access__tools">
        <div className="segmented" role="group" aria-label="Operations shown">
          {(["all", "anyone", "every_role", "reviewers", "acting_reviewers"] as AccessFilter[]).map((item) => (
            <button key={item} type="button" aria-pressed={filter === item} onClick={() => setFilter(item)}>
              {item === "all" ? "All" : ACCESS_WORDS[item]} <span className="tabs__count">{count(item)}</span>
            </button>
          ))}
        </div>
        <label htmlFor="operation-search" className="visually-hidden">
          Search operations
        </label>
        <div className="field">
          <Icon name="search" size={16} />
          <input
            id="operation-search"
            type="search"
            placeholder="Search by path or purpose"
            value={words}
            onChange={(change) => setWords(change.target.value)}
          />
        </div>
      </div>
      {shown.length === 0 ? (
        <p className="quiet">No operation matches.</p>
      ) : (
        <div className="rows__scroll">
          <table className="rows matrix">
            <thead>
              <tr>
                <th scope="col">Operation</th>
                {columns.map((column) => (
                  <th key={column.label} scope="col" className="matrix__role">
                    {column.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {shown.map((operation) => (
                <tr key={`${operation.method} ${operation.path}`}>
                  <th scope="row">
                    <span className="matrix__operation">
                      <span className={`method method--${operation.method.toLowerCase()}`}>{operation.method}</span>
                      <span className="mono">{operation.path}</span>
                      <span className="matrix__what">{operation.summary}</span>
                    </span>
                  </th>
                  {columns.map((column) => {
                    const allowed = may(operation.access, column.role);
                    return (
                      <td key={column.label} className={`matrix__cell matrix__cell--${allowed ? "yes" : "no"}`}>
                        <Icon name={allowed ? "check" : "minus"} size={15} />
                        <span className="visually-hidden">{allowed ? "May call" : "Refused"}</span>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function Data({ data, onRefresh }: { data: DataOverview | null; onRefresh: () => void }) {
  if (!data) return <p className="quiet">Counting what the database holds…</p>;
  if (data.database === null) {
    return (
      <div className="empty">
        <Icon name="database" size={28} />
        <p>No database: this process keeps its tickets in memory, so there is nothing to count.</p>
      </div>
    );
  }
  const whole = (value: number) => Math.round(value).toLocaleString();
  const pending = data.migrations ? data.migrations.on_disk - data.migrations.applied : 0;
  return (
    <div className="data">
      <section className="panel data__base" aria-label="Database">
        <header className="data__head">
          <h2>Database</h2>
          <button type="button" className="button button--plain" onClick={onRefresh}>
            <Icon name="refresh" size={16} />
            Count again
          </button>
        </header>
        <dl className="facts">
          <div>
            <dt>In use</dt>
            <dd>{data.database}</dd>
          </div>
          {data.migrations && (
            <div>
              <dt>Migrations</dt>
              <dd>
                <span className={`dot dot--${pending === 0 ? "ok" : "bad"}`} aria-hidden="true" />
                {data.migrations.applied} applied of {data.migrations.on_disk} on disk
              </dd>
            </div>
          )}
          <div>
            <dt>Finance dataset</dt>
            <dd>
              {data.dataset
                ? `${data.dataset.version}, loaded ${new Date(data.dataset.loaded_at).toLocaleDateString()}`
                : "Not loaded"}
            </dd>
          </div>
        </dl>
      </section>

      <section className="tiles data__counts" aria-label="Counts">
        {[
          { label: "Policy chunks", value: data.corpus?.chunks ?? 0, note: `${data.corpus?.documents.length ?? 0} documents` },
          { label: "Tickets", value: Object.values(data.tickets).reduce((sum, n) => sum + n, 0), note: Object.entries(data.tickets).map(([status, n]) => `${n} ${status}`).join(", ") || "none yet" },
          { label: "Audit rows", value: data.audit_rows, note: "append-only" },
          { label: "Conversation turns", value: data.conversations.turns, note: `${data.conversations.threads} conversation${data.conversations.threads === 1 ? "" : "s"}` },
          { label: "Accounts", value: data.users, note: "FRIIS's own; Auth0 keeps its own" },
        ].map((tile, index) => (
          <div key={tile.label} className="tile rise" style={{ "--i": index } as CSSProperties}>
            <p className="tile__label">{tile.label}</p>
            <p className="tile__value">
              <CountUp value={tile.value} format={whole} />
            </p>
            <p className="tile__detail">{tile.note}</p>
          </div>
        ))}
      </section>

      <div className="policy__pair">
        <section className="panel" aria-label="Corpus">
          <h2>Policy corpus, in chunks</h2>
          <BarList
            label="Chunks by document"
            empty="No document has been ingested."
            bars={(data.corpus?.documents ?? []).map((document) => ({
              label: document.doc_id,
              value: document.chunks,
              note: `${document.sections} sections`,
            }))}
          />
          {data.corpus?.version && (
            <p className="quiet">
              Version <span className="mono">{data.corpus.version}</span>: a hash of the PDFs the chunks were cut from.
            </p>
          )}
        </section>
        <section className="panel" aria-label="Reference data">
          <h2>Reference data, in rows</h2>
          <BarList
            label="Rows by table"
            empty="The finance dataset is not loaded."
            bars={Object.entries(data.tables).map(([table, rows]) => ({
              label: TABLES[table] ?? table,
              value: rows,
              shown: rows.toLocaleString(),
            }))}
          />
        </section>
      </div>
    </div>
  );
}

/**
 * How FRIIS is configured, for reviewers: its agents and what each may spend, the
 * prompts and tools, the policy numbers, who may call what, and what the database
 * holds. Read-only: the configuration is files, changed by a commit and a restart.
 */
export function AdminView({
  api,
  role,
  protectedView = false,
}: {
  api: Api;
  role: Role;
  /** A visitor's login: the ingestion may be previewed and not run. */
  protectedView?: boolean;
}) {
  const reviewer = REVIEWERS.has(role);
  const [configuration, setConfiguration] = useState<Configuration | null>(null);
  const [data, setData] = useState<DataOverview | null>(null);
  const [limits, setLimits] = useState<PolicyLimits | null>(null);
  const [triggers, setTriggers] = useState<TriggerRule[]>([]);
  const [problem, setProblem] = useState<ApiProblem | null>(null);
  const [tab, setTab] = useState<TabId>("overview");
  const [again, setAgain] = useState(0);
  const [architecture, setArchitecture] = useState(false); // the diagram, over the page

  useEffect(() => {
    if (!architecture) return;
    const close = (event: KeyboardEvent) => {
      if (event.key === "Escape") setArchitecture(false);
    };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [architecture]);

  useEffect(() => {
    if (!reviewer) return;
    let current = true;
    api.adminConfiguration(role).then(
      (found) => {
        if (!current) return;
        setConfiguration(found);
        setProblem(null);
      },
      (caught: unknown) => {
        if (!current) return;
        setProblem(caught instanceof ApiProblem ? caught : new ApiProblem("The configuration did not load", null));
      },
    );
    // The policy numbers are open to every caller; the page is no worse without them.
    api.policyLimits().then((found) => current && setLimits(found), () => undefined);
    api.triggers().then((found) => current && setTriggers(found), () => undefined);
    return () => {
      current = false;
    };
  }, [api, role, reviewer]);

  useEffect(() => {
    if (!reviewer) return;
    let current = true;
    api.adminData(role).then(
      (found) => current && setData(found),
      () => undefined, // the Data tab says it is still counting
    );
    return () => {
      current = false;
    };
  }, [api, role, reviewer, again]);

  if (!reviewer) {
    return (
      <div className="view">
        <header className="view__head">
          <div>
            <h1>Admin</h1>
            <p className="lede">
              Only a risk manager, a compliance officer or the chief investment officer can see how
              FRIIS is configured. You are asking as a{" "}
              {ROLES.find((r) => r.value === role)?.label.toLowerCase() ?? role}; the API refuses it too.
            </p>
          </div>
        </header>
      </div>
    );
  }

  const tabs: Tab<TabId>[] = [
    { id: "overview", label: "Overview" },
    {
      id: "agents",
      label: "Agents",
      // The eight of a question, and the one that screens an upload.
      count: configuration ? configuration.agents.length + uploadAgentsOf(configuration).length : undefined,
    },
    { id: "prompts", label: "Prompts and tools", count: configuration ? configuration.prompts.length + configuration.tools.length : undefined },
    { id: "policy", label: "Policy" },
    { id: "access", label: "Access", count: configuration?.operations.length },
    { id: "data", label: "Data" },
    { id: "ingestion", label: "Ingestion" },
    { id: "documents", label: "Documents" },
  ];

  return (
    <div className="view view--wide">
      <header className="view__head">
        <div>
          <h1>Admin</h1>
          <p className="lede">
            How FRIIS is configured, read from what this process runs on. The configuration is
            files, changed by a commit and a restart. Two things can be done from this page: reading
            the policy documents again, under Ingestion, and sharing or removing an uploaded
            document, under Documents.
          </p>
        </div>
        <span className="chip chip--quiet">
          <Icon name="lock" size={13} />
          {tab === "ingestion"
            ? "A run writes; a preview does not"
            : tab === "documents"
              ? "Sharing and removing write; reading does not"
              : "Read-only"}
        </span>
      </header>

      {problem && (
        <div className="problem" role="alert">
          <strong>{problem.title}.</strong> {problem.detail}
        </div>
      )}
      {!configuration && !problem && (
        <div className="overview" aria-busy="true">
          <span className="visually-hidden">Loading the configuration…</span>
          <span className="skeleton skeleton--block" />
          <span className="skeleton skeleton--block" />
        </div>
      )}

      {configuration && (
        <Tabs tabs={tabs} active={tab} onChange={setTab} label="Configuration">
          {tab === "overview" && (
            <Overview service={configuration.service} graph={configuration.graph} slos={configuration.slos} />
          )}
          {tab === "agents" && (
            <>
              <div className="admin__bar">
                <p className="quiet">The agents and who sends whom. For the layers around them:</p>
                <button type="button" className="button button--plain" onClick={() => setArchitecture(true)}>
                  <Icon name="layers" size={16} />
                  Architecture diagram
                </button>
              </div>
              <AgentMap configuration={configuration} />
              <UploadAgents configuration={configuration} />
            </>
          )}
          {tab === "prompts" && <PromptsAndTools configuration={configuration} />}
          {tab === "policy" && <PolicyBoard limits={limits} triggers={triggers} />}
          {tab === "access" && <Access configuration={configuration} />}
          {tab === "data" && <Data data={data} onRefresh={() => setAgain((n) => n + 1)} />}
          {tab === "ingestion" && <IngestionPanel api={api} role={role} protectedView={protectedView} />}
          {/* What every question searches, and the uploads that wait for a reviewer (ADR-018). */}
          {tab === "documents" && <DocumentsPanel api={api} role={role} />}
        </Tabs>
      )}

      {architecture && (
        <Overlay>
          <button
            type="button"
            className="scrim"
            aria-label="Close the architecture diagram"
            onClick={() => setArchitecture(false)}
          />
          <div className="dialog" role="dialog" aria-modal="true" aria-label="Architecture">
            <header className="dialog__head">
              <h2>FRIIS, from the browser to the database</h2>
              <button type="button" className="button button--plain" onClick={() => setArchitecture(false)}>
                Close
              </button>
            </header>
            <ArchitectureDiagram
              figures={{
                operations: configuration?.operations.length ?? 0,
                modelCalls: configuration?.graph.max_llm_calls ?? 0,
                costUsd: configuration?.graph.max_cost_usd ?? 0,
                hardStopS: configuration?.graph.timeout_s.hard_stop ?? 0,
                chunks: data?.corpus?.chunks ?? null,
              }}
            />
          </div>
        </Overlay>
      )}
    </div>
  );
}
