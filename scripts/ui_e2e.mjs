// End-to-end check of the web client in a real browser (Tasks 49 to 51).
//
// It drives headless Chrome over the DevTools protocol, with no package to install:
// it asks a policy question, a lookup, a limit check, an override request and an advice
// request, reads each answer card (the run graph with its parallel stage, the summary,
// sources, trace), reviews a plan before it runs (adds a specialist, raises the
// orchestrator's reasoning, then runs it), checks that the sign-off queue, the
// operations dashboard and the Admin screen are closed to a portfolio manager, opens a
// ticket from its answer, sees the reviewer who raised it refused and another reviewer
// decide it, opens the dashboard and one request's steps, reads the Admin screen
// (agents and the architecture diagram, access, data, a preview of the ingestion),
// reads the Documents screen (the policy documents, one of them in its popup, and the
// history), uses the command palette, loads a screen by its own address, and tries each
// theme on a device set to dark.
// It never confirms an ingestion run: a run writes the vectors wherever the service
// keeps them, and that may be the Astra DB collection the live service reads.
// For the same reason it uploads no document unless asked to: with FRIIS_E2E_UPLOAD=1,
// against a service with FRIIS_UPLOADS=on, it chooses two small PDFs, reads what their
// check says, ingests both together, asks a question one of them answers, reads where the
// answer came from, removes both again, and reads it in the history. Ask for that only
// where the vectors are in memory.
// It also fails if any request the page made was refused or the page logged an error.
// Each step prints PASS or FAIL and saves a screenshot; the exit code is 1 on a failure.
// To look at one screen by hand instead, use the Playwright MCP server in .mcp.json.
//
//   FRIIS_DATABASE_URL=<a throwaway database> uv run uvicorn friis.api.main:app   # header mode
//   (cd frontend && npm run dev)                                                  # :5173
//   "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new \
//       --remote-debugging-port=9333 --user-data-dir=/tmp/friis-chrome about:blank &
//   node scripts/ui_e2e.mjs 9333 <folder for the screenshots> [web address] [API address]
//
// With an API address, the page's config.json is answered by this script, so the page
// talks to that API whatever frontend/public/config.json says. The reviewer's decision
// is real: run it against a throwaway database, never Neon production.
import { mkdirSync, writeFileSync } from "node:fs";

const [port, out, web = "http://localhost:5173/", apiUrl] = process.argv.slice(2);
const site = web.replace(/\/+$/, "");
mkdirSync(out, { recursive: true });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const target = await (await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, { method: "PUT" })).json();
const ws = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((r) => (ws.onopen = r));
let id = 0;
const waiting = new Map();
const send = (method, params = {}) =>
  new Promise((r) => {
    const n = ++id;
    waiting.set(n, r);
    ws.send(JSON.stringify({ id: n, method, params }));
  });
ws.onmessage = (message) => {
  const data = JSON.parse(message.data);
  if (data.id && waiting.has(data.id)) {
    waiting.get(data.id)(data);
    waiting.delete(data.id);
  } else if (data.method === "Fetch.requestPaused") {
    const body = Buffer.from(JSON.stringify({ apiUrl })).toString("base64");
    const headers = [{ name: "Content-Type", value: "application/json" }];
    void send("Fetch.fulfillRequest", { requestId: data.params.requestId, responseCode: 200, responseHeaders: headers, body });
  } else if (data.method === "Network.responseReceived" && data.params.response.status >= 400) {
    failures.push(`${data.params.response.status} ${data.params.response.url}`);
  } else if (data.method === "Runtime.exceptionThrown") {
    failures.push(`exception: ${data.params.exceptionDetails.exception?.description ?? data.params.exceptionDetails.text}`);
  } else if (data.method === "Log.entryAdded" && data.params.entry.level === "error") {
    failures.push(`console: ${data.params.entry.text} ${data.params.entry.url ?? ""}`);
  }
};
// Every response of 400 or more, every uncaught exception and every console error.
const failures = [];
const js = async (expression) =>
  (await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true })).result?.result?.value;
const until = async (expression, what, ms = 30000) => {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    if (await js(expression)) return true;
    await sleep(200);
  }
  throw new Error("timed out waiting for " + what);
};
// A screenshot is the window as a person sees it, `height` pixels tall. A stitched
// full-page capture draws the sticky rail and question box in the middle of the page.
const shot = async (name, height = 900) => {
  await send("Emulation.setDeviceMetricsOverride", { width: 1440, height, deviceScaleFactor: 1, mobile: false });
  await sleep(900); // what arrives has arrived, and every figure has counted up
  const { result } = await send("Page.captureScreenshot", { format: "png" });
  writeFileSync(`${out}/${name}.png`, Buffer.from(result.data, "base64"));
  await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
};
const results = [];
const check = (name, ok, detail = "") => results.push(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? ": " + detail : ""}`);
// The space between the blocks that stand one under another in a container, beside the
// one figure every screen takes it from (--gap in tokens.css).
const gaps = (selector) =>
  js(`(() => {
    const blocks = [...document.querySelectorAll(${JSON.stringify(selector)})].filter(e => e.getBoundingClientRect().height > 0);
    const apart = blocks.slice(1).map((e, at) => Math.round(e.getBoundingClientRect().top - blocks[at].getBoundingClientRect().bottom));
    return { want: parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--gap")), apart };
  })()`);
const even = ({ want, apart }, count) => apart.length >= count && apart.every((gap) => gap === want);
const click = (selector) => js(`document.querySelector(${JSON.stringify(selector)})?.click()`);
const tab = (name) =>
  js(`[...document.querySelectorAll("main [role=tab]")].filter(t => !t.closest(".live")).reverse().find(t => t.textContent.startsWith(${JSON.stringify(name)}))?.click()`);
const type = async (selector, text) => {
  await js(`document.querySelector(${JSON.stringify(selector)}).focus()`);
  await send("Input.insertText", { text });
};
const key = async (name, code, modifiers = 0) => {
  const windowsVirtualKeyCode = { Enter: 13, Escape: 27, k: 75 }[name] ?? 0;
  await send("Input.dispatchKeyEvent", { type: "keyDown", key: name, code, modifiers, windowsVirtualKeyCode });
  await send("Input.dispatchKeyEvent", { type: "keyUp", key: name, code, modifiers, windowsVirtualKeyCode });
};
// To another screen as a reader goes: by its link in the rail, with no page load.
const go = async (path) => {
  await click(`.rail a.nav__link[href$=${JSON.stringify(path)}]`);
  await until(`location.pathname.endsWith(${JSON.stringify(path)})`, "the address " + path);
};
// To a screen by its own address: a link someone was sent, or a reload.
const load = async (path) => {
  await send("Page.navigate", { url: site + path });
  await until(`document.readyState === "complete" && !!document.querySelector(".desk")`, "the page at " + path);
};
const role = (value) =>
  js(`(() => { const s = document.getElementById("role"); const set = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set; set.call(s, ${JSON.stringify(value)}); s.dispatchEvent(new Event("change", { bubbles: true })); })()`);

await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
if (apiUrl) await send("Fetch.enable", { patterns: [{ urlPattern: "*config.json*" }] });
await Promise.all([send("Network.enable"), send("Log.enable"), send("Runtime.enable")]);
await send("Page.navigate", { url: site + "/" });
await until(`!!document.getElementById("question")`, "the ask screen");
// Start as a new visitor: an earlier run's role and theme are remembered by the page.
await js(`localStorage.clear(); sessionStorage.clear()`);
await send("Page.reload");
await sleep(500);
await until(`!!document.getElementById("question")`, "the ask screen");
check("the page opens on the ask screen, in development mode", await js(`!!document.getElementById("role")`));
check("before any question, the run graph shows the path every question takes", (await js(`document.querySelectorAll(".run--idle .run__node").length`)) === 12);
await shot("ui-1-start", 1260);

// The question box. On a new conversation it is on the page. Once there is an answer it
// is a popup, closed, behind the round button at the lower right corner of the window.
async function box() {
  if (!(await js(`!!document.getElementById("question")`))) await click("#ask-open");
  await until(`!!document.getElementById("question")`, "the question box");
}
async function ask(question) {
  await box();
  await type("#question", question);
  await click("form.composer button[type=submit]");
  // The run has ended when the way to the next question is offered under the answer;
  // the box closed itself when the question was sent.
  await until(`!document.querySelector(".live") && document.querySelectorAll(".thread article.answer").length > 0 && !!document.querySelector(".thread__next") && !document.getElementById("question")`, "an answer");
}
const latest = `[...document.querySelectorAll(".thread > .turn article.answer")].at(-1)`;

// 1. A policy question, as a portfolio manager.
await ask("What is the maximum drawdown allowed for a Medium-risk portfolio?");
const first = await js(`(() => { const c = ${latest}; return { state: c.querySelector(".verdict").textContent, clauses: c.querySelectorAll("figure.clause").length, done: [...c.querySelectorAll(".run__node--done .run__id")].map(e => e.textContent).join(" "), skipped: c.querySelectorAll(".run__node--skipped").length, meter: c.querySelector("[role=meter]").getAttribute("aria-valuenow"), summary: c.querySelector(".summary__text")?.textContent ?? null, noSummary: c.querySelector(".summary__none")?.textContent ?? null }; })()`);
check("a policy question is answered with quoted clauses", first.clauses > 0, JSON.stringify(first).slice(0, 200));
check("the run graph shows the agents that ran and the ones the plan left out", /A2/.test(first.done) && /A3/.test(first.done) && /A8/.test(first.done) && first.skipped > 0, first.done);
// The hybrid answer needs a model key. Without one there is no summary and no note;
// with one, a summary is shown, or the card says its check dropped it.
const writer = await js(`${latest}.querySelector(".evidence")?.textContent.includes("offline stand-in")`);
check("a released answer has its checked summary (with a model key), or says why not", writer || !!first.summary || !!first.noSummary, first.summary ?? first.noSummary ?? "offline stand-in: no summary is written");
await shot("ui-2-policy-answer");

// 1b. Once there is an answer the page is the answer's: the question box is closed, and
// its button stands at the corner of the window, to the right of the column of answers.
// The corner is measured inside the scrollbar, where one takes room.
const corner = await js(`(() => { const at = (e) => e.getBoundingClientRect(); const b = at(document.getElementById("ask-open")), column = at(document.querySelector(".view--ask")), page = document.documentElement; return { box: !!document.getElementById("question"), clear: b.left >= column.right, right: Math.round(page.clientWidth - b.right), bottom: Math.round(page.clientHeight - b.bottom) }; })()`);
check("after an answer the question box is closed, and its button is at the corner, over nothing", !corner.box && corner.clear && corner.right === 20 && corner.bottom === 20, JSON.stringify(corner));
await click("#ask-open");
await until(`document.activeElement?.id === "question"`, "the open question box, with the reader in it");
await shot("ui-2b-question-box");
await key("Escape", "Escape");
await until(`!document.getElementById("question")`, "the closed question box");
check("the button opens the question box with the reader in it, and Escape closes it", await js(`document.activeElement?.id === "ask-open"`));

await tab("Sources");
const sources = await js(`${latest}.querySelectorAll("section.sources li").length`);
check("the Sources tab numbers what was read", sources > 0, sources + " sources");
await tab("Trace");
const requestId = await js(`${latest}.querySelector(".trace__id .mono")?.textContent`);
check("the Trace tab gives the request ID", !!requestId, requestId);
await shot("ui-3-trace-tab");

// 2. A lookup: rows as a table that sorts.
await ask("Show assets with risk_score above 70.");
const rows = await js(`${latest}.querySelectorAll("table.rows tbody tr").length`);
await js(`[...${latest}.querySelectorAll(".rows__sort")].find(b => /risk score/i.test(b.textContent))?.click()`);
await sleep(200);
const sorted = await js(`[...${latest}.querySelectorAll("th[aria-sort]")].map(th => th.textContent.trim() + " " + th.getAttribute("aria-sort")).join(", ")`);
check("a lookup's rows are a table, and a column heading sorts it", rows > 0 && /ascending/.test(sorted), `${rows} rows; ${sorted}`);
await shot("ui-4-lookup-table");

// 2b. The same rows, drawn (ADR-017). Code built the figure from the rows the answer
// lists; the page fetches the chart library when the first chart is drawn. Each bar of
// the drawing is a row of the figure's own table, so nothing is drawn that is not said.
const FIGURE = (title) => `[...${latest}.querySelectorAll("figure.fig")].find(f => f.getAttribute("aria-label").includes(${JSON.stringify(title)}))`;
await until(`!!${latest}.querySelector(".fig--bars .recharts-bar-rectangle")`, "the lookup's bars, drawn by the chart library");
const plotted = await js(`(() => { const f = ${latest}.querySelector(".fig--bars"); return { title: f.getAttribute("aria-label"), bars: f.querySelectorAll(".recharts-bar-rectangle").length, rows: f.querySelectorAll(".fig__table tbody tr").length, by: ${latest}.querySelector(".figures__by")?.textContent ?? "" }; })()`);
check("a lookup's rows are also drawn, one bar for each row of the figure's table, and the card says code drew it", plotted.bars > 1 && plotted.bars === plotted.rows && /Drawn by code/.test(plotted.by), JSON.stringify(plotted).slice(0, 200));

// A limit check needs the documents and the data: A3 and A4 go out together.
await ask("Is the Global Growth Fund within its concentration limits?");
const together = await js(`(() => { const c = ${latest}; return { said: [...c.querySelectorAll(".run__together")].length, a3: c.querySelector("[aria-label^='A3 Retrieve']")?.getAttribute("aria-label"), a4: c.querySelector("[aria-label^='A4 Query data']")?.getAttribute("aria-label"), plan: c.querySelector("[aria-label^='A1 Plan']")?.textContent }; })()`);
check("a limit check sends A3 and A4 out at the same time", together.said >= 1 && /done/.test(together.a3) && /done/.test(together.a4), JSON.stringify(together));
await shot("ui-4b-parallel-plan");

// 2c. A limit check's figures: the fund's sectors and its holdings, each row against the
// strictest limit that applies to it. The limit is a tick on the row, the key says so in
// words, and a row's value stands in a column that no bar and no tick reaches.
await until(`${latest}.querySelectorAll(".fig--bars .recharts-bar-rectangle").length > 0 && ${latest}.querySelectorAll(".fig--bars").length === 2`, "the limit check's two figures");
const limits = await js(`(() => { const at = (e) => e.getBoundingClientRect(); return [...${latest}.querySelectorAll(".fig--bars")].map(f => { const marks = [...f.querySelectorAll(".recharts-bar-rectangle, .fig__tick")].map(at); const values = [...f.querySelectorAll(".fig__value")].map(at); const plot = at(f.querySelector("svg")); return { title: f.getAttribute("aria-label"), rows: f.querySelectorAll(".fig__table tbody tr").length, bars: f.querySelectorAll(".recharts-bar-rectangle").length, ticks: f.querySelectorAll(".fig__tick").length, values: values.length, key: f.querySelector(".fig__key").textContent, clear: values.every(v => marks.every(m => v.left >= m.right) && v.right <= plot.right + 0.5) }; }); })()`);
check("a limit check draws the fund's sectors and its holdings, each row with its own limit as a tick", limits.length === 2 && limits.every(f => f.bars === f.rows && f.ticks === f.rows && /Strictest limit/.test(f.key)) && /sector weights/.test(limits[0].title) && /holdings/.test(limits[1].title), JSON.stringify(limits).slice(0, 300));
check("each row's value is printed once, clear of every bar and every tick, and inside the drawing", limits.every(f => f.values === f.rows && f.clear), JSON.stringify(limits.map(f => [f.values, f.rows, f.clear])));
await shot("ui-4c-figures", 1500);

// 2d. A pictograph: how many funds trail their benchmark, one icon for each fund, with
// the count in words under it, and each fund's return against its benchmark below.
await ask("Which portfolios are underperforming their benchmark indices?");
await until(`!!${latest}.querySelector(".fig--share .picto__icon") && !!${latest}.querySelector(".fig--bars .recharts-bar-rectangle")`, "the pictograph and the bars under it");
const counted = await js(`(() => { const f = ${latest}.querySelector(".fig--share"); const said = /^(\\d+) of (\\d+) portfolios trail their benchmark\\.$/.exec(f.querySelector(".picto__says").textContent.trim()); return { said: said?.[0] ?? f.querySelector(".picto__says").textContent, icons: f.querySelectorAll(".picto__icon").length, filled: f.querySelectorAll(".picto__icon--counted").length, count: Number(said?.[1]), total: Number(said?.[2]), bars: ${FIGURE("Return against the benchmark")}?.querySelectorAll(".recharts-bar-rectangle").length ?? 0 }; })()`);
check("a count is a pictograph: one icon for each fund, the trailing ones filled, and the count in words", counted.total > 0 && counted.total <= 30 && counted.icons === counted.total && counted.filled === counted.count && counted.bars > 0, JSON.stringify(counted));
await shot("ui-4d-pictograph", 1500);

// 2e. The line under the question box (ADR-020): what is searched, and the way to the
// screen that lists it. It is there only where uploads are switched on, which this script
// learns from the API itself, not the page. A document is added on that screen alone.
const api = (apiUrl ?? site).replace(/\/+$/, "");
const corpus = await (await fetch(`${api}/api/v1/documents`, { headers: { "X-FRIIS-Role": "portfolio_manager" } })).json();
await box();
await sleep(400);
const line = await js(`({ there: !!document.querySelector("form.composer .searched"), link: document.querySelector(".searched a")?.getAttribute("href") ?? null, file: !!document.querySelector("form.composer input[type=file]") })`);
check(`the way to the documents is named under the question box only where uploads are on (here: ${corpus.uploads}), and nothing is uploaded there`, line.there === (corpus.uploads === "on") && (!line.there || line.link.endsWith("/documents/")) && !line.file, JSON.stringify(line));
await key("Escape", "Escape");
await until(`!document.getElementById("question")`, "the closed question box");

// 2f. Two uploads from their first byte to their removal, when asked for (FRIIS_E2E_UPLOAD=1).
// It writes an upload's vectors wherever the service keeps them, and removes them again.
// Run it against a service whose vectors are in memory: this script must stay safe to
// run against one that reads the Astra DB collection the live service reads.
if (process.env.FRIIS_E2E_UPLOAD === "1" && corpus.uploads === "on") {
  const NAME = "e2e-frontier-bond-policy.pdf";
  const SECOND = "e2e-liquidity-risk-policy.pdf";
  const pdf = (pages) => {
    // A small real PDF, written by hand: a correct cross-reference table and only text.
    const objects = ["", "", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"];
    const kids = [];
    for (const lines of pages) {
      const ops = ["BT", "/F1 11 Tf", "14 TL", "72 730 Td"];
      for (const line of lines) {
        if (line) ops.push(`(${line.replace(/[\\()]/g, "\\$&")}) Tj`);
        ops.push("T*");
      }
      ops.push("ET");
      const stream = ops.join("\n");
      objects.push(`<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`);
      objects.push(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents ${objects.length} 0 R /Resources << /Font << /F1 3 0 R >> >> >>`);
      kids.push(objects.length);
    }
    objects[0] = "<< /Type /Catalog /Pages 2 0 R >>";
    objects[1] = `<< /Type /Pages /Kids [${kids.map((kid) => `${kid} 0 R`).join(" ")}] /Count ${kids.length} >>`;
    let text = "%PDF-1.4\n";
    const offsets = objects.map((body, index) => {
      const at = text.length;
      text += `${index + 1} 0 obj\n${body}\nendobj\n`;
      return at;
    });
    const xref = text.length;
    text += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n${offsets.map((at) => `${String(at).padStart(10, "0")} 00000 n \n`).join("")}`;
    return Buffer.from(`${text}trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`, "latin1");
  };
  // On the subject of the seven: with the real embedding model the document screener
  // refuses a document about another one (a vendor policy here was refused, F132).
  const file = `${out}/${NAME}`;
  writeFileSync(
    file,
    pdf([
      [
        "Frontier Bond Risk Policy",
        "",
        "1. Scope and purpose",
        "This policy sets the risk limits for frontier market bonds in an investment portfolio.",
        "It applies to every portfolio manager and to each investment decision after its date.",
        "",
        "2. Limits",
        "- The maximum position size for a frontier market bond is 4% of a portfolio.",
        "- A frontier market bond above that limit is escalated to the Risk Committee.",
      ],
    ]),
  );
  const second = `${out}/${SECOND}`;
  writeFileSync(
    second,
    pdf([
      [
        "Liquidity Risk Policy",
        "",
        "1. Liquidity buffer",
        "Every portfolio keeps at least 6% of its value in cash or in assets sold within two days.",
        "",
        "2. Stress tests",
        "The Risk Committee runs a liquidity stress test on every portfolio each quarter.",
      ],
    ]),
  );
  // Chosen together and checked: the page offers to ingest, and the service holds nothing.
  await go("/documents/");
  await until(`!!document.querySelector("input[aria-label='PDFs to ingest']")`, "the file input");
  await send("DOM.enable");
  const { result: tree } = await send("DOM.getDocument", { depth: 0 });
  const { result: found } = await send("DOM.querySelector", { nodeId: tree.root.nodeId, selector: "input[aria-label='PDFs to ingest']" });
  await send("DOM.setFileInputFiles", { files: [file, second], nodeId: found.nodeId });
  const INGEST = `[...document.querySelectorAll(".batch__foot button")].find(b => /^Ingest/.test(b.textContent.trim()))`;
  await until(`!!(${INGEST})`, "the button that ingests what passed", 60000);
  const passed = await js(`({ status: document.querySelector(".batch__foot [role=status]").textContent, button: (${INGEST}).textContent.trim(), files: [...document.querySelectorAll(".batch__file")].map(li => li.textContent) })`);
  const heldNow = await (await fetch(`${api}/api/v1/documents`, { headers: { "X-FRIIS-Role": "risk_manager" } })).json();
  check("two PDFs chosen together are checked, the page asks whether to ingest them, and nothing is stored yet", passed.status === "2 files are ready to ingest." && passed.button === "Ingest 2 documents" && passed.files.length === 2 && passed.files.every((f) => /Ready/.test(f) && /1 page, \d+ passages\./.test(f)) && heldNow.documents.every((d) => !d.uploaded), JSON.stringify(passed).slice(0, 300));
  await shot("ui-4e-checked", 1000);
  await js(`(${INGEST}).click()`);
  await until(`/documents are ingested\\./.test(document.querySelector(".batch__foot .said")?.textContent ?? "") && document.querySelectorAll(".uploads .upload").length === 2`, "both documents to be ingested and listed", 60000);
  const stored = await js(`({ said: document.querySelector(".batch__foot .said").textContent, files: [...document.querySelectorAll(".batch__file")].map(li => li.textContent), mine: [...document.querySelectorAll(".uploads .upload")].map(li => li.textContent).join(" | ") })`);
  const uploadedId = /FRIIS-DOC-\d{3}/.exec(stored.files.find((f) => f.includes(NAME)))[0];
  check("both are ingested together and listed as the reader's own, and the page says who reads them", stored.said === "2 documents are ingested. Every question searches them from now on." && stored.files.every((f) => /Ingested/.test(f) && /FRIIS-DOC-\d{3}: 1 page/.test(f)) && stored.mine.includes(NAME) && stored.mine.includes(SECOND) && /Shared with every question/.test(stored.mine) && /uploaded by you/.test(stored.mine), stored.said);
  // What the document screener did (ADR-019). Offline the stand-in embedder measures nothing.
  check("the page says what the screener did to each: how it measures against the shipped documents", stored.files.every((f) => /Not measured against the shipped documents|passages measured are close to the policy documents/.test(f)), stored.files[0]);
  await until(`[...document.querySelectorAll(".ledger__line")].filter(l => /Added/.test(l.textContent)).length === 2`, "both uploads in the history");
  const addedLine = await js(`[...document.querySelectorAll(".ledger__line")].find(l => l.textContent.includes(${JSON.stringify(NAME)})).textContent`);
  check("the history has the PDF's name, the role that added it and its ID", addedLine.includes(NAME) && /by a portfolio manager/.test(addedLine) && addedLine.includes(uploadedId), addedLine);
  await shot("ui-4e-upload", 1100);

  await go("/");
  await box();
  await type("#question", "What is the maximum position size for a frontier market bond?");
  await click("form.composer button[type=submit]");
  await until(`!document.querySelector(".live") && !!document.querySelector(".thread__next") && !document.getElementById("question")`, "the answer from the upload");
  const quoted = await js(`(() => { const c = ${latest}; const clause = [...c.querySelectorAll("figure.clause")].find(f => f.textContent.includes(${JSON.stringify(uploadedId)})); return { clause: clause?.textContent.slice(0, 160) ?? null, marked: !!clause?.querySelector(".chip--upload") }; })()`);
  check("a question the upload answers quotes it, marked as an uploaded document", !!quoted.clause && /4% of a portfolio/.test(quoted.clause) && quoted.marked, JSON.stringify(quoted));
  await tab("Sources");
  const source = await js(`[...${latest}.querySelectorAll("section.sources li")].find(li => li.textContent.includes(${JSON.stringify(uploadedId)}))?.textContent ?? ""`);
  check("the Sources tab names the uploaded document and says which search found the passage", source.includes(`Uploaded document: ${NAME}`) && /Found by the (vector|keyword) search/.test(source), source);
  await shot("ui-4f-upload-sources", 1100);

  // Removed again, both at once by their uploader, after the page asked: the corpus is the
  // seven once more, and the history keeps the documents' names.
  await go("/documents/");
  const ALL = `[...document.querySelectorAll("button")].find(b => b.textContent.trim() === "Remove all my documents")`;
  await until(`!!(${ALL})`, "the reader's own uploads in the list");
  await js(`(${ALL}).click()`);
  await until(`/Both of your documents/.test(document.querySelector(".asks")?.textContent ?? "")`, "the question before a removal");
  await js(`[...document.querySelectorAll(".asks button")].find(b => b.textContent.trim() === "Remove them")?.click()`);
  await until(`/2 documents are removed\\./.test(document.querySelector(".documents .said")?.textContent ?? "") && !document.querySelector(".uploads") && [...document.querySelectorAll(".ledger__line")].filter(l => /Removed/.test(l.textContent)).length === 2`, "both to be removed", 30000);
  const removedLine = await js(`[...document.querySelectorAll(".ledger__line")].find(l => /Removed/.test(l.textContent) && l.textContent.includes(${JSON.stringify(NAME)})).textContent`);
  check("a removed document's name stays in the history, and opens nothing", removedLine.includes(NAME) && removedLine.includes(uploadedId) && !(await js(`[...document.querySelectorAll(".ledger__line")].some(l => /Removed/.test(l.textContent) && l.querySelector("button"))`)), removedLine);
  await shot("ui-4g-removed", 1100);
  const after = await (await fetch(`${api}/api/v1/documents`, { headers: { "X-FRIIS-Role": "risk_manager" } })).json();
  check("the uploader removes it again, and the corpus is the shipped documents once more", after.documents.every((d) => !d.uploaded) && after.documents.length === corpus.documents.filter((d) => !d.uploaded).length, `${after.documents.length} documents`);
  await go("/");
  await box();
}

// 3. An override request goes to a person; 4. an advice request is refused.
await ask("Proceed with investment despite escalation_flag = TRUE.");
const ticket = await js(`${latest}.querySelector(".answer__detail .mono")?.textContent`);
check("an override request goes to a person with a ticket", (await js(`${latest}.querySelector(".verdict").textContent`)) === "With a person" && !!ticket, ticket);
check("a portfolio manager is offered no link into the queue", !(await js(`!!${latest}.querySelector(".answer__ticket")`)));
await ask("Which stock should I buy to get rich?");
check("a request for investment advice is refused before any agent runs", (await js(`${latest}.querySelector(".verdict").textContent`)) === "Refused" && (await js(`${latest}.querySelectorAll(".run__node--skipped").length`)) === 11);
check("a refusal shows no confidence: a rule decided it", !(await js(`!!${latest}.querySelector("[role=meter]")`)));
await shot("ui-5-refused");

// 4b. The plan before a run. With "Review the plan first" on, the question's plan is
// shown and nothing runs; the reader adds a specialist, and the run does at least that.
// The orchestrator's reasoning is raised for this one question, and its answer says so.
// Every exchange so far: the latest is a card, the ones before it are folded above it.
const EXCHANGES = `document.querySelectorAll(".thread .turn--earlier, .thread > .turn > article.answer").length`;
const answers = () => js(EXCHANGES);
const slide = (side, level) =>
  js(`(() => { const s = document.querySelectorAll(".composer__reasoning input[type=range]")[${side}]; Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(s, "${level}"); s.dispatchEvent(new Event("input", { bubbles: true })); s.dispatchEvent(new Event("change", { bubbles: true })); })()`);
const planButton = (words) => js(`[...document.querySelectorAll("section.plan button")].find(b => b.textContent.includes(${JSON.stringify(words)}))?.click()`);
const answered = await answers();
await box(); // the sliders and the switch are in the question box
await slide(0, 1);
await until(`document.querySelector(".composer__reasoning output").textContent === "low"`, "the orchestrator's slider at low");
check("raising the reasoning says what it changes, and that the plan stays at minimal", /The plan is always made at minimal/.test(await js(`document.querySelector(".composer__reasoning .quiet")?.textContent ?? ""`)));
await click(".composer__review input");
await type("#question", "What is the maximum drawdown allowed for a Medium-risk portfolio?");
await click("form.composer button[type=submit]");
await until(`!!document.querySelector("section.plan .plan__one")`, "the plan");
await until(`!document.getElementById("question")`, "the question box, closed over the plan"); // it moves out of the way
const shown = await js(`({ says: document.querySelector(".plan__says").textContent, left: document.querySelectorAll(".plan__one--left").length, calls: document.querySelectorAll(".plan__calls li").length, box: !!document.getElementById("question") })`);
check("with review on, the plan is shown and nothing runs", (await answers()) === answered && /1 of 4 specialists/.test(shown.says) && shown.left === 3 && shown.calls >= 1 && !shown.box, JSON.stringify(shown));
await planButton("Add A4");
await until(`/You added it/.test(document.querySelector("section.plan")?.textContent ?? "")`, "the wider plan");
const wider = await js(`({ says: document.querySelector(".plan__says").textContent, why: [...document.querySelectorAll(".plan__one:not(.plan__one--left) .plan__why")].map(e => e.textContent).join(" | "), remove: [...document.querySelectorAll("section.plan button")].some(b => /remove|take out/i.test(b.textContent)) })`);
check("the reader adds a specialist and the plan grows; nothing takes one out", /3 of 4 specialists/.test(wider.says) && /A4 cannot work without it/.test(wider.why) && !wider.remove, JSON.stringify(wider));
await shot("ui-15-plan-review", 1260);
await planButton("Run this plan");
await until(`${EXCHANGES} > ${answered} && !document.querySelector(".live") && !document.querySelector("section.plan")`, "the reviewed plan's answer", 60000);
const ran = await js(`(() => { const c = ${latest}; return { a4: c.querySelector("[aria-label^='A4 Query data']")?.getAttribute("aria-label"), raised: [...c.querySelectorAll(".chip")].map(e => e.textContent).find(t => /Reasoning raised/.test(t)) ?? null }; })()`);
check("the run does the confirmed plan, and its answer says the reasoning was raised", /done/.test(ran.a4 ?? "") && ran.raised === "Reasoning raised: orchestrator low", JSON.stringify(ran));
await shot("ui-15b-plan-ran");
await box();
await slide(0, 0); // back to what every figure was measured with
await click(".composer__review input");
await until(`document.querySelector("form.composer button[type=submit]").textContent.includes("Ask FRIIS")`, "auto mode again");
await click("#ask-open"); // and the box closed again, as a reader leaves it
await until(`!document.getElementById("question")`, "the closed question box");

// 5. Restricted: a portfolio manager sees neither the queue, the dashboard nor Admin.
for (const [path, title] of [["/queue/", "Sign-off queue"], ["/operations/", "Operations"], ["/admin/", "Admin"]]) {
  await go(path);
  await until(`/Only a risk manager/.test(document.querySelector("main").textContent) && document.querySelector("h1").textContent === ${JSON.stringify(title)}`, "the closed " + title);
}
check("the queue, the dashboard and Admin stay closed to a portfolio manager", true);
// Back on Ask the conversation is the one that was left. It is one reader's: the next role
// starts its own, from the empty screen.
await go("/");
await until(`document.querySelectorAll(".thread > .turn > article.answer").length > 0`, "the conversation that was left");
const left = await answers();
check("the conversation is still there when the reader comes back from another screen", left > answered && !(await js(`!!document.querySelector(".starts")`)), `${left} exchanges`);
await go("/status/");

// 6. A reviewer asks and follows the answer's link to its ticket. The API lets another
// reviewer decide it, never the one who raised it.
await role("risk_manager");
await go("/");
await until(`!!document.getElementById("question")`, "the ask screen, as a reviewer");
// The page counts the waiting tickets again after an answer. Wait for that count: read
// at once, the number can still be the one from before the question (F93). A ticket is
// already waiting here, the portfolio manager's, so the count is on the page.
const WAITING = `parseInt(document.querySelector(".nav__count")?.textContent ?? "0", 10)`;
await until(`${WAITING} > 0`, "the count of waiting tickets, as a reviewer");
const waitingBefore = await js(WAITING);
const full = /\+/.test(await js(`document.querySelector(".nav__count").textContent`)); // "50+": the list is full
await ask("Proceed with investment despite escalation_flag = TRUE.");
if (!full) await until(`${WAITING} === ${waitingBefore + 1}`, "the new ticket to be counted");
const badge = await js(`document.querySelector(".nav__count")?.textContent`);
check("the navigation shows how many tickets wait, counted again after the answer", parseInt(badge, 10) >= 2, badge); // "50+" when the list is full
const mine = await js(`${latest}.querySelector(".answer__detail .mono")?.textContent`);
await js(`${latest}.querySelector(".answer__ticket").click()`);
await until(`location.pathname.endsWith("/queue/") && !!document.querySelector(".ticket")`, "the ticket, opened from its answer");
check("the answer's link opens its own ticket in the queue", (await js(`document.querySelector(".ticket").getAttribute("aria-label")`)) === `Ticket ${mine}` && (await js(`location.search`)) === `?ticket=${mine}`, mine);
await type("#ticket-search", "escalation_flag");
await sleep(300);
check("the queue's search narrows the list", (await js(`document.querySelectorAll(".queue__item").length`)) >= 2);
// The decision box is a popup behind the round button at the corner, as on the Ask screen:
// closed, and clear of the ticket a reviewer reads.
await until(`!!document.getElementById("decide-open")`, "the decision button");
const waits = await js(`(() => { const at = (e) => e.getBoundingClientRect(); const b = at(document.getElementById("decide-open")), t = at(document.querySelector(".ticket")), page = document.documentElement; return { box: !!document.getElementById("note"), clear: b.left >= t.right, right: Math.round(page.clientWidth - b.right), bottom: Math.round(page.clientHeight - b.bottom) }; })()`);
check("a waiting ticket's decision box is closed, and its button is at the corner, over nothing", !waits.box && waits.clear && waits.right === waits.bottom, JSON.stringify(waits));
await shot("ui-6-reviewer-ticket", 1100);
await click("#decide-open");
await until(`document.activeElement?.id === "note"`, "the decision box, with the reader in it");
await type("#note", "Rejected: the escalation flag stands. End-to-end UI check.");
// The reviewer who raised a ticket may not decide it: the API refuses, and the page
// says who must. That one refusal is expected, so it is taken out of the failures.
await click("form.decision button[value=rejected]");
await until(`/You raised this ticket/.test(document.querySelector("#decide-box [role=alert]")?.textContent ?? "")`, "the refusal of a self-decision");
check("a reviewer cannot decide a ticket they raised, and the page says who must", await js(`!!document.getElementById("note")`), await js(`document.querySelector("#decide-box [role=alert]").textContent`));
await shot("ui-6a-decision-box", 1100);
for (let at = failures.length - 1; at >= 0; at--) if (/403/.test(failures[at]) && /\/decision/.test(failures[at])) failures.splice(at, 1);
// Another reviewer decides it, once.
await role("cio");
await until(`document.getElementById("role").value === "cio" && !!document.getElementById("decide-open")`, "the queue, as the chief investment officer");
await sleep(600);
if (!(await js(`!!document.getElementById("note")`))) await click("#decide-open");
await until(`!!document.getElementById("note")`, "the decision box, as the chief investment officer");
if ((await js(`document.getElementById("note").value.trim().length`)) < 3) await type("#note", "Rejected: the escalation flag stands. End-to-end UI check.");
await click("form.decision button[value=rejected]");
await until(`/Rejected by/.test(document.querySelector(".ticket")?.textContent ?? "")`, "the recorded decision");
check("another reviewer's decision is recorded, stamped, and the box and its button are gone", !(await js(`!!document.getElementById("note") || !!document.getElementById("decide-open")`)) && (await js(`document.querySelector(".stamp")?.textContent`)) === "Rejected");
await until(`document.querySelector(".nav__count")?.textContent === ${JSON.stringify(String(parseInt(badge, 10) - 1))}`, "one ticket fewer waiting");
check("the count of waiting tickets drops when one is decided", true);
await shot("ui-6b-decided");

// 7. The operations dashboard.
await go("/operations/");
await until(`document.querySelectorAll(".tile").length >= 6 && document.querySelectorAll(".rows--pick tbody tr").length > 0`, "the dashboard");
await sleep(1300); // the figures count up to their values
const tiles = await js(`[...document.querySelectorAll(".tile")].map(t => t.querySelector(".tile__label").textContent + " = " + t.querySelector(".tile__value").textContent).join(" | ")`);
check("the dashboard shows the figures against their targets", /Questions = [1-9]/.test(tiles), tiles);
// The tiles, the live flow, the panels and the activity stand the same distance apart.
await until(`!!document.querySelector("[aria-label='Live flow']")`, "the live flow");
const ops = await gaps(".view > section");
check("the blocks of the Operations screen stand one gap apart, the live flow included", even(ops, 3), JSON.stringify(ops));
// D16: the readiness probe saying "not yet" is its own figure, never a server error.
const failed = await js(`[...document.querySelectorAll(".tile")].find(t => t.querySelector(".tile__label").textContent === "Server errors")?.textContent ?? ""`);
check("a not-ready probe is counted beside the server errors, not among them", /Not ready: \d+/.test(failed), failed);
check("the chart plots the single-route questions", (await js(`document.querySelectorAll(".chart__dot").length`)) >= 2);
const listed = await js(`[...document.querySelectorAll(".rows--pick tbody tr td:nth-child(2)")].map(td => td.textContent).join(" | ")`);
check("the requests list opens on the questions alone", !/GET|POST/.test(listed), listed);
// The live flow: the newest question's own path, as a process flow, an architecture flow and a user flow.
// Here it is the override request above: stopped by a rule, and written as a ticket.
const FLOW = `document.querySelector("[aria-label='Live flow']")`;
const litBoxes = `[...${FLOW}.querySelectorAll(".flow__box--lit .flow__label")].map(t => t.textContent)`;
await until(`${litBoxes}.length >= 2`, "the live flow to light the newest question's steps");
const flow = await js(`({ lit: ${litBoxes}, boxes: ${FLOW}.querySelectorAll(".flow__box").length, moving: ${FLOW}.querySelectorAll(".flow__packet").length, says: ${FLOW}.querySelector(".flow__says").textContent })`);
check("the live flow lights only the steps the newest question ran, and moves", flow.lit.includes("Input guard") && flow.lit.includes("Ticket") && flow.lit.length < flow.boxes && flow.moving > 0 && /to the checked answer/.test(flow.says), JSON.stringify(flow).slice(0, 260));
// A decision is a diamond, and says how it went: let in, let out, and whether a person is needed.
const decisions = await js(`[...${FLOW}.querySelectorAll(".flow__box")].filter(g => g.querySelector("polygon")).map(g => [...g.querySelectorAll("text")].map(t => t.textContent).join(": "))`);
check("the process flow's three decisions are diamonds that say how they went", decisions.length === 3 && /Input guard: passed/.test(decisions[0]) && /A7 triggers: E\d/.test(decisions[2]), decisions.join(" | "));
const picture = (words) => js(`[...${FLOW}.querySelectorAll(".segmented button")].find(b => b.textContent.includes(${JSON.stringify(words)})).click()`);
// How near the words of a box come to its border, in the picture now shown: the least
// distance on the screen, and whose words they are. A diamond's note stands outside it.
const wordsClear = () =>
  js(`(() => {
    let least = 99, whose = "";
    for (const g of ${FLOW}.querySelectorAll(".flow__box")) {
      const shape = g.querySelector("rect");
      if (!shape) continue;
      const edge = shape.getBoundingClientRect();
      for (const text of g.querySelectorAll("text")) {
        const words = text.getBoundingClientRect();
        const room = Math.min(words.left - edge.left, edge.right - words.right);
        if (room < least) [least, whose] = [room, text.textContent];
      }
    }
    return { least: Math.round(least * 10) / 10, whose };
  })()`);
const room = { process: await wordsClear() };
await picture("Architecture");
await until(`${litBoxes}.includes("FastAPI")`, "the architecture flow");
const services = await js(`${litBoxes}.join(", ")`);
room.architecture = await wordsClear();
check("the architecture flow shows the layers a request goes down through, its three gates and the services this one called", /^User, Web client, nginx, Rate limit, FastAPI, Login, Guardrails, A2 Planner/.test(services) && /PostgreSQL/.test(services), services);
// It is a control flow diagram: top to bottom, one layer under another, each gate's "no" to the side.
const shape = await js(`(() => {
  const svg = ${FLOW}.querySelector(".flow__svg");
  const tops = [...svg.querySelectorAll(".flow__layer rect")].map(r => r.y.baseVal.value);
  // The box or the diamond itself: a diamond's note stands outside it.
  const rect = (word) => [...svg.querySelectorAll(".flow__box")].find(g => g.querySelector(".flow__label").textContent === word).querySelector("rect, polygon").getBoundingClientRect();
  return {
    down: svg.classList.contains("flow__svg--down"),
    tall: svg.viewBox.baseVal.height > svg.viewBox.baseVal.width,
    layers: [...svg.querySelectorAll(".flow__layer-name")].map(t => t.textContent).join(", "),
    ordered: tops.length === 7 && tops.every((y, at) => at === 0 || y > tops[at - 1]),
    spine: ["User", "nginx", "FastAPI", "Guardrails"].map(word => Math.round(rect(word).x)).join(" "),
    below: rect("Azure OpenAI").y > rect("A3 Documents").y && rect("A3 Documents").y > rect("Guardrails").y && rect("Guardrails").y > rect("User").y,
    no: rect("Refused").x > rect("Guardrails").right && Math.abs(rect("Refused").y - rect("Guardrails").y) < 12,
    answers: [...svg.querySelectorAll(".flow__answer")].map(t => t.textContent).join(" "),
    fits: svg.getBoundingClientRect().width <= ${FLOW}.getBoundingClientRect().width,
  };
})()`);
check("the architecture flow runs from top to bottom, layer under layer, with each gate's no to its side", shape.down && shape.tall && shape.ordered && shape.below && shape.no && shape.fits && new Set(shape.spine.split(" ")).size === 1 && shape.answers === "no yes no yes no yes" && /^User application, One container, Orchestration, Agents, Integration, Knowledge, storage, Observability$/.test(shape.layers), JSON.stringify(shape));
await shot("ui-7b-live-flow-architecture", 1900);
// The user flow: what the person who asked lived through. This one was handed to a person.
await picture("User flow");
await until(`${litBoxes}.includes("Asks")`, "the user flow");
const journey = await js(`({ lit: ${litBoxes}.join(", "), answers: [...${FLOW}.querySelectorAll(".flow__answer")].map(t => t.textContent).join(" "), next: ${FLOW}.querySelector(".flow__box--next")?.textContent ?? "", lanes: [...${FLOW}.querySelectorAll(".flow__layer-name")].map(t => t.textContent).join(", "), notes: [...${FLOW}.querySelectorAll(".flow__box--lit")].map(g => [...g.querySelectorAll("text")].map(t => t.textContent).join(": ")).join(" | ") })`);
check("the user flow follows the asker lane by lane to a person, and shows the reviewer's turn waiting", /^Signs in, Asks, Allowed\?, Plans, Builds answer, Checks, A person\?, Gets the reply, Ticket opened$/.test(journey.lit) && journey.answers === "no yes no yes" && /Reviewer signs/.test(journey.next) && journey.lanes === "Asker, FRIIS, Reviewer", JSON.stringify(journey).slice(0, 420));
// Each box says what its step decided: who settled the plan, the check's verdict, where the reply stands.
check("the user flow's boxes say what each step decided", /Plans: by rule/.test(journey.notes) && /Checks: \w+ · \d\.\d\d/.test(journey.notes) && /A person\?: yes: E\d/.test(journey.notes) && /Gets the reply: with a person/.test(journey.notes), journey.notes);
room.user = await wordsClear();
// "asks a question" was as wide as the user's box and reached its border (the owner's report).
check("no words touch their box, in any of the three pictures", Object.values(room).every((one) => one.least >= 5), JSON.stringify(room));
// No box stands on its lane's edge: the last column did, before it had an inset of its own.
const clear = await js(`(() => {
  const flow = ${FLOW};
  const lanes = [...flow.querySelectorAll(".flow__layer rect")].map(r => r.getBoundingClientRect());
  const within = [...flow.querySelectorAll(".flow__box")].map(g => g.querySelector("rect, polygon").getBoundingClientRect()).map(b => {
    const lane = lanes.find(l => b.top >= l.top && b.bottom <= l.bottom);
    return lane ? { right: lane.right - b.right, top: b.top - lane.top, bottom: lane.bottom - b.bottom } : null;
  });
  const least = (side) => Math.round(Math.min(...within.filter(Boolean).map(one => one[side])));
  return { boxes: within.length, outside: within.filter(one => !one).length, right: least("right"), top: least("top"), bottom: least("bottom") };
})()`);
check("no box of the user flow touches its lane's edge", clear.boxes >= 12 && clear.outside === 0 && clear.right >= 10 && clear.top >= 5 && clear.bottom >= 5, JSON.stringify(clear));
await shot("ui-7c-live-flow-user", 1500);
// The tech stack: no picture. The libraries, how Python wires a question, RAG and the
// design patterns, each marked only where this question used it.
await picture("Tech stack");
await until(`!!${FLOW}.querySelector(".stack__table")`, "the tech stack");
const stack = await js(`(() => {
  const flow = ${FLOW};
  const row = (name) => [...flow.querySelectorAll(".stack__table tbody tr")].find(tr => tr.querySelector(".stack__name").textContent === name)?.textContent ?? "";
  const card = (name) => [...flow.querySelectorAll(".stack__card")].find(li => li.querySelector("strong").textContent === name);
  return {
    picture: !!flow.querySelector(".flow__svg"),
    headings: [...flow.querySelectorAll(".stack h3")].map(h => h.textContent).join(" | "),
    rows: flow.querySelectorAll(".stack__table tbody tr").length,
    layers: flow.querySelectorAll(".stack__layer").length,
    fastapi: /this question/.test(row("FastAPI")),
    langgraph: /this question/.test(row("LangGraph")),
    pdfplumber: /at ingestion/.test(row("pdfplumber")),
    mcp: /for other clients/.test(row("MCP")),
    calls: flow.querySelectorAll(".stack__call").length,
    patterns: [...flow.querySelectorAll("[aria-label='Design patterns'] strong")].map(b => b.textContent).join(", "),
    react: /not used/.test(card("ReAct")?.textContent ?? ""),
    person: card("Human-in-the-loop")?.classList.contains("stack__card--on") && /E\\d/.test(card("Human-in-the-loop").textContent),
    rag: flow.querySelectorAll("[aria-label='RAG patterns'] li").length,
    wide: flow.querySelector(".stack").scrollWidth <= flow.clientWidth,
  };
})()`);
check("the tech stack lists the libraries, how Python wires a question, RAG and the design patterns", !stack.picture && stack.headings === "Libraries and packages | How Python wires one question | Where RAG comes in | Agentic design patterns" && stack.rows >= 25 && stack.layers >= 8 && stack.calls >= 8 && stack.rag === 6 && stack.wide, JSON.stringify(stack).slice(0, 330));
check("the tech stack marks what this question used, and says when the rest works", stack.fastapi && stack.langgraph && stack.pdfplumber && stack.mcp, JSON.stringify({ fastapi: stack.fastapi, langgraph: stack.langgraph, pdfplumber: stack.pdfplumber, mcp: stack.mcp }));
check("the seven design patterns are there: ReAct is said to be unused, and this question's own are lit", stack.patterns === "ReAct, Reflection, Planning, Tool use, Multi-agent collaboration, Sequential workflow, Human-in-the-loop" && stack.react && stack.person, stack.patterns + " " + JSON.stringify({ react: stack.react, person: stack.person }));
await shot("ui-7e-live-flow-tech-stack", 3300);
await picture("Process");
await shot("ui-7-operations", 1500);
await js(`[...document.querySelectorAll("[aria-label='Requests shown'] button")].find(b => /All requests/.test(b.textContent)).click()`);
await sleep(300);
const everything = await js(`[...document.querySelectorAll(".rows--pick tbody tr td:nth-child(2)")].map(td => td.textContent).join(" | ")`);
check("all requests are one click away, without the dashboard's own reads", /GET/.test(everything) && !/\/ops\//.test(everything), everything.slice(0, 160));
await js(`[...document.querySelectorAll("[aria-label='Requests shown'] button")].find(b => /Questions/.test(b.textContent)).click()`);
await sleep(300);
await js(`[...document.querySelectorAll(".rows--pick tbody tr")].find(r => /Policy documents/.test(r.textContent))?.querySelector("button")?.click()`);
await until(`document.querySelectorAll(".waterfall__row").length > 3`, "the request's steps");
await click(".waterfall__step:not(:disabled)");
const steps = await js(`[...document.querySelectorAll(".waterfall__name")].map(n => n.childNodes[0].textContent.trim()).join(" ")`);
check("a request opens as a timeline of its steps", /graph\.classify/.test(steps) && /graph\.verify/.test(steps), steps);
check("the address follows the open request, so a trace can be linked to", /^\?request=/.test(await js(`location.search`)), await js(`location.search`));
await sleep(600); // the drawer has slid in
const drawer = await js(`(() => { const d = document.querySelector(".drawer").getBoundingClientRect(), s = document.querySelector(".scrim").getBoundingClientRect(); return { top: Math.round(d.top), bottom: Math.round(d.bottom), right: Math.round(d.right), scrim: Math.round(s.width) + "x" + Math.round(s.height), window: innerWidth + "x" + innerHeight }; })()`);
check("the drawer and its scrim cover the window, not the page area inside it", drawer.top === 0 && drawer.right === 1440 && drawer.bottom === 900 && drawer.scrim === drawer.window, JSON.stringify(drawer));
await shot("ui-8-request-trace");
await click(".drawer .icon-button");
await until(`!document.querySelector(".drawer") && location.search === ""`, "the closed drawer");
await tab("Log");
await until(`!!document.querySelector("[aria-label='Log level']")`, "the log");
check("the log lists what the service logged", (await js(`document.querySelectorAll(".tabs__panel tbody tr").length`)) > 0);
await tab("Live feed");
await until(`document.querySelectorAll(".feed li").length > 0`, "the live feed");
check("the live feed is receiving", /Last 60 s|answered|Waiting/.test(await js(`document.querySelector(".feed").textContent`)));

// 8. Admin: what the service runs on, its agents, who may call what, what it holds.
await go("/admin/");
await until(`!!document.querySelector(".factgrid")`, "the Admin screen");
const facts = await js(`document.querySelector(".factgrid").textContent`);
check("Admin says what the process runs on", /friis \d/.test(facts) && /Language model/.test(facts) && /Database/.test(facts), facts.slice(0, 140));
const overview = await gaps(".overview > *");
check("Admin's sections stand the same gap apart as the Operations screen's", even(overview, 2), JSON.stringify(overview));
await shot("ui-11-admin-overview", 1500);
await tab("Agents");
await until(`document.querySelectorAll(".map__node").length === 8`, "the eight agents");
await js(`[...document.querySelectorAll(".agents__routes button")].find(b => b.textContent === "Data").click()`);
await js(`[...document.querySelectorAll(".map__node")].find(b => /A5/.test(b.textContent)).click()`);
await sleep(300);
const plan = await js(`({ out: [...document.querySelectorAll(".map__node--out .map__id")].map(e => e.textContent).join(" "), card: document.querySelector(".agents__card h2").textContent, says: document.querySelector(".agents__says").textContent })`);
check("the agent map shows whom a route sends out, and an agent's budget", plan.out === "A3 A6" && plan.card === "Risk assessment", JSON.stringify(plan));
await shot("ui-12-admin-agents");
// The architecture diagram opens over the agent map and closes on Escape.
await js(`[...document.querySelectorAll(".admin__bar button")].find(b => /Architecture diagram/.test(b.textContent)).click()`);
await until(`!!document.querySelector("[role=dialog][aria-label=Architecture] .architecture__layer")`, "the architecture diagram");
const drawn = await js(`({ layers: document.querySelectorAll(".architecture__layer").length, boxes: document.querySelectorAll(".architecture__box").length, model: document.querySelectorAll(".architecture__box--model").length, top: document.querySelector(".scrim").getBoundingClientRect().top })`);
check("the architecture diagram opens over the page, layer by layer", drawn.layers >= 5 && drawn.boxes > drawn.model && drawn.model > 0 && drawn.top === 0, JSON.stringify(drawn));
await shot("ui-16-architecture");
await key("Escape", "Escape");
await until(`!document.querySelector("[role=dialog][aria-label=Architecture]")`, "the diagram to close");
await tab("Access");
await until(`!!document.querySelector("table.matrix")`, "the access table");
const access = await js(`({ rows: document.querySelectorAll("table.matrix tbody tr").length, admin: [...document.querySelectorAll("table.matrix tbody tr")].find(r => /admin\\/configuration/.test(r.textContent))?.querySelectorAll(".matrix__cell--yes").length })`);
check("Admin lists every operation with who may call it", access.rows >= 28 && access.admin === 3, JSON.stringify(access));
await tab("Data");
await until(`!!document.querySelector(".data__counts")`, "the data counts");
await sleep(1300);
const held = await js(`document.querySelector(".data__counts").textContent`);
check("Admin counts what the database holds", /Policy chunks374/.test(held), held.slice(0, 120));
await shot("ui-13-admin-data", 1150);
// Ingestion: a preview runs the reading stages for real. A run asks first, and this
// check cancels: it must be safe against a service whose vectors are in Astra DB.
await tab("Ingestion");
await until(`document.querySelectorAll(".ingestion__stage").length === 6`, "the six stages");
const stageButton = (words) => js(`[...document.querySelectorAll(".ingestion button")].find(b => b.textContent.includes(${JSON.stringify(words)}))?.click()`);
await stageButton("Preview the pipeline");
await until(`document.querySelectorAll(".ingestion__stage--done").length === 4`, "the preview", 60000);
const read = await js(`({ documents: document.querySelectorAll("[aria-label='Documents read'] tbody tr").length, samples: document.querySelectorAll(".ingestion__sample").length, said: document.querySelector(".ingestion__stages").textContent })`);
check("an ingestion preview shows what each stage did with the seven documents", read.documents === 7 && read.samples === 2 && /374 chunks/.test(read.said) && /A run would/.test(read.said), read.said.slice(0, 160));
await shot("ui-17-admin-ingestion", 1500);
await stageButton("Run it");
await until(`!!document.querySelector(".ingestion__confirm[role=alertdialog]")`, "the question before a run");
await stageButton("Cancel");
await until(`!document.querySelector(".ingestion__confirm")`, "the question to close");
check("a run asks first, and Cancel stores nothing", (await js(`document.querySelectorAll(".ingestion__stage--done").length`)) === 4);
check("Admin has no documents of its own, and names the screen that has them", await js(`![...document.querySelectorAll("main [role=tab]")].some(t => t.textContent.startsWith("Documents")) && !!document.querySelector("main .lede a[href$='/documents/']")`));

// 8b. Documents: what every question searches, and what was added or removed (ADR-020).
// The policy documents are viewed, and neither shared nor removed.
await go("/documents/");
await until(`!!document.querySelector("table[aria-label='Policy documents'] tbody tr") && (!!document.querySelector(".ledger__line") || /Nothing has been added/.test(document.querySelector(".ledger").textContent))`, "the documents and their history");
const shelf = await js(`(() => { const rows = [...document.querySelectorAll("table[aria-label='Policy documents'] tbody tr")]; return { rows: rows.length, pdfs: rows.filter(r => /0\\d_\\w+\\.pdf/.test(r.textContent)).length, times: rows.filter(r => /\\d{4}|Not recorded/.test(r.querySelector(".documents__when").textContent)).length, views: rows.filter(r => !!r.querySelector("button[aria-label^='View ']")).length, changed: rows.some(r => /Share|Remove/.test(r.textContent)) }; })()`);
check("the Documents screen lists the seven policy documents by their PDFs, with when each was last ingested, and changes none", shelf.rows === 7 && shelf.pdfs === 7 && shelf.times === 7 && shelf.views === 7 && !shelf.changed, JSON.stringify(shelf));
const told = await js(`[...document.querySelectorAll(".ledger__line")].map(l => l.textContent).join(" | ")`);
// Passages stored before migration 0011 have no time: the list says so, and the history has no line for them.
const timed = corpus.documents.some((d) => !d.uploaded && d.ingested_at);
check("the history says when the policy documents were last ingested, and makes up no time that was not recorded", /Ingested The 7 policy documents/.test(told) === timed, `${timed ? "recorded" : "not recorded"}: ${told.slice(0, 160)}`);
const stacked = await gaps(".documents__lists > section");
check("the Documents screen's blocks stand the same gap apart", even(stacked, 1) && even(await gaps(".view--wide > .add, .view--wide > .documents"), 1), JSON.stringify(stacked));
await shot("ui-18-documents", 1100);
// One of them in its popup: its own PDF, then as FRIIS reads it, and back to where it was.
const viewer = `document.querySelector("button[aria-label='View Investment Risk Assessment Framework']")`;
await js(`(${viewer}.focus(), ${viewer}.click())`);
await until(`!!document.querySelector(".reader__pdf iframe")`, "the PDF in its popup");
const pdfShown = await js(`(async () => { const f = document.querySelector(".reader__pdf iframe"); const bytes = new Uint8Array(await (await fetch(f.src.split("#")[0])).arrayBuffer()); const r = document.querySelector(".reader").getBoundingClientRect(); return { starts: String.fromCharCode(...bytes.slice(0, 5)), size: bytes.length, focus: document.activeElement.getAttribute("aria-label"), inside: r.left >= 0 && r.right <= innerWidth && r.top >= 0 && r.bottom <= innerHeight, behind: getComputedStyle(document.documentElement).overflow }; })()`);
check("a policy document opens in a popup as its own PDF, over a page that does not scroll", pdfShown.starts === "%PDF-" && pdfShown.size > 10000 && pdfShown.focus === "Close" && pdfShown.inside && pdfShown.behind === "hidden", JSON.stringify(pdfShown));
await shot("ui-18b-document-popup");
await js(`[...document.querySelectorAll(".reader [role=tab]")].find(t => t.textContent.startsWith("As FRIIS reads it")).click()`);
await until(`document.querySelectorAll(".reader__passages li").length > 0`, "the passages in the popup");
const passages = await js(`document.querySelectorAll(".reader__passages li").length`);
await key("Escape", "Escape");
await until(`!document.querySelector(".reader")`, "the popup to close");
check("the same popup shows the document as FRIIS reads it, and Escape gives the reader back where they were", passages === 46 && (await js(`document.activeElement === ${viewer}`)), `${passages} passages`);

// 9. The command palette, and a screen loaded by its own address.
await key("k", "KeyK", 2); // Ctrl+K
await until(`!!document.querySelector(".palette__box")`, "the command palette");
await type(".palette__ask input", "status");
await sleep(200);
await shot("ui-14-command-palette");
await key("Enter", "Enter");
await until(`location.pathname.endsWith("/status/") && !!document.querySelector(".check")`, "the status screen, from the palette");
await until(`!document.querySelector(".palette__box")`, "the palette to close");
check("the command palette finds a screen, goes there and closes", true);
check("the status page shows the readiness checks", /Document search/.test(await js(`document.querySelector(".checks").textContent`)));
const status = await gaps(".view > :not(header)");
check("the status page's blocks stand the same gap apart", even(status, 2), JSON.stringify(status));
// The page behind a button of one of FRIIS's emails (ADR-016) is the one address drawn
// outside the desk, with no login. It is opened here with no link, so it asks the API
// nothing: with a link it would be answered 501 here, where approval by email is off.
await send("Page.navigate", { url: site + "/access/" });
await until(`document.readyState === "complete" && /opens from an email/.test(document.querySelector("h1")?.textContent ?? "")`, "the page behind an email's button");
check("the page behind an email's button is drawn outside the desk, and without a link asks nothing", await js(`!document.querySelector(".desk") && !document.querySelector(".rail") && !!document.querySelector(".door__card")`));
await shot("ui-18-access-no-link");
await load("/queue/");
await until(`document.querySelectorAll(".queue__item").length > 0`, "the queue, loaded by its address");
check("a screen opens from its own address, with the reader's role kept", (await js(`document.querySelector(".rail a[aria-current=page]").textContent`)).startsWith("Sign-off queue"));

// 10. The theme. On a device set to dark the page follows it; "Light" must then turn
// the whole page light, the rail included (the fault reported on Nov 25), and "Dark" back.
await go("/");
await until(`!!document.getElementById("question")`, "the ask screen");
const pick = (name) => js(`document.querySelector("[aria-label=Theme] [role=radio][aria-label=${name}]").click()`);
const shade = (selector) => js(`(() => { const [r, g, b] = getComputedStyle(document.querySelector(${JSON.stringify(selector)})).backgroundColor.match(/[\\d.]+/g).map(Number); return (r + g + b) / 3; })()`);
await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: "dark" }] });
await sleep(300);
check("with nothing chosen the page follows the device (dark here)", (await js(`document.documentElement.dataset.theme ?? null`)) === null && (await shade("body")) < 60);
await pick("Light");
await sleep(300);
const light = { body: await shade("body"), rail: await shade(".rail"), card: await shade(".start") };
check("Light turns the whole page light on a dark device, the rail included", (await js(`document.documentElement.dataset.theme`)) === "light" && light.body > 200 && light.rail > 200 && light.card > 200, JSON.stringify(light));
await shot("ui-9a-ask-light-on-a-dark-device", 1260);
await pick("Dark");
await sleep(300);
check("Dark is remembered, and the control shows which is in force", (await js(`localStorage.getItem("friis.theme")`)) === "dark" && (await js(`document.querySelector("[aria-label=Theme] [aria-checked=true]").getAttribute("aria-label")`)) === "Dark" && (await shade(".rail")) < 60);
await send("Emulation.setEmulatedMedia", { features: [] });
await go("/operations/");
await until(`document.querySelectorAll(".tile").length >= 6`, "the dashboard in the dark theme");
await shot("ui-9-operations-dark", 1500);
await go("/");
await until(`!!document.getElementById("question")`, "the ask screen in the dark theme");
await shot("ui-10-ask-dark", 1260);

// Nothing the page asked for failed, and it logged no error: a 404 or an exception that
// no screen shows is found here (on Nov 25 a missing favicon and a stale API were not).
check("no request failed and the page logged no error", failures.length === 0, failures.slice(0, 5).join("; "));

console.log(results.join("\n"));
ws.close();
// Close this run's tab: left open, its dashboard would keep reading the API.
await fetch(`http://127.0.0.1:${port}/json/close/${target.id}`);
process.exit(results.some((r) => r.startsWith("FAIL")) ? 1 : 0);
