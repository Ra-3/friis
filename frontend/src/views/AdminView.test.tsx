import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { type Api, ApiProblem } from "../api/client";
import type { IngestionReport, PolicyLimits, TriggerRule } from "../api/types";
import { adminConfiguration, adminData } from "../test/contract";
import { AdminView } from "./AdminView";

/** The policy numbers as GET /api/v1/policy/limits sends them (config/policy_limits.yaml);
    the contract leaves this reply open, so the page is shown a part of the real file. */
const LIMITS: PolicyLimits = {
  risk_tiers: {
    source: "FRIIS-DOC-007 §2",
    tiers: [
      { tier: 1, min_score: 0, max_score: 25, level: "Low", max_position_pct: 12 },
      { tier: 5, min_score: 81, max_score: 100, level: "Critical", max_position_pct: 2 },
    ],
  },
  single_holding: [
    { source: "FRIIS-DOC-001 §2", rule: "Single issuer limit", by_portfolio_category: { Low: 10, Medium: 10, High: 5 } },
    { source: "FRIIS-DOC-002 §4", rule: "Max single asset allocation", by_portfolio_category: { Low: 5, Medium: 8, High: 12 } },
  ],
  sector: [
    { source: "FRIIS-DOC-001 §2", rule: "Sector concentration", by_portfolio_category: { Medium: 25, High: 25 } },
    { source: "FRIIS-DOC-002 §4", rule: "Max sector exposure", by_portfolio_category: { Low: 15, Medium: 20, High: 25 } },
    { source: "FRIIS-DOC-001 §3", rule: "Sector allocation limit", per_sector: { Technology: 25, "Real Estate": 10 } },
  ],
  drawdown: { source: "FRIIS-DOC-002 §4", max_drawdown_pct: { Low: 4, Medium: 8, High: 15 } },
  approval: {
    levels: { "1": "Portfolio Manager", "5": "Board" },
    by_risk_score: { source: "FRIIS-DOC-007 §3", bands: [{ min_score: 26, max_score: 45, min_amount: 5_000_000, level: 2 }] },
    by_amount: { source: "FRIIS-DOC-003 §4", bands: [{ min_amount: 0, level: 1 }, { min_amount: 50_000_000, level: 5 }] },
  },
};
const TRIGGERS: TriggerRule[] = [
  { id: "E8", when: "Sources give different rules", goes_to: "Risk Manager", source: "Master brief" },
];

function fakeApi(overrides: Partial<Api> = {}): Api {
  return {
    adminConfiguration: vi.fn(async () => adminConfiguration()),
    adminData: vi.fn(async () => adminData()),
    policyLimits: vi.fn(async () => LIMITS),
    triggers: vi.fn(async () => TRIGGERS),
    ...overrides,
  } as Api;
}

/** Draw the page as a reviewer and open one of its tabs. */
async function open(tab: RegExp | null, api: Api = fakeApi()) {
  const user = userEvent.setup();
  render(<AdminView api={api} role="compliance_officer" />);
  await screen.findByRole("tablist", { name: "Configuration" });
  if (tab) await user.click(screen.getByRole("tab", { name: tab }));
  return { user, api };
}

/** A preview of the ingestion pipeline, as startIngestion returns it. */
function ingestion(mode: "preview" | "run" = "preview"): IngestionReport {
  const ran = mode === "run";
  return {
    mode,
    corpus_version: "corpus-eb98c77a7efc",
    stored_version: "corpus-eb98c77a7efc",
    changes: false,
    chunks: 374,
    took_ms: 980.4,
    documents: [
      { doc_id: "FRIIS-DOC-001", file: "01_Investment_Strategy.pdf", pages: 5, sections: 7, clauses: 9, table_rows: 47, chunks: 63 },
    ],
    stages: [
      { key: "read", name: "Read the PDFs", says: "7 documents, 34 pages, version corpus-eb98c77a7efc", done: true },
      { key: "tables", name: "Tables first", says: "261 table rows, each kept with its column headings", done: true },
      { key: "chunk", name: "One chunk per clause or row", says: "374 chunks: 48 sections, 65 clauses, 261 table rows", done: true },
      { key: "signs", name: "Signs read as signs", says: "25 chunks carry a sign such as ≤, ≥ or →", done: true },
      { key: "store", name: "Store the text in PostgreSQL", says: ran ? "374 chunks written" : "A run would replace the 374 chunks", done: ran },
      { key: "embed", name: "Embed and store the vectors", says: ran ? "374 vectors written to astra-db" : "A run would embed 374 chunks", done: ran },
    ],
    samples: [
      { chunk_id: "FRIIS-DOC-002:4:c1", doc_id: "FRIIS-DOC-002", section: "4", section_title: "Risk limits", page: 3, kind: "clause", text: "Maximum drawdown for a Medium-risk portfolio is 8%." },
    ],
  };
}

describe("AdminView, ingestion and the architecture diagram", () => {
  it("previews the pipeline with what each stage did, and writes nothing", async () => {
    const api = fakeApi({ ingest: vi.fn(async (_role, mode) => ingestion(mode)) });
    const user = userEvent.setup();
    render(<AdminView api={api} role="compliance_officer" />);
    await user.click(await screen.findByRole("tab", { name: /Ingestion/ }));

    // Before any run: the six stages, each saying what it does.
    const pipeline = screen.getByRole("region", { name: "Ingestion pipeline" });
    expect(within(pipeline).getAllByRole("listitem")).toHaveLength(6);
    expect(pipeline).toHaveTextContent("A table's rows are cut before the prose around it");

    await user.click(within(pipeline).getByRole("button", { name: "Preview the pipeline" }));
    expect(await within(pipeline).findByText(/374 chunks: 48 sections, 65 clauses, 261 table rows/)).toBeInTheDocument();
    expect(within(pipeline).getAllByText("Done")).toHaveLength(4);
    expect(within(pipeline).getAllByText("Not in a preview")).toHaveLength(2);
    expect(pipeline).toHaveTextContent("a run would change nothing an answer cites");
    expect(api.ingest).toHaveBeenCalledExactlyOnceWith("compliance_officer", "preview");
    // What was cut from each document, and a chunk as it is stored.
    expect(within(screen.getByRole("region", { name: "Documents read" })).getByText("FRIIS-DOC-001")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Sample chunks" })).toHaveTextContent("Maximum drawdown for a Medium-risk portfolio is 8%.");
  });

  it("stores nothing until the reader confirms the run", async () => {
    const api = fakeApi({ ingest: vi.fn(async (_role, mode) => ingestion(mode)) });
    const user = userEvent.setup();
    render(<AdminView api={api} role="cio" />);
    await user.click(await screen.findByRole("tab", { name: /Ingestion/ }));

    await user.click(screen.getByRole("button", { name: "Run it" }));
    expect(api.ingest).not.toHaveBeenCalled();
    const confirm = screen.getByRole("alertdialog", { name: "Confirm the run" });
    expect(confirm).toHaveTextContent("This replaces every stored chunk and embeds them again.");
    await user.click(within(confirm).getByRole("button", { name: "Cancel" }));
    expect(api.ingest).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Run it" }));
    await user.click(screen.getByRole("button", { name: "Store the chunks and vectors now" }));
    expect(await screen.findByText("374 vectors written to astra-db")).toBeInTheDocument();
    expect(api.ingest).toHaveBeenCalledExactlyOnceWith("cio", "run");
    expect(screen.getAllByText("Done")).toHaveLength(6);
  });

  it("says why a run did not happen", async () => {
    const api = fakeApi({
      ingest: vi.fn(async () => {
        throw new ApiProblem("Conflict", 409, "This service runs without a database, so nothing can be stored.");
      }),
    });
    const user = userEvent.setup();
    render(<AdminView api={api} role="risk_manager" />);
    await user.click(await screen.findByRole("tab", { name: /Ingestion/ }));
    await user.click(screen.getByRole("button", { name: "Preview the pipeline" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("runs without a database");
  });

  it("opens the architecture diagram over the agent map, and closes it", async () => {
    const user = userEvent.setup();
    render(<AdminView api={fakeApi()} role="risk_manager" />);
    await user.click(await screen.findByRole("tab", { name: /Agents/ }));
    await user.click(screen.getByRole("button", { name: "Architecture diagram" }));

    const dialog = screen.getByRole("dialog", { name: "Architecture" });
    for (const layer of ["1. API", "2. Service", "3. Agents", "4. Tools", "5. Services"]) {
      expect(within(dialog).getByText(layer)).toBeInTheDocument();
    }
    expect(dialog).toHaveTextContent("GPT-5 Mini names the specialists; the rules set the floor");
    // Its figures are the running configuration's, never written into the picture.
    const { operations, graph } = adminConfiguration();
    expect(dialog).toHaveTextContent(operations.length + " operations");
    expect(dialog).toHaveTextContent(
      "One bounded run: " + graph.max_llm_calls + " model calls, $" + graph.max_cost_usd.toFixed(2) + ", " + graph.timeout_s.hard_stop + " seconds",
    );
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: "Architecture" })).not.toBeInTheDocument();
  });
});

describe("AdminView", () => {
  it("stays closed to a portfolio manager and asks the API for nothing", () => {
    const api = fakeApi();
    render(<AdminView api={api} role="portfolio_manager" />);
    expect(screen.getByText(/Only a risk manager, a compliance officer/)).toBeInTheDocument();
    expect(api.adminConfiguration).not.toHaveBeenCalled();
    expect(api.adminData).not.toHaveBeenCalled();
  });

  it("opens on what the process runs on, how the graph is set and what a question may spend", async () => {
    const { api } = await open(null);
    expect(api.adminConfiguration).toHaveBeenCalledWith("compliance_officer");
    const service = within(screen.getByRole("region", { name: "Service" }));
    expect(service.getByText("Azure OpenAI")).toBeInTheDocument();
    expect(service.getByText("gpt-5-mini-2025-08-07")).toBeInTheDocument();
    expect(service.getByText("text-embedding-3-small")).toBeInTheDocument();
    expect(service.getByText(/None: the role is chosen in the page/)).toBeInTheDocument(); // header mode
    expect(service.getByText("with question and answer text")).toBeInTheDocument(); // FRIIS_TRACE_CONTENT=1
    expect(service.getByText("Off")).toBeInTheDocument(); // external tools

    // Each switch says the setting in force, and what it means.
    const switches = within(screen.getByRole("region", { name: "Graph switches" }));
    expect(switches.getByText(/GPT-5 Mini adds a checked summary/)).toBeInTheDocument(); // hybrid
    expect(switches.getByText("Code first, then GPT-5 Mini")).toBeInTheDocument();
    expect(switches.getByText("A stage's specialists run at the same time")).toBeInTheDocument();
    expect(switches.getByText("On every question an agent sees")).toBeInTheDocument();

    const budget = within(screen.getByRole("region", { name: "Budget for one question" }));
    expect(budget.getByText("$0.05")).toBeInTheDocument();
    const limits = within(budget.getByRole("list", { name: "Time limits" })).getAllByRole("listitem");
    expect(limits.map((item) => item.textContent)).toEqual([
      "3 sSingle-route target",
      "6 sFull-review target",
      "10 sSummary, in all",
      "15 sHard stop",
    ]);

    // The targets, in words: a target with two parts takes two lines.
    const targets = within(screen.getByRole("region", { name: "Targets" }));
    expect(targets.getByText("Task success rate").closest("li")).toHaveTextContent("at least 0.9");
    expect(targets.getByText("P95 latency").closest("li")).toHaveTextContent(
      "single route: at most 3multi agent: at most 6",
    );
    expect(targets.getByText("Escalation recall").closest("li")).toHaveTextContent("exactly 1");
  });

  it("shows the document screener apart from a question's agents, with its tools and its caps", async () => {
    await open(/^Agents/);
    const screener = within(screen.getByRole("region", { name: "A9 Document screener" }));
    expect(screener.getByText(/Outside a question's run/)).toBeInTheDocument();
    for (const tool of ["withhold_orders", "redact_text", "corpus_relevance"]) {
      expect(screener.getByText(tool)).toBeInTheDocument();
    }
    expect(screener.getByText("1 model call at most")).toBeInTheDocument();
    expect(screener.getByText("3 tool calls at most")).toBeInTheDocument();
    expect(screener.getByText("a9_document_screener.v1")).toBeInTheDocument();
    // It is no part of the map of a question's agents.
    const map = within(screen.getByRole("group", { name: "Agents" }));
    expect(map.queryByRole("button", { name: /A9/ })).not.toBeInTheDocument();
  });

  it("maps the agents: who asks the model, what each may spend, and whom a route sends out", async () => {
    const { user } = await open(/^Agents/);
    const map = within(screen.getByRole("group", { name: "Agents" }));
    // The supervisor is shown first: its steps, its prompts and its budget.
    expect(map.getByRole("button", { name: "A1 Supervisor" })).toHaveAttribute("aria-pressed", "true");
    const supervisor = within(screen.getByRole("region", { name: "A1 Supervisor" }));
    expect(supervisor.getByText("Asks GPT-5 Mini to write")).toBeInTheDocument();
    expect(supervisor.getByText("summarise")).toBeInTheDocument();
    expect(supervisor.getByText("a1_answer_summary.v1")).toBeInTheDocument();

    await user.click(map.getByRole("button", { name: "A5 Risk assessment" }));
    const risk = within(screen.getByRole("region", { name: "A5 Risk assessment" }));
    expect(risk.getByText("Code only: never asks the model")).toBeInTheDocument();
    expect(risk.getByText("limit_check").closest("li")).toHaveTextContent("Every applicable limit, strictest first");
    expect(risk.getByText("None: this agent never asks the model.")).toBeInTheDocument();
    expect(risk.getByText("Tool calls").closest("div")).toHaveTextContent("Tool calls4");

    // A route's plan: a lookup sends out A4 and A5, so A5 stays lit.
    await user.click(screen.getByRole("button", { name: "Data" }));
    expect(screen.getByText(/the plan sends out A4, A5\./)).toBeInTheDocument();
    expect(map.getByRole("button", { name: "A5 Risk assessment" })).not.toHaveClass("map__node--out");
    // A question handed over as it stands sends out no one.
    await user.click(screen.getByRole("button", { name: "To a person" }));
    expect(screen.getByText(/No specialist is sent out/)).toBeInTheDocument();
    expect(map.getByRole("button", { name: "A5 Risk assessment" })).toHaveClass("map__node--out");
    expect(map.getByRole("button", { name: "A1 Supervisor" })).not.toHaveClass("map__node--out"); // always runs
  });

  it("lists each prompt with when the graph calls it, and each tool with who may call it", async () => {
    await open(/^Prompts and tools/);
    const prompts = within(screen.getByRole("region", { name: "Prompts" }));
    const classifier = prompts.getByText("a2_intent_classifier.v5").closest("li")!;
    expect(classifier).toHaveTextContent("On every question an agent sees");
    expect(classifier).toHaveTextContent("9 worked examples");
    expect(classifier).toHaveTextContent("Reply held to a JSON Schema");
    expect(classifier).toHaveTextContent("rule_hints"); // what the prompt is filled with
    // A prompt that is written and never called says so: its step runs as code.
    const unused = prompts.getByText("a6_compliance_check.v1").closest("li")!;
    expect(unused).toHaveTextContent("Not called by the graph: the step runs as code");
    expect(unused).toHaveTextContent("No worked example");
    expect(unused).toHaveTextContent("Reply parsed as JSON");

    const tools = within(screen.getByRole("region", { name: "Tools" }));
    expect(tools.getByRole("row", { name: /hybrid_search/ })).toHaveTextContent(
      "hybrid_searchPolicy clauses and table rows with citationsA3A6",
    );
  });

  it("opens a prompt's note on its first sentence", async () => {
    const long = adminConfiguration();
    long.prompts[0]!.technique = "Grounded summary with reflection. The answer itself is the evidence.";
    const { user } = await open(/^Prompts and tools/, fakeApi({ adminConfiguration: vi.fn(async () => long) }));
    expect(screen.getByText(/Grounded summary with reflection\./)).toBeInTheDocument();
    expect(screen.queryByText(/The answer itself is the evidence/)).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Show the whole note" }));
    expect(screen.getByText(/The answer itself is the evidence/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Show less" }));
    expect(screen.queryByText(/The answer itself is the evidence/)).not.toBeInTheDocument();
  });

  it("shows the policy numbers beside their clauses, and the triggers", async () => {
    await open(/^Policy/);
    const tiers = within(screen.getByRole("region", { name: "Risk tiers" })).getAllByRole("listitem");
    expect(tiers.map((tier) => tier.textContent)).toEqual([
      "Tier 1: Low0 to 25one position at most 12%",
      "Tier 5: Critical81 to 100one position at most 2%",
    ]);
    // Two documents state the single-holding limit differently: both rows are shown,
    // with the categories from the least risk to the most.
    const holding = within(screen.getByRole("table", { name: "One holding" }));
    expect(holding.getAllByRole("columnheader").map((cell) => cell.textContent)).toEqual([
      "Rule",
      "Source",
      "Low risk",
      "Medium risk",
      "High risk",
    ]);
    expect(holding.getByRole("row", { name: /Single issuer limit/ })).toHaveTextContent("FRIIS-DOC-001 §210%10%5%");
    expect(holding.getByRole("row", { name: /Max single asset allocation/ })).toHaveTextContent("5%8%12%");
    // A limit a document does not state for a category is a dash, never a zero.
    const sector = within(screen.getByRole("table", { name: "One sector" }));
    expect(sector.getByRole("row", { name: /Sector concentration/ })).toHaveTextContent("—25%25%");

    expect(screen.getByRole("list", { name: "Sector allocation limits" })).toHaveTextContent("Technology25%");
    expect(screen.getByRole("list", { name: "Maximum drawdown" })).toHaveTextContent("Medium-risk portfolio8%");
    const approval = within(screen.getByRole("region", { name: "Approval" }));
    expect(approval.getByText("Board")).toBeInTheDocument();
    expect(approval.getByRole("row", { name: /26 to 45/ })).toHaveTextContent("26 to 45$5 million2");
    expect(approval.getByRole("row", { name: /\$50 million/ })).toHaveTextContent("$50 million5");
    expect(approval.getByRole("row", { name: /any amount/ })).toHaveTextContent("any amount1");

    const triggers = within(screen.getByRole("region", { name: "Escalation triggers" }));
    expect(triggers.getByText("Sources give different rules").closest("li")).toHaveTextContent(
      "E8Sources give different rulesRisk ManagerMaster brief",
    );
  });

  it("still shows the page when the policy numbers do not load", async () => {
    const api = fakeApi({
      policyLimits: vi.fn(async () => {
        throw new ApiProblem("FRIIS is not reachable", null);
      }),
      triggers: vi.fn(async () => {
        throw new ApiProblem("FRIIS is not reachable", null);
      }),
    });
    await open(/^Policy/, api);
    expect(screen.getByText("The triggers did not load.")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Risk tiers" })).not.toBeInTheDocument();
  });

  it("says who may call each operation, as the API's own checks have it", async () => {
    const { user } = await open(/^Access/);
    const table = within(screen.getByRole("table"));
    expect(table.getAllByRole("columnheader").map((cell) => cell.textContent)).toEqual([
      "Operation",
      "No role",
      "Portfolio manager",
      "Risk manager",
      "Compliance officer",
      "Chief investment officer",
    ]);
    const marks = (name: RegExp) =>
      within(table.getByRole("row", { name }))
        .getAllByRole("cell")
        .map((cell) => cell.textContent);
    // Anyone, even without a role; any role; reviewers only.
    expect(marks(/\/health/)).toEqual(["May call", "May call", "May call", "May call", "May call"]);
    expect(marks(/\/api\/v1\/queries/)).toEqual(["Refused", "May call", "May call", "May call", "May call"]);
    expect(marks(/\/api\/v1\/escalations/)).toEqual(["Refused", "Refused", "May call", "May call", "May call"]);
    expect(marks(/\/api\/v1\/admin\/configuration/)).toEqual(["Refused", "Refused", "May call", "May call", "May call"]);

    await user.click(screen.getByRole("button", { name: /Reviewers 2/ }));
    expect(table.getAllByRole("row")).toHaveLength(3); // the heading and the two reviewer operations
    await user.click(screen.getByRole("button", { name: /All 4/ }));
    await user.type(screen.getByLabelText("Search operations"), "liveness");
    expect(table.getAllByRole("row")).toHaveLength(2);
    await user.type(screen.getByLabelText("Search operations"), " and nothing");
    expect(screen.getByText("No operation matches.")).toBeInTheDocument();
  });

  it("counts what the database holds, and counts again when asked", async () => {
    const { user, api } = await open(/^Data/);
    const database = within(screen.getByRole("region", { name: "Database" }));
    expect(database.getByText(/primary: Neon/)).toBeInTheDocument();
    expect(database.getByText("6 applied of 6 on disk")).toBeInTheDocument();
    expect(database.getByText(/finance-v2, loaded/)).toBeInTheDocument();

    const counts = within(screen.getByRole("region", { name: "Counts" }));
    const tile = (label: string) => counts.getByText(label).closest(".tile")!;
    expect(tile("Policy chunks")).toHaveTextContent("3747 documents");
    expect(tile("Tickets")).toHaveTextContent("22 pending");
    expect(tile("Conversation turns")).toHaveTextContent("41 conversation");

    const corpus = within(screen.getByRole("list", { name: "Chunks by document" })).getAllByRole("listitem");
    expect(corpus).toHaveLength(7);
    expect(corpus[0]).toHaveTextContent("FRIIS-DOC-0018 sections63");
    expect(screen.getByText("corpus-eb98c77a7efc")).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "Rows by table" })).toHaveTextContent("Monthly returns576");

    expect(api.adminData).toHaveBeenCalledTimes(1);
    await user.click(screen.getByRole("button", { name: "Count again" }));
    expect(api.adminData).toHaveBeenCalledTimes(2);
  });

  it("says so when the service has no database to count", async () => {
    const empty = {
      ...adminData(),
      database: null,
      migrations: null,
      dataset: null,
      corpus: null,
      tables: {},
      tickets: {},
    };
    await open(/^Data/, fakeApi({ adminData: vi.fn(async () => empty) }));
    expect(screen.getByText(/No database: this process keeps its tickets in memory/)).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Counts" })).not.toBeInTheDocument();
  });

  it("explains a configuration that did not load", async () => {
    const api = fakeApi({
      adminConfiguration: vi.fn(async () => {
        throw new ApiProblem("The API is older than this page", 404, "Restart it (./start.sh), then reload this page.");
      }),
    });
    render(<AdminView api={api} role="cio" />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The API is older than this page. Restart it (./start.sh), then reload this page.",
    );
    expect(screen.queryByRole("tablist")).not.toBeInTheDocument();
  });
});

describe("AdminView, for a visitor in the protected view", () => {
  it("offers the preview of the ingestion and no run", async () => {
    const api = fakeApi({ ingest: vi.fn(async (_role, mode) => ingestion(mode)) });
    const user = userEvent.setup();
    render(<AdminView api={api} role="cio" protectedView />);
    await user.click(await screen.findByRole("tab", { name: /Ingestion/ }));
    const pipeline = screen.getByRole("region", { name: "Ingestion pipeline" });
    expect(within(pipeline).queryByRole("button", { name: "Run it" })).not.toBeInTheDocument();
    expect(within(pipeline).getByRole("note")).toHaveTextContent("Protected view");
    await user.click(within(pipeline).getByRole("button", { name: "Preview the pipeline" }));
    expect(api.ingest).toHaveBeenCalledExactlyOnceWith("cio", "preview");
  });
});

describe("AdminView, the documents a question searches", () => {
  it("has a Documents tab that lists them, with what waits for a reviewer", async () => {
    const documents = vi.fn(async () => ({
      uploads: "on" as const,
      may_share: true,
      limits: { megabytes: 5, pages: 40, passages: 400, each: 3 },
      documents: [
        { doc_id: "FRIIS-DOC-007", name: null, uploaded: false, shared: true, yours: false, pages: 6, sections: 8, passages: 61 },
        { doc_id: "FRIIS-DOC-101", name: "Vendor Risk Policy.pdf", uploaded: true, shared: false, yours: false, pages: 2, sections: 4, passages: 7, uploaded_role: "cio (protected view)" },
      ],
    }));
    await open(/^Documents/, fakeApi({ documents }));
    const table = within(await screen.findByRole("table", { name: "Documents" }));
    expect(documents).toHaveBeenCalledWith("compliance_officer");
    expect(table.getByText("Ships with FRIIS")).toBeInTheDocument();
    expect(table.getByText("Vendor Risk Policy.pdf")).toBeInTheDocument();
    expect(table.getByRole("button", { name: "Share Vendor Risk Policy.pdf" })).toBeInTheDocument();
    expect(screen.getByText(/1 waits\./)).toBeInTheDocument();
  });
});
