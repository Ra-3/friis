// The ten slides of the FRIIS presentation, with the presenter's notes.
//
//   npm install pptxgenjs            (anywhere outside the repository)
//   NODE_PATH=<that folder>/node_modules node presentation/src/build_deck.js
//
// It writes presentation/FRIIS_Presentation.pptx. The pictures come from
// presentation/diagrams (build_diagrams.py); every figure in the text and the notes is
// from a report in eval/reports, named in the notes of the slide that quotes it.
// ONLY=3 writes slide 3 alone, into the folder OUT_DIR names: for looking at one slide.
const path = require("node:path");
const pptxgen = require("pptxgenjs");

const HERE = path.resolve(__dirname, "..");
const picture = (name) => path.join(HERE, "diagrams", `${name}-slide.png`);
const only = process.env.ONLY ? Number(process.env.ONLY) : null;
const out = only ? path.join(process.env.OUT_DIR ?? HERE, `slide-${only}.pptx`) : path.join(HERE, "FRIIS_Presentation.pptx");

// Cobalt is what code does and violet what GPT-5 Mini does, as in the product.
const INK = "0B1220", INK2 = "374159", INK3 = "5D6883", NAVY = "0E1524", WHITE = "FFFFFF";
const COBALT = "2548E8", VIOLET = "6B3FE0", GREEN = "0A7A52", AMBER = "B26A00", RED = "C2302A";
const SOFT = { cobalt: "E8EDFF", violet: "F0EAFF", green: "E3F6EE", amber: "FFF3DC", red: "FDECEB", band: "F6F8FC" };
const HEAD = "Arial", BODY = "Calibri";
const LIVE = "friis.wittysmoke-3a8ad5e0.eastus2.azurecontainerapps.io";

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.33 by 7.5 inches
pres.author = "FRIIS";
pres.title = "FRIIS: Finance Risk and Investment Intelligence System";
// The file's own properties: without these two the library writes its own name into them.
pres.company = "NIIT capstone";
pres.subject = "Capstone presentation, Nov 28, 2026";
pres.theme = { headFontFace: HEAD, bodyFontFace: BODY };

pres.defineSlideMaster({
  title: "DARK",
  background: { color: NAVY },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.8, y: 2.0, w: 11.7, h: 1.5, fontFace: HEAD, fontSize: 60, bold: true, color: WHITE, align: "left", valign: "bottom", margin: 0 }, text: "" } },
  ],
});
pres.defineSlideMaster({
  title: "CONTENT",
  background: { color: WHITE },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.3, w: 12.1, h: 0.85, fontFace: HEAD, fontSize: 36, bold: true, color: INK, align: "left", valign: "middle", margin: 0 }, text: "" } },
    { text: { text: "FRIIS  ·  NIIT capstone  ·  Nov 28, 2026", options: { x: 0.6, y: 7.08, w: 6, h: 0.3, fontFace: BODY, fontSize: 10, color: INK3, margin: 0 } } },
  ],
  slideNumber: { x: 12.2, y: 7.08, w: 0.6, h: 0.3, fontFace: BODY, fontSize: 10, color: INK3, align: "right" },
});
pres.defineSlideMaster({
  title: "CLOSE",
  background: { color: NAVY },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.3, w: 12.1, h: 0.85, fontFace: HEAD, fontSize: 36, bold: true, color: WHITE, align: "left", valign: "middle", margin: 0 }, text: "" } },
  ],
  slideNumber: { x: 12.2, y: 7.08, w: 0.6, h: 0.3, fontFace: BODY, fontSize: 10, color: "8794B2", align: "right" },
});

let number = 0;
/** A slide, unless ONLY names another one. */
function slide(masterName, sectionTitle, build) {
  number += 1;
  if (only && only !== number) return;
  const s = pres.addSlide({ masterName, sectionTitle });
  build(s);
}

const text = (s, words, options) => s.addText(words, { fontFace: BODY, color: INK, margin: 0, isTextBox: true, valign: "top", ...options });

/** A card: a tinted, rounded rectangle with a heading and a sentence or two. */
function card(s, { x, y, w, h, fill, head, body, headColor = INK, bodyColor = INK2, headSize = 18, bodySize = 14 }) {
  s.addShape(pres.ShapeType.roundRect, { x, y, w, h, fill: { color: fill }, line: { color: fill, width: 0 }, rectRadius: 0.08 });
  text(s, head, { x: x + 0.22, y: y + 0.14, w: w - 0.44, h: 0.4, fontFace: HEAD, fontSize: headSize, bold: true, color: headColor });
  text(s, body, { x: x + 0.22, y: y + 0.6, w: w - 0.44, h: h - 0.72, fontSize: bodySize, color: bodyColor });
}

/**
 * A picture across the slide, under its title, with its colours' meaning in the footer.
 * `plain` says what a white box is in this picture, where the picture's own key names it.
 */
function diagram(s, name, { model = true, plain = "" } = {}) {
  // As wide as leaves the picture clear of the footer: it is 1920 by 968.
  const w = 11.4, h = (w * 968) / 1920;
  s.addImage({ path: picture(name), x: (13.33 - w) / 2, y: 1.22, w, h, altText: `${name} diagram` });
  const chips = [[SOFT.cobalt, COBALT, "code"], ...(model ? [[SOFT.violet, VIOLET, "GPT-5 Mini"]] : [])];
  if (plain) chips.push([WHITE, "8A96B0", plain]);
  // The key ends at the same place on every slide, left of the slide's number, and each
  // word takes the room its length needs: about 0.065 inch a character at this size.
  const words = (label) => label.length * 0.065;
  const room = (label) => 0.28 + words(label) + 0.24; // the box, the word, the space after it
  let x = 12.5 - chips.reduce((sum, [, , label]) => sum + room(label), 0);
  for (const [fill, edge, label] of chips) {
    s.addShape(pres.ShapeType.roundRect, { x, y: 7.1, w: 0.22, h: 0.2, fill: { color: fill }, line: { color: edge, width: 1.25 }, rectRadius: 0.03 });
    text(s, label, { x: x + 0.28, y: 7.08, w: words(label) + 0.2, h: 0.26, fontSize: 10, color: INK3 });
    x += room(label);
  }
}

pres.addSection({ title: "Opening" });

// 1 ------------------------------------------------------------------------------------
slide("DARK", "Opening", (s) => {
  s.addText("FRIIS", { placeholder: "title" });
  text(s, "Finance Risk and Investment Intelligence System", { x: 0.8, y: 3.6, w: 11.7, h: 0.6, fontFace: HEAD, fontSize: 28, color: "B9A2FF" });
  text(s, "Cited answers to portfolio-risk and policy questions, held to 19 measured SLOs, with a person's sign-off on every high-risk decision.", {
    x: 0.8, y: 4.35, w: 9.6, h: 1.0, fontSize: 20, color: "D7DEF0",
  });
  text(s, `Live:  ${LIVE}`, { x: 0.8, y: 6.15, w: 11.7, h: 0.35, fontSize: 14, color: "8AA4FF" });
  text(s, "NIIT capstone  ·  Nov 28, 2026", { x: 0.8, y: 6.55, w: 11.7, h: 0.35, fontSize: 14, color: "8794B2" });
  s.addNotes(
    "OPEN (30 seconds). FRIIS answers questions about investment policy and portfolio risk. Three promises: every answer cites its source, every number comes from code and not from the model, and anything high-risk goes to a person before it counts.\n\n" +
      "SAY: It is one multi-agent system: eight agents on LangGraph, GPT-5 Mini on Azure OpenAI, Astra DB for vectors, PostgreSQL for data and tickets, Langfuse for traces. It is deployed and I will show it live.\n\n" +
      "PLAN FOR THE TALK: slides 2 to 3 say what it is, 4 to 7 how the backend works (wiring, middleware, orchestration, RAG), 8 the user's path, 9 Langfuse, 10 the results and the limits. Keep the live site open in a second tab, already signed in as a reviewer.",
  );
});

// 2 ------------------------------------------------------------------------------------
slide("CONTENT", "Opening", (s) => {
  s.addText("What FRIIS answers, and what it never does", { placeholder: "title" });
  const kinds = [
    [SOFT.cobalt, "Policy questions", "“What is the maximum drawdown for a Medium-risk portfolio?” Quoted clauses, each with its document and section."],
    [SOFT.cobalt, "Portfolio data", "“Show assets with risk_score above 70.” Rows from an allow-listed SQL template; the model never writes SQL."],
    [SOFT.amber, "Risk and compliance reviews", "“Is the Global Growth Fund within its concentration limits?” Clauses, data, limits and tiers together; a breach goes to a person."],
  ];
  kinds.forEach(([fill, head, body], at) => card(s, { x: 0.6, y: 1.45 + at * 1.52, w: 6.5, h: 1.36, fill, head, body }));
  const stats = [
    ["0.953", "task success on 129 golden questions (target 0.90)", COBALT],
    ["1.000", "escalation recall: 65 of 65 reached a person", GREEN],
    ["2.95\u00A0s", "P95 to the checked answer, deployed (target 3\u00A0s)", COBALT],
    ["$0.0004", "model cost of one question (target $0.02)", VIOLET],
  ];
  stats.forEach(([figure, label, color], at) => {
    const x = 7.5 + (at % 2) * 2.72, y = 1.45 + Math.floor(at / 2) * 2.28;
    s.addShape(pres.ShapeType.roundRect, { x, y, w: 2.52, h: 2.1, fill: { color: SOFT.band }, line: { color: SOFT.band, width: 0 }, rectRadius: 0.08 });
    text(s, figure, { x: x + 0.2, y: y + 0.25, w: 2.12, h: 0.75, fontFace: HEAD, fontSize: 36, bold: true, color });
    text(s, label, { x: x + 0.2, y: y + 1.08, w: 2.12, h: 0.9, fontSize: 14, color: INK2 });
  });
  card(s, {
    x: 0.6, y: 6.05, w: 12.14, h: 0.86, fill: SOFT.red, head: "Never: buy or sell advice, an approval, an override, or a number without a source", headColor: RED, headSize: 16,
    body: "",
  });
  text(s, "Those questions are refused by a guardrail or handed to a person with a ticket.", { x: 0.82, y: 6.5, w: 11.7, h: 0.32, fontSize: 14, color: INK2 });
  s.addNotes(
    "SAY (90 seconds): Ten use cases, in three kinds. A policy question is answered from seven policy documents. A data question is answered from the portfolio database. A review needs both, and then code checks the limits and risk tiers.\n\n" +
      "THE NUMBERS, and where each is from: task success 0.953, routing 0.977 and escalation recall 1.000 are from the judged run of the 129 golden questions on the final code (eval/reports/sprint9-2026-11-27/live-golden-129-final-code-judged.md; GPT-5 Mini on Azure East US 2, from the laptop, once). P95 2.950 s single route and 2.618 s multi-agent are timed by the deployed service over the same 129 questions, with uploads on, the slower of two runs (slo4-uploads-on-2026-11-30.md). Cost is $0.00040 a question, mean.\n\n" +
      "IF ASKED 'what does task success mean': a question passes only if the route, the facts, the citations and the escalation are all as labelled; it is judged by code, not by a model.\n\n" +
      "IF ASKED 'why never advice': the brief is decision support. The input guardrail refuses advice and prompt injection before any agent runs; the output guardrail lists wording an answer may never contain.",
  );
});

pres.addSection({ title: "How it works" });

// 3 ------------------------------------------------------------------------------------
slide("CONTENT", "How it works", (s) => {
  s.addText("Architecture: one question, top to bottom", { placeholder: "title" });
  diagram(s, "architecture", { plain: "outside FRIIS's own code" });
  s.addNotes(
    "SAY (2 minutes), reading the picture top to bottom. Five layers:\n" +
      "1. Users and web client. The page is a static export of Next.js: plain files, no Node.js in production. Login is at Auth0 in the browser with PKCE, so the page holds no secret.\n" +
      "2. One container, one address. nginx serves the pages and limits the rate; FastAPI's middleware gives every request an ID and a trace; the caller's role comes from the token; the query service bounds the run.\n" +
      "3. The agents, on LangGraph. Read the top row left to right: it is the order of a run. The guardrails are the gate. The planner asks GPT-5 Mini once which specialists the question needs. The supervisor runs that plan and drafts the answer. The verifier checks it. The escalation manager decides between an answer and a ticket for a person. Under the supervisor stand the four specialists, two at a time: documents with data, then risk with compliance. Each has two or three tools.\n" +
      "4. Model and data: three services. Azure OpenAI, Astra DB, PostgreSQL on Neon.\n" +
      "5. Observability and evaluation stand beside every step: each step is a span, read by the log, the metrics, Langfuse and the Operations screen.\n\n" +
      "THE COLOURS: cobalt is FRIIS's own code, violet is where GPT-5 Mini is asked, and a white box stands outside FRIIS's own code: the person, Auth0, Astra DB, PostgreSQL on Neon and Langfuse. Azure OpenAI is outside as well; it is violet because it is the model.\n\n" +
      "THE SMALL TAGS: A1 to A8 are the agents' IDs. The code, the product's screens and Langfuse use them (a trace says 'A2 classify'), so the tags tie this picture to what the demo shows. Say the role, not the number.\n\n" +
      "DEMO CUE: open Operations on the live site, Live flow, 'Architecture flow': the same path, drawn live and lit by the newest question. The live screen writes the ID before the name ('A2 Planner').\n\n" +
      "IF ASKED 'why one container': one image runs on any host, with no CORS setting and one address to protect (ADR-009). It runs on Azure Container Apps in East US 2, the model's own region.\n" +
      "IF ASKED 'do the agents use MCP': no. They call the tool registry inside the process. FRIIS also serves its read-only tools over MCP for other clients (friis/mcp_server.py); that is no step of a question.\n" +
      "IF ASKED 'where is Yahoo Finance called': in no step of a question. benchmark_returns (Yahoo Finance) and calculator are registered, tested and served over MCP; in a run UC-06 compares a portfolio with the benchmark returns the database holds, and the verifier checks each number against its source without computing it again.",
  );
});

// 4 ------------------------------------------------------------------------------------
slide("CONTENT", "How it works", (s) => {
  s.addText("Backend wiring: one question, call by call", { placeholder: "title" });
  diagram(s, "backend-wiring", { plain: "at start" });
  s.addNotes(
    "SAY (2 minutes): This is how Python joins the parts.\n" +
      "1. create_app() runs once at start: it reads the settings, opens the connection pool, builds the retriever, the tracer and the compiled graph.\n" +
      "2-3. Two middlewares wrap every request (next slide).\n" +
      "4. Depends is FastAPI's dependency injection: a route asks for 'the caller' and 'the query service' and gets them. This is what lets 1,312 tests swap the model, the vector store and the ticket store with no network.\n" +
      "5. QueryService.events() is the use case: it sets the budgets and the hard stop, and turns any failure into a handover to a person.\n" +
      "6. graph.astream() runs the LangGraph nodes and streams what each one returns.\n" +
      "7. LLMClient.complete() is the only way to the model: a pinned prompt version, a cap on output tokens, a timeout, the cost. It calls Azure OpenAI with HTTPX; there is no vendor SDK.\n" +
      "8. call_tool() guards every tool call: a timeout, three attempts at most, its own step in the trace.\n" +
      "9. tracer.span(): each step is a span; observers send it to the log, Prometheus and Langfuse, so no agent names a vendor.\n" +
      "10. The answer leaves as server-sent events: the plan, each step, the checked answer, then the summary.\n\n" +
      "DEMO CUE: Operations, Live flow, 'Tech stack', the section 'How Python wires one question': the same ten calls, each marked when the newest question used it.\n\n" +
      "IF ASKED 'where is the business logic': in services/ and orchestration/. The routers are thin; the agents hold no SQL and no HTTP.",
  );
});

// 5 ------------------------------------------------------------------------------------
slide("CONTENT", "How it works", (s) => {
  s.addText("Middleware: what every request gets first", { placeholder: "title" });
  const steps = [
    ["Rate limit, in nginx", "120 questions a minute for one caller; a 429 in the API's own error shape"],
    ["CORS, outermost", "its headers are on every reply, the fail-closed 500 included"],
    ["RequestContext", "a request ID, the trace's root span, timing, metrics, no-store"],
    ["Depends: who is asking", "the role comes from the token: 401 without one, 403 without a role"],
    ["One error shape", "every refusal is one problem document, with its request ID"],
  ];
  steps.forEach(([head, body], at) => {
    const y = 1.42 + at * 1.06;
    s.addShape(pres.ShapeType.roundRect, { x: 0.6, y, w: 7.3, h: 0.92, fill: { color: SOFT.cobalt }, line: { color: SOFT.cobalt, width: 0 }, rectRadius: 0.08 });
    s.addShape(pres.ShapeType.ellipse, { x: 0.78, y: y + 0.21, w: 0.5, h: 0.5, fill: { color: COBALT }, line: { color: COBALT, width: 0 } });
    text(s, String(at + 1), { x: 0.78, y: y + 0.21, w: 0.5, h: 0.5, fontFace: HEAD, fontSize: 16, bold: true, color: WHITE, align: "center", valign: "middle" });
    text(s, head, { x: 1.46, y: y + 0.1, w: 6.3, h: 0.34, fontFace: HEAD, fontSize: 16, bold: true });
    text(s, body, { x: 1.46, y: y + 0.46, w: 6.3, h: 0.4, fontSize: 14, color: INK2 });
  });
  card(s, {
    x: 8.2, y: 1.42, w: 4.54, h: 1.9, fill: SOFT.band, head: "What becomes a trace",
    body: [
      { text: "Traced in Langfuse: ", options: { bold: true, color: INK } },
      { text: "a question, a reviewer's decision", options: { breakLine: true, paraSpaceAfter: 8 } },
      { text: "Logged and counted only: ", options: { bold: true, color: INK } },
      { text: "page loads, tool checks", options: { breakLine: true, paraSpaceAfter: 8 } },
      { text: "Probes, never listed: ", options: { bold: true, color: INK } },
      { text: "the dashboard's own reads" },
    ],
  });
  card(s, {
    x: 8.2, y: 3.46, w: 4.54, h: 2.06, fill: SOFT.amber, head: "Access is checked twice",
    body: "The page shows a role only what its token allows. The API checks again on every operation, and a portfolio manager's limit is written inside each SQL template (ADR-015).",
  });
  card(s, {
    x: 8.2, y: 5.66, w: 4.54, h: 1.0, fill: SOFT.violet, head: "Nothing is cached",
    body: "Every question asks the model again (ADR-012).",
  });
  s.addNotes(
    "SAY (90 seconds): Before any agent runs, a request passes five things.\n" +
      "1. nginx limits the calls that ask the model: 120 a minute and 40 at once for one address.\n" +
      "2. CORS is the outermost middleware. I learned this the hard way: when it was inside, a fail-closed 500 left without CORS headers and the browser hid the error from the page (review log F50).\n" +
      "3. RequestContextMiddleware gives the request its ID, opens the root span, times it, counts it, and sets Cache-Control: no-store, because nothing in FRIIS is cached (ADR-012).\n" +
      "4. The caller's role comes from the token. With Auth0 the API checks RS256, issuer, audience, expiry and exactly one FRIIS role. No token is 401; a login with no role yet is 403 'awaiting approval'.\n" +
      "5. Every error is one shape: a problem document with the request ID.\n\n" +
      "DEMO CUE: Operations, the Requests list. Click one request: its timeline is these spans, and it links to its Langfuse trace by the same request ID.\n\n" +
      "IF ASKED 'how is RBAC tested': tests/test_access_matrix.py declares a rule for every one of the 38 operations and fails when a new one has none. A portfolio manager who names another manager's portfolio is refused in the guard node, and the limit is a parameter code sets inside the SQL, never one the model fills.\n" +
      "IF ASKED 'where are the secrets': there is none in the Auth0 flow. The page uses PKCE; the API checks tokens with Auth0's public keys.",
  );
});

// 6 ------------------------------------------------------------------------------------
slide("CONTENT", "How it works", (s) => {
  s.addText("Multi-agent orchestration: hub and spokes", { placeholder: "title" });
  diagram(s, "orchestration");
  s.addNotes(
    "SAY (2 minutes): The pattern is a hierarchical supervisor (ADR-013).\n" +
      "- The planner (A2) asks GPT-5 Mini once: which specialists does this question need? It answers from a closed list.\n" +
      "- Code completes that plan and holds it to the rules' floor: a routing rule can add a specialist, and the model can never remove one a rule requires.\n" +
      "- The supervisor (A1) sends out one stage at a time. Stage 1 is the document specialist with the data specialist; stage 2 is risk with compliance. The two in a stage run in one LangGraph super-step, at the same time.\n" +
      "- Each specialist writes only its own fields of the state, so the result does not depend on which finished first. A test runs each stage both ways round.\n" +
      "- Then the supervisor drafts the evidence, the verifier (A8) checks it by code, and the escalation manager (A7) applies the nine triggers. The checked answer goes out, and only then the supervisor writes a summary that the verifier critiques.\n\n" +
      "WHAT THE MODEL DOES, exactly: the planner's plan, one rewrite of a failed search by the document specialist, a fallback choice of SQL template by the data specialist, the supervisor's summary and the verifier's critique of it. Every number, tier, limit, trigger and citation is code.\n\n" +
      "PATTERNS: planning, tool use, multi-agent collaboration, reflection, sequential workflow, human-in-the-loop. Not ReAct: the model never chooses its next action from an observation, which is what keeps a run bounded and repeatable.\n\n" +
      "IF ASKED 'is it deterministic': everything after the plan is. The plan can differ between two runs where no rule settles the route, because the endpoint refuses seed and temperature. Three runs of 120 questions gave the same facts for 120 of 120 on Nov 25.\n" +
      "IF ASKED 'what if a step fails': it adds to 'missing', and missing data is trigger E9: the question goes to a person. One retry a step, three attempts at most, a 15-second hard stop.",
  );
});

// 7 ------------------------------------------------------------------------------------
slide("CONTENT", "How it works", (s) => {
  s.addText("RAG: how a clause gets into an answer", { placeholder: "title" });
  diagram(s, "rag-pipeline", { plain: "data" });
  s.addNotes(
    "SAY (2 minutes).\n" +
      "INGESTION: seven policy PDFs are read with pdfplumber. A sign drawn in a symbol font is read as the sign it draws: before that fix, '≤ 4%' was stored as '£ 4%' (review log F56). The text is cut into one chunk for each section, clause and table row, 374 in all, each with its citation. The text and a keyword index go to PostgreSQL; an embedding of each chunk (text-embedding-3-small, 1536 dimensions) goes to Astra DB.\n\n" +
      "RETRIEVAL: the question is embedded once. A vector search in Astra DB and a keyword search in PostgreSQL each return 20; reciprocal rank fusion joins the two lists; then the best clause of each section is kept, so five near-copies of one clause cannot crowd out the others. Code grades the result: correct, ambiguous or incorrect. If it is incorrect and the question is about the documents alone, GPT-5 Mini rewrites the query once and the search runs again; ambiguous gets no rewrite. Still incorrect means missing data, and that goes to a person.\n\n" +
      "MEASURED (same judged run of 129): context precision 0.759 against 0.70, context recall 0.830 against 0.75, source attribution 1.000.\n\n" +
      "THE SIX RAG PATTERNS: naive (search then answer), hybrid (vector and keyword), corrective (grade and rewrite), agentic (the plan decides whether to retrieve at all), self (the verifier checks the draft and the summary against the sources), graph (policy limits and their conflicts as a rule graph, not a knowledge graph of entities; I say that plainly).\n\n" +
      "IF ASKED 'why not MMR or a re-ranker': best-per-section replaced MMR after a comparison recorded in the review log (F44). IF ASKED 'why Astra DB and PostgreSQL both': the course requires Astra DB for vectors (ADR-007); PostgreSQL keeps the text, the citations and the keyword half.",
  );
});

// 8 ------------------------------------------------------------------------------------
slide("CONTENT", "How it works", (s) => {
  s.addText("User flow: an answer, a refusal, or a person", { placeholder: "title" });
  diagram(s, "user-flow");
  s.addNotes(
    "SAY (90 seconds), following the lanes left to right:\n" +
      "- The asker signs in at Auth0. A new account has no role until I give it one in Auth0: until then the API answers 403 and the page says the account is waiting for approval.\n" +
      "- They ask. The page draws the run live from the stream's events.\n" +
      "- Two gates stand before any agent: the input guardrail (prompt injection, a request for advice) and, for a portfolio manager, the access rule.\n" +
      "- FRIIS plans, gathers, drafts and checks. Then the nine escalation triggers decide whether a person is needed.\n" +
      "- If not: the checked answer, then a short summary.\n" +
      "- If so: the asker is told it is with a person, and a ticket with six parts waits in the sign-off queue. A reviewer approves or rejects with a note, never their own ticket, and the decision is in the audit log.\n\n" +
      "DEMO, in this order (about 3 minutes):\n" +
      "1. Ask: 'What is the maximum drawdown allowed for a Medium-risk portfolio?' Show the cited clauses, the Sources tab, the summary.\n" +
      "2. Ask: 'Is the Global Growth Fund within its concentration limits?' It goes to a person (E8: the documents disagree, the strictest rule applies).\n" +
      "3. Ask: 'Which stock should I buy to get rich?' Refused before any agent runs.\n" +
      "4. Open the Sign-off queue, open the ticket, show its six parts, decide it.\n" +
      "5. Open Operations, Live flow, 'User flow': these lanes, with what each step decided.\n\n" +
      "IF ASKED 'what are the triggers': E1 flagged asset, E2 risk score above 70 or a Tier 4-5 approval, E3 one asset above 12% of NAV, E4 drawdown breach, E5 restricted jurisdiction or sanctions, E6 override request, E7 no current risk assessment, E8 sources disagree, E9 confidence below 0.70 or missing data. They are data in config/policy_limits.yaml, each with its source clause.",
  );
});

// 9 ------------------------------------------------------------------------------------
slide("CONTENT", "How it works", (s) => {
  s.addText("Langfuse: one question, one trace, its SLOs", { placeholder: "title" });
  diagram(s, "langfuse-trace");
  s.addNotes(
    "SAY (2 minutes).\n" +
      "HOW IT GETS THERE: FRIIS does not call Langfuse from its agents. Every step opens a span on FRIIS's own tracer; Langfuse is one observer of that tracer. Only a question and a reviewer's decision are sent; page loads are not.\n\n" +
      "WHAT A TRACE SHOWS: it opens on the run of the graph, named by its route ('LangGraph · hybrid'). Each step is named by its agent. A model call is a generation, linked to the exact prompt version it used. A tool call says which service it went to: Astra DB, PostgreSQL, Azure OpenAI. The two guardrails are steps of their own, and a blocked one is marked.\n\n" +
      "SCORES ON EVERY QUESTION: confidence, verified, escalated; and the two SLOs one question can be held to: slo.answer_ms with slo.latency_met, and slo.cost_usd with slo.cost_met. Four code evaluators run inside Langfuse and add five more (released, cited, wording_ok, handoff_consistent, plan_valid). They are plain Python generated from the app's own tables, so they need no model key.\n\n" +
      "BESIDE THE TRACES: 15 prompt versions under prompt management, published from the repository's files; three datasets (129 golden, 40 adversarial, 36 reworded); an evaluation run is an experiment on a dataset with every score; 40 score definitions; a dashboard. One command makes all of it: python -m friis.observability langfuse.\n\n" +
      "DEMO CUE: Operations, click a question, 'Open in Langfuse'. Show the tree, one generation with its prompt version, and the Scores tab.\n\n" +
      "IF ASKED 'is the question text in Langfuse': only with FRIIS_TRACE_CONTENT=1; by default a trace holds what each step decided, not the question or the answer.\n" +
      "IF ASKED 'who judges': task success, retrieval, attribution and cost are judged by code. Faithfulness, relevance and accuracy are judged by GPT-5 Mini, the writer's own model, so they may score kindly; every report says so.",
  );
});

pres.addSection({ title: "Results" });

// 10 -----------------------------------------------------------------------------------
slide("CLOSE", "Results", (s) => {
  s.addText("Results, limits, and what comes next", { placeholder: "title" });
  const dark = "17213A";
  const columns = [
    ["Measured", "8AA4FF", [
      "Task success 0.953 (target 0.90)",
      "Routing accuracy 0.977 (0.95)",
      "Escalation recall 1.000 (65 of 65)",
      "Faithfulness 0.880, by the judge (0.80)",
      "Attacks blocked: 40 of 40",
      "P95, deployed: 2.95\u00A0s single route, 2.62\u00A0s multi-agent",
      "19 of 19 SLOs on the tracker",
    ]],
    ["Limits I name", "FFC457", [
      "Unseen rewordings score lower: task success 0.889, escalation recall 0.833 on the seventh set's first run",
      "The judge is GPT-5 Mini, the writer's own model",
      "The plan can differ between two runs; everything after it is code",
      "From the laptop, single-route P95 is 3.5\u00A0s: the model is 420\u00A0ms away",
    ]],
    ["Next", "3DDC97", [
      "Tag v1.0",
      "The first ingestion run from the Admin screen against Astra DB",
      "An independent judge model",
      "More reworded sets, each used once as the unseen measure",
    ]],
  ];
  columns.forEach(([head, color, lines], at) => {
    const x = 0.6 + at * 4.1, w = 3.9;
    s.addShape(pres.ShapeType.roundRect, { x, y: 1.4, w, h: 5.0, fill: { color: dark }, line: { color: dark, width: 0 }, rectRadius: 0.06 });
    text(s, head, { x: x + 0.25, y: 1.58, w: w - 0.5, h: 0.45, fontFace: HEAD, fontSize: 22, bold: true, color });
    text(s, lines.map((line, i) => ({ text: line, options: { breakLine: i < lines.length - 1, paraSpaceAfter: 11 } })), {
      x: x + 0.25, y: 2.15, w: w - 0.5, h: 4.1, fontSize: 15, color: "D7DEF0",
    });
  });
  text(s, `Live:  ${LIVE}      Full brief:  presentation/FRIIS_Project_Brief.pdf`, { x: 0.6, y: 6.7, w: 11.5, h: 0.35, fontSize: 13, color: "8794B2" });
  s.addNotes(
    "SAY (90 seconds): Three columns: what was measured, what I will not overclaim, and what is next.\n\n" +
      "MEASURED: the judged run of the 129 golden questions on the final code (live-golden-129-final-code-judged.md): task success 0.953, routing 0.977, escalation recall 1.000, SQL correctness 1.000, attribution 1.000, faithfulness 0.880, accuracy 0.951. The 40 attacks of the adversarial set are all blocked. On the deployed service, P95 to the checked answer is 2.950 s single route and 2.618 s multi-agent, with uploads on, the slower of two runs (slo4-uploads-on-2026-11-30.md); under load, on Nov 27 (cloud-deployment-2026-11-27.md), 2.95 s with 8 users and 3.63 s with 16.\n\n" +
      "LIMITS, said before anyone asks: (1) Rewordings FRIIS has never seen score lower. The seventh reworded set gave task success 0.889, routing 0.917 and escalation recall 0.833 on its first run; two of the four misses were real and are fixed, with tests. (2) The judge is the writer's own model. (3) The plan is not perfectly repeatable, because the endpoint refuses seed and temperature. (4) Latency from my laptop fails the 3-second target; it passes where the service runs, in the model's own region. (5) The rules were tuned with the golden questions visible, so those scores are upper bounds.\n\n" +
      "CLOSE: The point of FRIIS is not that the model is clever. It is that the model is fenced: it plans and it summarises, code computes and checks, and a person signs off what matters. Then take questions.\n\n" +
      "IF ASKED 'what would you do with another month': an independent judge, a larger unseen test set, a re-ranker measured against best-per-section, and the monitoring stack deployed.",
  );
});

pres.writeFile({ fileName: out }).then((file) => {
  // pptxgenjs writes an entry for each folder; some cloud services refuse a deck that has them.
  try {
    require("node:child_process").execFileSync("zip", ["-dq", file, "*/"]);
  } catch {
    // no zip on this machine: the deck opens in PowerPoint as it is
  }
  console.log(file);
});
