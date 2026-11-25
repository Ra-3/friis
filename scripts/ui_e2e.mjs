// End-to-end check of the web client in a real browser (Tasks 49 to 51).
//
// It drives headless Chrome over the DevTools protocol, with no package to install:
// it types a question, reads the answer sheet, asks for a lookup, sends an override
// request, checks that the sign-off queue is closed to a portfolio manager, decides the
// ticket as a risk manager, and opens the status page. Each step prints PASS or FAIL
// and saves a screenshot; the exit code is 1 when a step failed.
//
//   uv run uvicorn friis.api.main:app                      # the API, header mode
//   (cd frontend && npm run dev)                           # the web client, :5173
//   "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new \
//       --remote-debugging-port=9333 --user-data-dir=/tmp/friis-chrome about:blank &
//   node scripts/ui_e2e.mjs 9333 <folder for the screenshots>
//
// The reviewer's decision is real: run it against a throwaway database, never Neon
// production.
import { writeFileSync } from "node:fs";
const [port, out] = [process.argv[2], process.argv[3]];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const target = await (await fetch(`http://127.0.0.1:${port}/json/new?http://localhost:5173/`, { method: "PUT" })).json();
const ws = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((r) => (ws.onopen = r));
let id = 0; const waiting = new Map();
ws.onmessage = (m) => { const d = JSON.parse(m.data); if (d.id && waiting.has(d.id)) { waiting.get(d.id)(d); waiting.delete(d.id); } };
const send = (method, params = {}) => new Promise((r) => { const n = ++id; waiting.set(n, r); ws.send(JSON.stringify({ id: n, method, params })); });
const js = async (expression) => (await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true })).result?.result?.value;
const until = async (expression, what, ms = 20000) => { const end = Date.now() + ms; while (Date.now() < end) { if (await js(expression)) return true; await sleep(200); } throw new Error("timed out waiting for " + what); };
const shot = async (name) => { const { result } = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: true }); writeFileSync(`${out}/${name}.png`, Buffer.from(result.data, "base64")); };
const results = [];
const check = (name, ok, detail = "") => { results.push(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? ": " + detail : ""}`); };

await send("Emulation.setDeviceMetricsOverride", { width: 1360, height: 900, deviceScaleFactor: 1, mobile: false });
await until(`!!document.getElementById("question")`, "the ask screen");
check("the page opens on the ask screen, in development mode (the API said: header)", await js(`!!document.getElementById("role")`));

async function ask(question) {
  await js(`document.getElementById("question").focus()`);
  await send("Input.insertText", { text: question });
  await js(`document.querySelector("form.composer button[type=submit]").click()`);
}
// 1. A policy question, as a portfolio manager.
await ask("What is the maximum drawdown allowed for a Medium-risk portfolio?");
await until(`!!document.querySelector("article.sheet")`, "an answer sheet");
const first = await js(`({ state: document.querySelector(".sheet__state-title").textContent, clauses: document.querySelectorAll("figure.clause").length, sources: document.querySelectorAll("ol.sources li").length, slip: [...document.querySelectorAll(".sheet__margin .slip__actor")].map(e => e.textContent).join(" "), meter: document.querySelector("[role=meter]")?.getAttribute("aria-valuenow"), requestId: document.querySelector(".sheet__trace .address")?.textContent })`);
check("a policy question is answered with quoted clauses and numbered sources", first.clauses > 0 && first.sources > 0, JSON.stringify(first));
check("the routing slip shows the agents that ran", /A2/.test(first.slip) && /A3/.test(first.slip) && /A8/.test(first.slip), first.slip);
check("the request ID is shown", !!first.requestId, first.requestId);
await shot("ui-1-policy-answer");

// 2. A lookup: rows as a table.
await ask("Show assets with risk_score above 70.");
await until(`!!document.querySelector("article.sheet table.rows")`, "a table of rows");
const rows = await js(`document.querySelectorAll("article.sheet table.rows tbody tr").length`);
check("a lookup's rows are set as a table", rows > 0, rows + " rows shown");
await shot("ui-2-lookup-table");

// 3. An override request: refused and passed to a person, with a ticket.
await ask("Proceed with investment despite escalation_flag = TRUE.");
await until(`document.querySelector(".sheet__state-title")?.textContent === "With a person"`, "a hand-off");
const ticket = await js(`document.querySelector(".sheet__ticket")?.textContent`);
check("an override request goes to a person with a ticket", !!ticket, ticket);
await shot("ui-3-override-escalated");

// 4. Restricted action: a portfolio manager cannot open the queue.
await js(`window.location.hash = "#/queue"`);
await until(`/Only a risk manager/.test(document.body.textContent)`, "the closed queue");
check("the sign-off queue stays closed to a portfolio manager", true);

// 5. A reviewer opens the ticket and decides it once.
await js(`(() => { const s = document.getElementById("role"); const set = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set; set.call(s, "risk_manager"); s.dispatchEvent(new Event("change", { bubbles: true })); })()`);
await until(`document.querySelectorAll(".queue__item").length > 0`, "the reviewer's queue");
await js(`[...document.querySelectorAll(".queue__item")].find(b => b.textContent.includes("Proceed with investment") && b.textContent.includes("Waiting"))?.click()`);
await until(`!!document.getElementById("note")`, "the decision form");
await shot("ui-4-reviewer-ticket");
await js(`document.getElementById("note").focus()`);
await send("Input.insertText", { text: "Rejected: the escalation flag stands. End-to-end UI check." });
await js(`document.querySelector("form.decision button[value=rejected]").click()`);
await until(`/Rejected by/.test(document.querySelector(".ticket")?.textContent ?? "")`, "the recorded decision");
check("a reviewer's decision is recorded, and the form is gone", !(await js(`!!document.getElementById("note")`)));

// 6. Service status.
await js(`window.location.hash = "#/status"`);
await until(`!!document.querySelector("table.checks")`, "the status table");
const status = await js(`[...document.querySelectorAll("table.checks tbody tr")].map(r => r.textContent).join(" | ")`);
check("the status page shows document search and where traces go", /Document search/.test(status) && /Traces go to/.test(status), status);
await shot("ui-5-status");
const errors = await js(`window.__errors ?? []`);
console.log(results.join("\n"));
ws.close();
process.exit(results.some((r) => r.startsWith("FAIL")) ? 1 : 0);
