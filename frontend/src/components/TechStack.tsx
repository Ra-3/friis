"use client";

import { Fragment } from "react";

import type { Run } from "./LiveFlow";

/**
 * The tech stack: what FRIIS is built from, and how the parts are joined. Four lists:
 * the libraries and packages layer by layer, how Python wires one question from the
 * server to the trace, where RAG comes in, and the agentic design patterns.
 *
 * Like the pictures beside it, it is read against the newest question: a row is marked
 * "this question" only when a step of that question used the thing. A thing that works
 * at another time says when (at start, at ingestion, in evaluation), and is never marked.
 *
 * Every package named here is one the project declares, and every file named exists:
 * TechStack.test.tsx holds both to pyproject.toml, package.json and the repository. No
 * version and no count is written here; they would be wrong the day one moved.
 */

/** The steps of a question that use a thing, or a reading of the run where a step having
    run is not enough. "*" is any request that has steps. */
type Used = string[] | ((run: Run) => boolean);

interface Told {
  /** What it does in FRIIS, in a sentence. */
  does: string;
  /** The file of the repository where it is wired in. */
  where: string;
  /** When it works, where that is no step of a question. */
  when?: string;
  used?: Used;
  /** It is GPT-5 Mini's own work: violet, as everywhere else. */
  model?: boolean;
}

export interface Part extends Told {
  name: string;
  /** The packages this row stands for, as PyPI or npm names them. */
  packages?: string[];
  from: "python" | "npm" | "other";
}

export interface Call extends Told {
  /** The call, as the code writes it. */
  call: string;
}

export interface Pattern extends Told {
  name: string;
  /** Whether FRIIS uses the pattern at all. */
  inUse: boolean;
  /** What this question did with it: the stages, the triggers, the grade. */
  says?: (run: Run) => string | null;
}

interface Stage {
  name: string;
  used?: Used;
}

const anyTool = (run: Run) => run.trace.steps.some((step) => step.name.startsWith("tool."));
const searched = (run: Run) => run.ran("graph.retrieve").length > 0;
const inAstra = (run: Run) => run.ran("vector.search").some((step) => step.decided["service"] === "astra-db");
const inMemory = (run: Run) => run.ran("vector.search").some((step) => step.decided["service"] !== "astra-db");
const rewrote = (run: Run) => run.ran("tool.hybrid_search").some((step) => step.decided["detail"] === "rewrite");

export const STACK: { layer: string; parts: Part[] }[] = [
  {
    layer: "Web client",
    parts: [
      {
        name: "Next.js, React",
        packages: ["next", "react", "react-dom"],
        from: "npm",
        does: "Every screen, built as static files: no Node.js runs in production",
        where: "frontend/next.config.ts",
        when: "in the page",
      },
      {
        name: "auth0-spa-js",
        packages: ["@auth0/auth0-spa-js"],
        from: "npm",
        does: "The browser's login at Auth0, with PKCE: the page holds no secret",
        where: "frontend/src/auth.ts",
        when: "at login",
      },
      {
        name: "motion",
        packages: ["motion"],
        from: "npm",
        does: "Movement, loaded after the page is shown, and switched off for a device that asks for less",
        where: "frontend/src/ui/motion.tsx",
        when: "in the page",
      },
      {
        name: "Recharts",
        packages: ["recharts"],
        from: "npm",
        does: "The bars and lines of an answer's figures, fetched when the first chart is drawn; code supplies every number, and the pictographs are FRIIS's own",
        where: "frontend/src/charts/Plot.tsx",
        when: "when an answer has a figure",
      },
      {
        name: "Fontsource",
        packages: [
          "@fontsource-variable/bricolage-grotesque",
          "@fontsource/ibm-plex-sans",
          "@fontsource/ibm-plex-serif",
          "@fontsource/ibm-plex-mono",
        ],
        from: "npm",
        does: "The type faces, served by the site itself: no request to a font service",
        where: "frontend/src/app/layout.tsx",
        when: "in the page",
      },
      {
        name: "openapi-typescript",
        packages: ["openapi-typescript"],
        from: "npm",
        does: "The page's types, generated from the API's own contract",
        where: "frontend/src/api/schema.ts",
        when: "at build",
      },
      {
        name: "TypeScript, Vitest, ESLint",
        packages: ["typescript", "vitest", "eslint", "@testing-library/react", "jsdom"],
        from: "npm",
        does: "The page's gates: types, tests against the contract's own examples, lint",
        where: "frontend/package.json",
        when: "at build",
      },
    ],
  },
  {
    layer: "Serving and API",
    parts: [
      {
        name: "nginx",
        from: "other",
        does: "One address: serves the pages, passes the API's paths on, limits the calls that ask the model",
        where: "deploy/single/nginx.conf.template",
        when: "in the image",
      },
      {
        name: "Uvicorn",
        packages: ["uvicorn"],
        from: "python",
        does: "The ASGI server that runs the app",
        where: "src/friis/api/main.py",
        used: ["*"],
      },
      {
        name: "FastAPI",
        packages: ["fastapi"],
        from: "python",
        does: "Routes, dependencies, one error shape, and the answer as a stream of events",
        where: "src/friis/api/app.py",
        used: ["*"],
      },
      {
        name: "Pydantic",
        packages: ["pydantic", "pydantic-settings"],
        from: "python",
        does: "Every request and response as a schema, which is the reviewed contract; settings read from the environment",
        where: "src/friis/schemas.py",
        used: ["*"],
      },
      {
        name: "PyJWT",
        packages: ["pyjwt"],
        from: "python",
        does: "Fetches Auth0's public keys and checks a login token against them: signature, issuer, audience, one role",
        where: "src/friis/auth/auth0.py",
        when: "with login on",
      },
      {
        name: "PyYAML",
        packages: ["pyyaml"],
        from: "python",
        does: "Reads the agents' budgets and tools, the policy limits and the prompts",
        where: "config/agents.yaml",
        when: "at start",
      },
    ],
  },
  {
    layer: "Orchestration",
    parts: [
      {
        name: "LangGraph",
        packages: ["langgraph"],
        from: "python",
        does: "The graph: a node for each agent, a hub and its spokes, a stage in one super-step, a limit on steps",
        where: "src/friis/orchestration/graph.py",
        used: ["graph.guard"],
      },
      {
        name: "LangChain core",
        packages: ["langchain-core"],
        from: "python",
        does: "LCEL in one place, the evaluation's judge. A question's own path does not use it",
        where: "src/friis/evaluation/judge.py",
        when: "in evaluation",
      },
    ],
  },
  {
    layer: "Model",
    parts: [
      {
        name: "HTTPX",
        packages: ["httpx"],
        from: "python",
        does: "The one HTTP client: the model and the embeddings, Yahoo Finance, Tavily. No vendor's SDK stands between",
        where: "src/friis/llm/client.py",
        used: ["llm.complete", "embedding.batch", "tool.web_search", "tool.benchmark_returns"],
      },
      {
        name: "Azure OpenAI",
        from: "other",
        does: "GPT-5 Mini plans, rewrites a weak search, writes and checks the summary; text-embedding-3-small embeds each chunk and each question",
        where: "src/friis/llm/endpoint.py",
        used: ["llm.complete", "embedding.batch"],
        model: true,
      },
    ],
  },
  {
    layer: "Retrieval",
    parts: [
      {
        name: "pdfplumber",
        packages: ["pdfplumber"],
        from: "python",
        does: "Reads the policy PDFs: text, tables, and the fonts that draw a sign",
        where: "src/friis/retrieval/ingest.py",
        when: "at ingestion",
      },
      {
        name: "astrapy",
        packages: ["astrapy"],
        from: "python",
        does: "Astra DB's Data API: a vector for each chunk, searched once for a question",
        where: "src/friis/retrieval/vector_store.py",
        used: inAstra,
      },
      {
        name: "NumPy",
        packages: ["numpy"],
        from: "python",
        does: "The vector store in memory, when Astra DB is not set: tests and offline runs",
        where: "src/friis/retrieval/vector_store.py",
        used: inMemory,
      },
    ],
  },
  {
    layer: "Data",
    parts: [
      {
        name: "psycopg",
        packages: ["psycopg", "psycopg-pool"],
        from: "python",
        does: "PostgreSQL on Neon: the chunks' text and keyword index, the portfolio data, tickets, the audit log, conversation turns. One statement for each round trip",
        where: "src/friis/db/pool.py",
        used: ["keyword.search", "tool.sql_query", "tool.asset_names", "tool.own_portfolios", "graph.escalate"],
      },
    ],
  },
  {
    layer: "Tools and MCP",
    parts: [
      {
        name: "The tool registry",
        from: "other",
        does: "FRIIS's own: the tools an agent may be given. Each specialist gets two or three, and every call is guarded",
        where: "src/friis/tools/__init__.py",
        used: anyTool,
      },
      {
        name: "MCP",
        packages: ["mcp"],
        from: "python",
        does: "The same read-only tools served over MCP to other clients. The agents call the registry inside the process, not this server",
        where: "src/friis/mcp_server.py",
        when: "for other clients",
      },
      {
        name: "ddgs",
        packages: ["ddgs"],
        from: "python",
        does: "DuckDuckGo web search when no Tavily or Serper key is set. External tools are off unless switched on",
        where: "src/friis/tools/web_search.py",
        used: ["tool.web_search"],
      },
      {
        name: ".mcp.json",
        from: "other",
        does: "MCP servers of a coding session: Neon, Playwright, Yahoo Finance, Tavily, Langfuse, Astra DB, Auth0, Azure. Tools for whoever works on FRIIS; no agent calls one",
        where: ".mcp.json",
        when: "for developers",
      },
    ],
  },
  {
    layer: "Observability",
    parts: [
      {
        name: "Langfuse",
        packages: ["langfuse"],
        from: "python",
        does: "Every step mirrored to a trace; the prompts, skills, score definitions and code evaluators kept there",
        where: "src/friis/observability/langfuse_trace.py",
        used: (run) => Boolean(run.trace.langfuse_url),
      },
      {
        name: "prometheus-client",
        packages: ["prometheus-client"],
        from: "python",
        does: "Counters and timings at /metrics",
        where: "src/friis/observability/metrics.py",
        used: ["*"],
      },
    ],
  },
  {
    layer: "Quality and delivery",
    parts: [
      {
        name: "pytest, Hypothesis, Schemathesis",
        packages: ["pytest", "pytest-cov", "pytest-xdist", "pytest-randomly", "pytest-timeout", "hypothesis", "schemathesis", "mutmut"],
        from: "python",
        does: "Tests with recorded model replies, properties, the contract fuzzed, mutants",
        where: "pyproject.toml",
        when: "in CI",
      },
      {
        name: "Ruff, mypy",
        packages: ["ruff", "mypy"],
        from: "python",
        does: "Format, lint and types",
        where: "Makefile",
        when: "in CI",
      },
      {
        name: "Bandit, pip-audit",
        packages: ["bandit", "pip-audit"],
        from: "python",
        does: "Static analysis, and known vulnerabilities in every dependency; Semgrep and npm audit run beside them",
        where: "Makefile",
        when: "in CI",
      },
      {
        name: "uv, Docker",
        from: "other",
        does: "One lock file, and one image for every host: nginx and the API behind one address",
        where: "deploy/single/Dockerfile",
        when: "at build",
      },
    ],
  },
];

/** One question, call by call: how Python joins the parts. */
export const WIRING: Call[] = [
  {
    call: "uvicorn friis.api.main:app → create_app()",
    does: "Builds the app once: settings, the connection pool, the retriever, the tracer and the compiled graph",
    where: "src/friis/api/app.py",
    when: "at start",
  },
  {
    call: "RequestContextMiddleware",
    does: "Gives the request its ID, opens its root span, times and counts it",
    where: "src/friis/api/middleware.py",
    used: ["*"],
  },
  {
    call: "Depends(…)",
    does: "Hands a route what it needs: the caller's role from the token or the header, the service, the stores",
    where: "src/friis/api/deps.py",
    used: ["*"],
  },
  {
    call: "QueryService.events() → graph.astream()",
    does: "One bounded run: a limit on steps, a budget of model calls and of time, and a failure becomes a handover",
    where: "src/friis/services/query_service.py",
    used: ["graph.guard"],
  },
  {
    call: "build_graph(deps): StateGraph, add_node",
    does: "Each node is a function of the shared state: guard, classify, supervise, the specialists, draft, verify, triggers, summarise, critique",
    where: "src/friis/orchestration/graph.py",
    used: ["graph.guard"],
  },
  {
    call: "LLMClient.complete()",
    does: "The one way to the model: the pinned prompt version, a cap on output tokens, a timeout, the cost",
    where: "src/friis/llm/client.py",
    used: ["llm.complete"],
    model: true,
  },
  {
    call: "call_tool(name, fn)",
    does: "Every tool call guarded: a timeout, bounded retries, its own step in the trace",
    where: "src/friis/tools/guarded.py",
    used: anyTool,
  },
  {
    call: "tracer.span() → observers",
    does: "Each step is a span on FRIIS's own tracer; the log, the metrics and Langfuse observe it, so no agent names a vendor",
    where: "src/friis/observability/tracing.py",
    used: ["*"],
  },
  {
    call: "EventSourceResponse",
    does: "The reply leaves as events: the plan, each step, the checked answer, then the summary",
    where: "src/friis/api/routers/queries.py",
    used: (run) => Boolean(run.trace.route?.endsWith("/stream")),
  },
];

/** Reading the documents in: once, and again when a reviewer starts it from Admin. */
export const INGESTION: Stage[] = [
  { name: "the policy PDFs" },
  { name: "pdfplumber reads text and tables" },
  { name: "read_signs: a sign is read as a sign" },
  { name: "sections and table rows" },
  { name: "chunks in PostgreSQL, with citations" },
  { name: "text-embedding-3-small" },
  { name: "vectors in Astra DB" },
];

/** Finding the clauses for one question: what A3 does, step by step. */
export const RETRIEVAL: Stage[] = [
  { name: "A3 calls hybrid_search", used: ["tool.hybrid_search"] },
  { name: "the question is embedded", used: ["embedding.batch"] },
  { name: "vector search", used: ["vector.search"] },
  { name: "keyword search", used: ["keyword.search"] },
  { name: "rank fusion, the best clause of each section", used: ["tool.hybrid_search"] },
  { name: "the search is graded", used: ["graph.retrieve"] },
  { name: "one rewrite, if it was weak", used: rewrote },
  { name: "A1 drafts from the cited clauses", used: (run) => searched(run) && run.ran("graph.draft").length > 0 },
  { name: "A8 checks each number against its source", used: (run) => searched(run) && run.ran("graph.verify").length > 0 },
];

export const RAG: Pattern[] = [
  {
    name: "Naive RAG",
    inUse: true,
    does: "Search, then answer from what was found: the path of a plain policy question",
    where: "src/friis/orchestration/graph.py",
    used: searched,
  },
  {
    name: "Hybrid RAG",
    inUse: true,
    does: "Vector and keyword search fused, one clause for each section",
    where: "src/friis/retrieval/search.py",
    used: (run) => run.ran("vector.search").length > 0 && run.ran("keyword.search").length > 0,
  },
  {
    name: "Corrective RAG",
    inUse: true,
    does: "The search is graded; a weak one is rewritten once and run again, then handed to a person",
    where: "src/friis/retrieval/ranking.py",
    used: searched,
    says: (run) => (typeof run.said("graph.retrieve", "grade") === "string" ? `graded ${run.said("graph.retrieve", "grade")}` : null),
  },
  {
    name: "Agentic RAG",
    inUse: true,
    does: "The plan decides whether to retrieve at all, and which specialists join",
    where: "src/friis/orchestration/plan.py",
    used: ["graph.plan"],
    says: (run) => (searched(run) ? "it retrieved" : "it did not retrieve"),
  },
  {
    name: "Self-RAG",
    inUse: true,
    does: "A8 checks A1's draft and its summary against the sources; one rewrite, then the summary is dropped",
    where: "src/friis/orchestration/summary.py",
    used: (run) => searched(run) && run.ran("graph.verify").length > 0,
    says: (run) => (typeof run.said("graph.verify", "verdict") === "string" ? `verdict ${run.said("graph.verify", "verdict")}` : null),
  },
  {
    name: "Graph RAG",
    inUse: true,
    does: "Policy limits and their conflicts are a rule graph read beside the clauses, not a knowledge graph of entities",
    where: "config/policy_limits.yaml",
    used: (run) => searched(run) && run.ran("graph.triggers").length > 0,
  },
];

/** The agentic design patterns, and what FRIIS does with each. */
export const PATTERNS: Pattern[] = [
  {
    name: "ReAct",
    inUse: false,
    does: "Not used. The model never picks its next action from what it has just observed: A2 plans once, and code runs that plan inside a limit on steps. The nearest thing is A3's one rewrite of a weak search",
    where: "src/friis/orchestration/plan.py",
  },
  {
    name: "Reflection",
    inUse: true,
    does: "A maker and a checker: A8 checks A1's draft by code and critiques its summary with the model. One rewrite, then the summary is dropped",
    where: "src/friis/orchestration/summary.py",
    used: ["graph.verify", "graph.critique"],
    says: (run) => (typeof run.said("graph.verify", "verdict") === "string" ? `verdict ${run.said("graph.verify", "verdict")}` : null),
  },
  {
    name: "Planning",
    inUse: true,
    does: "A planner and an executor: A2 proposes the specialists once, code completes the plan and holds it to the rules' floor, and A1 runs it stage by stage",
    where: "src/friis/orchestration/plan.py",
    used: ["graph.plan"],
    says: (run) => run.stages || "no specialist",
  },
  {
    name: "Tool use",
    inUse: true,
    does: "Each specialist has two or three registered tools; a call is guarded, and SQL comes from an allow-list of templates, never from the model's own text",
    where: "src/friis/tools/__init__.py",
    used: anyTool,
    says: (run) => [...new Set(run.trace.steps.filter((step) => step.name.startsWith("tool.")).map((step) => step.name.slice(5)))].join(", "),
  },
  {
    name: "Multi-agent collaboration",
    inUse: true,
    does: "Hierarchical: A1 supervises A3 to A6 over a shared state, and sends out two of them together where neither needs the other",
    where: "src/friis/orchestration/graph.py",
    used: ["graph.retrieve", "graph.query_data", "graph.assess", "graph.comply"],
    says: (run) => run.stages,
  },
  {
    name: "Sequential workflow",
    inUse: true,
    does: "The stages keep one order: guard, plan, gather, draft, verify, triggers, summary. One line of configuration runs the specialists one at a time",
    where: "config/agents.yaml",
    used: ["graph.plan"],
    says: (run) => (typeof run.said("graph.plan", "execution") === "string" ? `execution: ${run.said("graph.plan", "execution")}` : null),
  },
  {
    name: "Human-in-the-loop",
    inUse: true,
    does: "A7's triggers send a question to a person: a ticket with its evidence, and a reviewer's sign-off in the queue",
    where: "src/friis/escalation/triggers.py",
    used: ["graph.escalate"],
    says: (run) => run.triggers.join(" "),
  },
];

/** Whether the newest question used a thing. */
export function uses(run: Run | null, used: Used | undefined): boolean {
  if (!run || !used) return false;
  if (typeof used === "function") return used(run);
  return used.includes("*") ? run.trace.steps.length > 0 : run.ran(...used).length > 0;
}

/** The mark at the end of a row: this question used it, or when it works instead. The
    words carry it; the colour only repeats them. */
function Mark({ run, told }: { run: Run | null; told: Told }) {
  if (uses(run, told.used)) return <span className={`chip chip--${told.model ? "model" : "code"}`}>this question</span>;
  return <span className="stack__when">{told.when ?? (run ? "not this question" : "each question")}</span>;
}

/** A file's path, which may break after a slash and nowhere else. */
function Where({ path }: { path: string }) {
  const parts = path.split("/");
  return (
    <code>
      {parts.map((part, at) => (
        <Fragment key={at}>
          {part}
          {at < parts.length - 1 && "/"}
          {at < parts.length - 1 && <wbr />}
        </Fragment>
      ))}
    </code>
  );
}

function Steps({ run, stages, label }: { run: Run | null; stages: Stage[]; label: string }) {
  return (
    <ol className="stack__steps" aria-label={label}>
      {stages.map((stage) => (
        <li key={stage.name} className={uses(run, stage.used) ? "stack__step stack__step--on" : "stack__step"}>
          <span>{stage.name}</span>
        </li>
      ))}
    </ol>
  );
}

function Cards({ run, patterns, label }: { run: Run | null; patterns: Pattern[]; label: string }) {
  return (
    <ul className="stack__cards" aria-label={label}>
      {patterns.map((pattern) => {
        const on = uses(run, pattern.used);
        const said = on && run ? pattern.says?.(run) : null;
        return (
          <li key={pattern.name} className={`stack__card${on ? " stack__card--on" : ""}${pattern.inUse ? "" : " stack__card--unused"}`}>
            <p className="stack__title">
              <strong>{pattern.name}</strong>
              {pattern.inUse ? <Mark run={run} told={pattern} /> : <span className="stack__when">not used</span>}
            </p>
            <p>{pattern.does}</p>
            {said && <p className="stack__said">{said}</p>}
            <Where path={pattern.where} />
          </li>
        );
      })}
    </ul>
  );
}

export function TechStack({ run }: { run: Run | null }) {
  return (
    <div className="stack">
      <section aria-labelledby="stack-libraries">
        <h3 id="stack-libraries">Libraries and packages</h3>
        <div className="rows__scroll">
          <table className="rows rows--tight stack__table">
            <thead>
              <tr>
                <th scope="col">Layer</th>
                <th scope="col">Package</th>
                <th scope="col">What it does in FRIIS</th>
                <th scope="col">Wired in</th>
                <th scope="col">Newest question</th>
              </tr>
            </thead>
            <tbody>
              {STACK.flatMap(({ layer, parts }) =>
                parts.map((part, at) => (
                  <tr key={part.name} className={uses(run, part.used) ? "stack__row stack__row--on" : "stack__row"}>
                    {at === 0 && (
                      <th scope="rowgroup" rowSpan={parts.length} className="stack__layer">
                        {layer}
                      </th>
                    )}
                    <td className="stack__name">{part.name}</td>
                    <td>{part.does}</td>
                    <td>
                      <Where path={part.where} />
                    </td>
                    <td>
                      <Mark run={run} told={part} />
                    </td>
                  </tr>
                )),
              )}
            </tbody>
          </table>
        </div>
      </section>

      <section aria-labelledby="stack-wiring">
        <h3 id="stack-wiring">How Python wires one question</h3>
        <ol className="stack__chain">
          {WIRING.map((call) => (
            <li key={call.call} className={uses(run, call.used) ? "stack__call stack__call--on" : "stack__call"}>
              <p className="stack__title">
                <code>{call.call}</code>
                <Mark run={run} told={call} />
              </p>
              <p>{call.does}</p>
              <Where path={call.where} />
            </li>
          ))}
        </ol>
      </section>

      <section aria-labelledby="stack-rag">
        <h3 id="stack-rag">Where RAG comes in</h3>
        <p className="stack__lead">Ingestion, once, and again when a reviewer starts it from Admin:</p>
        <Steps run={run} stages={INGESTION} label="Ingestion" />
        <p className="stack__lead">Retrieval, for each question the plan sends to the documents:</p>
        <Steps run={run} stages={RETRIEVAL} label="Retrieval" />
        <Cards run={run} patterns={RAG} label="RAG patterns" />
      </section>

      <section aria-labelledby="stack-patterns">
        <h3 id="stack-patterns">Agentic design patterns</h3>
        <Cards run={run} patterns={PATTERNS} label="Design patterns" />
      </section>

      <p className="quiet">
        <span className="chip chip--code">this question</span> marks what the newest question used, read from its own steps;{" "}
        <span className="chip chip--model">this question</span> where it was GPT-5 Mini. Anything else says when it works. Every
        package named is one the project declares, and every file named exists: a test holds both.
      </p>
    </div>
  );
}
