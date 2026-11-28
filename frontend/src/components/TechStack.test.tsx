import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";

import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { RequestTrace } from "../api/types";
import { opsTrace } from "../test/contract";
import { read } from "./LiveFlow";
import { INGESTION, PATTERNS, RAG, RETRIEVAL, STACK, TechStack, uses, WIRING } from "./TechStack";

type Step = RequestTrace["steps"][number];

/** The repository: the tests run in frontend/. */
const ROOT = resolve(process.cwd(), "..");
const text = (path: string) => readFileSync(join(ROOT, path), "utf8");

/** The names in a list of requirements, as pyproject.toml writes them: "psycopg[binary]>=3.2". */
function requirements(block: string): string[] {
  return [...block.matchAll(/"([A-Za-z0-9][A-Za-z0-9_.-]*)(?:\[[^\]]*\])?\s*[<>=~!]/g)].map((found) => found[1]!.toLowerCase());
}

const pyproject = text("pyproject.toml");
/** What the service needs to run: its dependencies, and Langfuse, which the image installs. */
const runtime = [
  ...requirements(pyproject.slice(pyproject.indexOf("\ndependencies = ["), pyproject.indexOf("[project.optional-dependencies]"))),
  ...requirements(/^observability = .*$/m.exec(pyproject)![0]),
];
const declared = new Set(requirements(pyproject));
const node = JSON.parse(text("frontend/package.json")) as { dependencies: Record<string, string>; devDependencies: Record<string, string> };

/** Declared, and imported by nothing in src/friis: each with why it has no row. A package
    that gains an import must gain a row, and the last test here says so. */
const NOT_IMPORTED: Record<string, string> = {
  pgvector: "the first design kept vectors in PostgreSQL; Astra DB holds them since ADR-007",
};

const parts = STACK.flatMap((layer) => layer.parts);
const named = (from: "python" | "npm") => parts.filter((part) => part.from === from).flatMap((part) => part.packages ?? []);

function step(name: string, decided: Step["decided"] = {}, parent: string | null = "http"): Step {
  return { ...opsTrace().steps[0]!, name, parent, duration_ms: 100, status: "ok", decided };
}

function run(steps: Step[], more: Partial<RequestTrace> = {}) {
  return read({ ...opsTrace(), route: "/api/v1/queries/stream", tags: ["role:risk_manager"], scores: {}, steps, ...more });
}

/** A policy question, answered from the documents. */
const ANSWERED = run([
  step("graph.guard", { blocked: null }),
  step("graph.classify", { route: "rag", use_case: "UC-01", decided_by: "model" }),
  step("llm.complete", {}, "graph.classify"),
  step("graph.plan", { stages: [["A3"]], execution: "parallel" }),
  step("graph.retrieve", { grade: "correct" }),
  step("tool.hybrid_search", { detail: "search" }, "graph.retrieve"),
  step("embedding.batch", {}, "tool.hybrid_search"),
  step("vector.search", { service: "astra-db" }, "tool.hybrid_search"),
  step("keyword.search", { service: "postgresql" }, "tool.hybrid_search"),
  step("graph.draft"),
  step("graph.verify", { verdict: "pass", confidence: 1 }),
  step("graph.triggers", { triggers: [] }),
]);
/** A lookup in the data, handed to a person; no document was read. */
const HANDED = run(
  [
    step("graph.guard", { blocked: null }),
    step("graph.classify", { route: "sql", decided_by: "rule" }),
    step("graph.plan", { stages: [["A4"], ["A5"]], execution: "sequential" }),
    step("graph.query_data"),
    step("tool.sql_query", { detail: "holdings_with_risk" }, "graph.query_data"),
    step("graph.assess"),
    step("graph.draft"),
    step("graph.verify", { verdict: "pass", confidence: 1 }),
    step("graph.triggers", { triggers: ["E3"] }),
    step("graph.escalate"),
  ],
  { langfuse_url: null, route: "/api/v1/queries" },
);

const part = (name: string) => parts.find((one) => one.name === name)!;
const pattern = (name: string) => [...PATTERNS, ...RAG].find((one) => one.name === name)!;

describe("TechStack", () => {
  it("names only packages the project declares", () => {
    for (const name of named("python")) expect(declared.has(name), `${name} is not in pyproject.toml`).toBe(true);
    const inNode = new Set([...Object.keys(node.dependencies), ...Object.keys(node.devDependencies)]);
    for (const name of named("npm")) expect(inNode.has(name), `${name} is not in frontend/package.json`).toBe(true);
  });

  it("names every package the service and the page need to run", () => {
    const python = new Set(named("python"));
    for (const name of runtime) {
      if (name in NOT_IMPORTED) continue;
      expect(python.has(name), `${name} is a runtime dependency with no row`).toBe(true);
    }
    const npm = new Set(named("npm"));
    for (const name of Object.keys(node.dependencies)) expect(npm.has(name), `${name} is a page dependency with no row`).toBe(true);
    // Nothing is named twice.
    for (const from of ["python", "npm"] as const) expect(new Set(named(from)).size).toBe(named(from).length);
  });

  it("points only at files that exist", () => {
    const told = [...parts, ...WIRING, ...RAG, ...PATTERNS];
    for (const one of told) expect(existsSync(join(ROOT, one.where)), `${one.where} does not exist`).toBe(true);
  });

  it("names every MCP server of a coding session, and FRIIS's own apart", () => {
    const servers = Object.keys((JSON.parse(text(".mcp.json")) as { mcpServers: Record<string, unknown> }).mcpServers);
    const row = part(".mcp.json").does.toLowerCase();
    for (const server of servers.filter((one) => one !== "friis-tools")) {
      expect(row.includes(server.toLowerCase().replaceAll("-", " ")), `${server} is not named`).toBe(true);
    }
    // FRIIS's own server is the MCP row: it serves the registry's read-only tools, and is no step of a question.
    expect(servers).toContain("friis-tools");
    expect(part("MCP")).toMatchObject({ packages: ["mcp"], where: "src/friis/mcp_server.py", when: "for other clients" });
    expect(part("MCP").used).toBeUndefined();
    expect(uses(ANSWERED, part("MCP").used)).toBe(false);
  });

  it("marks what the newest question used, and nothing else", () => {
    const used = (name: string, of = ANSWERED) => uses(of, part(name).used);
    // Any request that has steps went through the server, the routes and the schemas.
    expect(["Uvicorn", "FastAPI", "Pydantic", "prometheus-client"].map((name) => used(name))).toEqual([true, true, true, true]);
    expect(used("LangGraph")).toBe(true);
    // The vectors were searched in Astra DB, so the store in memory was not.
    expect([used("astrapy"), used("NumPy")]).toEqual([true, false]);
    const offline = run([step("vector.search", { service: "vector store" })]);
    expect([used("astrapy", offline), used("NumPy", offline)]).toEqual([false, true]);
    expect([used("HTTPX"), used("Azure OpenAI"), used("psycopg"), used("Langfuse")]).toEqual([true, true, true, true]);
    // A lookup in the data: no document, no model, no trace link.
    expect([used("astrapy", HANDED), used("Azure OpenAI", HANDED), used("Langfuse", HANDED), used("psycopg", HANDED)]).toEqual([false, false, false, true]);
    expect(used("ddgs")).toBe(false);
    // What works at another time says when, and is never marked.
    for (const one of parts.filter((item) => item.when)) expect(one.used, `${one.name} says when, and also claims a question`).toBeUndefined();
    for (const one of parts) expect(one.when !== undefined || one.used !== undefined, `${one.name} says neither`).toBe(true);
    // Before any question, nothing is marked.
    for (const one of [...parts, ...WIRING, ...RAG, ...PATTERNS]) expect(uses(null, one.used)).toBe(false);
  });

  it("walks one question through Python, call by call", () => {
    expect(WIRING[0]).toMatchObject({ where: "src/friis/api/app.py", when: "at start" });
    const marked = (of: typeof ANSWERED) => WIRING.filter((call) => uses(of, call.used)).map((call) => call.call);
    expect(marked(ANSWERED)).toEqual(WIRING.slice(1).map((call) => call.call));
    // The lookup was asked without a stream and never asked the model.
    expect(marked(HANDED)).not.toContain("LLMClient.complete()");
    expect(marked(HANDED)).not.toContain("EventSourceResponse");
    expect(marked(HANDED)).toContain("call_tool(name, fn)");
  });

  it("shows where RAG comes in, and lights it only when the documents were read", () => {
    const lit = (of: typeof ANSWERED) => RETRIEVAL.filter((stage) => uses(of, stage.used)).map((stage) => stage.name);
    expect(lit(ANSWERED)).toEqual(RETRIEVAL.map((stage) => stage.name).filter((name) => name !== "one rewrite, if it was weak"));
    expect(lit(HANDED)).toEqual([]);
    const weak = run([...ANSWERED.trace.steps, step("tool.hybrid_search", { detail: "rewrite" }, "graph.retrieve")]);
    expect(lit(weak)).toContain("one rewrite, if it was weak");
    // Ingestion is no step of a question.
    for (const stage of INGESTION) expect(stage.used).toBeUndefined();
    expect(RAG.map((one) => one.name)).toEqual(["Naive RAG", "Hybrid RAG", "Corrective RAG", "Agentic RAG", "Self-RAG", "Graph RAG"]);
    expect(RAG.filter((one) => uses(ANSWERED, one.used))).toHaveLength(6);
    // The plan decided not to retrieve: that decision is the agentic pattern, and the only one lit.
    expect(RAG.filter((one) => uses(HANDED, one.used)).map((one) => one.name)).toEqual(["Agentic RAG"]);
    expect(pattern("Agentic RAG").says!(HANDED)).toBe("it did not retrieve");
    expect(pattern("Corrective RAG").says!(ANSWERED)).toBe("graded correct");
  });

  it("holds the seven agentic patterns, and says which one FRIIS does not use", () => {
    expect(PATTERNS.map((one) => one.name)).toEqual([
      "ReAct",
      "Reflection",
      "Planning",
      "Tool use",
      "Multi-agent collaboration",
      "Sequential workflow",
      "Human-in-the-loop",
    ]);
    expect(PATTERNS.filter((one) => !one.inUse).map((one) => one.name)).toEqual(["ReAct"]);
    expect(pattern("ReAct").used).toBeUndefined();
    expect(pattern("ReAct").does).toMatch(/^Not used\./);
    const lit = (of: typeof ANSWERED) => PATTERNS.filter((one) => uses(of, one.used)).map((one) => one.name);
    expect(lit(ANSWERED)).toEqual(["Reflection", "Planning", "Tool use", "Multi-agent collaboration", "Sequential workflow"]);
    expect(lit(HANDED)).toContain("Human-in-the-loop");
    // Each says what this question did with it.
    expect(pattern("Planning").says!(HANDED)).toBe("A4 → A5");
    expect(pattern("Tool use").says!(ANSWERED)).toBe("hybrid_search");
    expect(pattern("Sequential workflow").says!(HANDED)).toBe("execution: sequential");
    expect(pattern("Human-in-the-loop").says!(HANDED)).toBe("E3");
  });

  it("draws the four lists, each row with its mark in words", () => {
    const { container } = render(<TechStack run={ANSWERED} />);
    for (const name of ["Libraries and packages", "How Python wires one question", "Where RAG comes in", "Agentic design patterns"]) {
      expect(screen.getByRole("heading", { name })).toBeInTheDocument();
    }
    const table = screen.getByRole("table");
    expect(within(table).getAllByRole("row")).toHaveLength(parts.length + 1);
    expect(within(table).getAllByRole("rowheader").map((cell) => cell.textContent)).toEqual(STACK.map((layer) => layer.layer));
    const row = (name: string) => within(table).getByText(name).closest("tr")!;
    expect(row("FastAPI").textContent).toContain("this question");
    expect(row("pdfplumber").textContent).toContain("at ingestion");
    expect(row("NumPy").textContent).toContain("not this question");
    expect(container.querySelectorAll(".stack__call")).toHaveLength(WIRING.length);
    expect(screen.getByRole("list", { name: "Design patterns" }).querySelectorAll("li")).toHaveLength(7);
    expect(screen.getByText("ReAct").closest("li")!.textContent).toContain("not used");
    expect(screen.getByText("Planning").closest("li")!.textContent).toContain("A3");
    // No count and no version is written into it: either would be wrong the day one moved.
    expect(container.textContent).not.toMatch(/\d+\.\d+\.\d+|\b\d{2,} (tests|operations|chunks)\b/);
  });

  it("says each question when none has been asked, and marks nothing", () => {
    const { container } = render(<TechStack run={null} />);
    expect(container.querySelectorAll(".stack__row--on, .stack__call--on, .stack__card--on, .stack__step--on")).toHaveLength(0);
    expect(screen.getByText("FastAPI").closest("tr")!.textContent).toContain("each question");
  });

  it("leaves out only what nothing imports", () => {
    const sources: string[] = [];
    const walk = (folder: string) => {
      for (const entry of readdirSync(folder, { withFileTypes: true })) {
        if (entry.isDirectory()) walk(join(folder, entry.name));
        else if (entry.name.endsWith(".py")) sources.push(readFileSync(join(folder, entry.name), "utf8"));
      }
    };
    walk(join(ROOT, "src/friis"));
    for (const name of Object.keys(NOT_IMPORTED)) {
      expect(runtime, `${name} is no longer declared: drop it from NOT_IMPORTED`).toContain(name);
      const imported = sources.some((source) => new RegExp(`^\\s*(import|from) ${name}\\b|import_module\\("${name}`, "m").test(source));
      expect(imported, `${name} is imported now: give it a row`).toBe(false);
    }
  });
});
