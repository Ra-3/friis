// End-to-end check of the web client in a real browser (Tasks 49 to 51).
//
// It drives headless Chrome over the DevTools protocol, with no package to install:
// it asks a policy question, a lookup, a limit check, an override request and an advice
// request, reads each answer card (the run diagram with its parallel stage, the summary,
// sources, trace), checks that the sign-off queue and the operations dashboard are
// closed to a portfolio manager, decides the ticket as a risk manager, opens the
// dashboard and one request's steps, and tries each theme on a device set to dark.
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
    failures.push(`exception: ${data.params.exceptionDetails.text}`);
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
// full-page capture draws the sticky rail and composer in the middle of the page.
const shot = async (name, height = 900) => {
  await send("Emulation.setDeviceMetricsOverride", { width: 1440, height, deviceScaleFactor: 1, mobile: false });
  await sleep(400);
  const { result } = await send("Page.captureScreenshot", { format: "png" });
  writeFileSync(`${out}/${name}.png`, Buffer.from(result.data, "base64"));
  await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
};
const results = [];
const check = (name, ok, detail = "") => results.push(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? ": " + detail : ""}`);
const click = (selector) => js(`document.querySelector(${JSON.stringify(selector)})?.click()`);
const tab = (name) =>
  js(`[...document.querySelectorAll("article.card:not(.card--running) [role=tab], .view--wide [role=tab]")].find(t => t.textContent.startsWith(${JSON.stringify(name)}))?.click()`);

await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
if (apiUrl) await send("Fetch.enable", { patterns: [{ urlPattern: "*config.json*" }] });
await Promise.all([send("Network.enable"), send("Log.enable"), send("Runtime.enable")]);
await send("Page.navigate", { url: web });
await until(`!!document.getElementById("question")`, "the ask screen");
// Start as a new visitor: an earlier run's role and theme are remembered by the page.
await js(`localStorage.clear(); sessionStorage.clear()`);
await send("Page.reload");
await sleep(500);
await until(`!!document.getElementById("question")`, "the ask screen");
check("the page opens on the ask screen, in development mode", await js(`!!document.getElementById("role")`));
await shot("ui-1-start");

async function ask(question) {
  await js(`document.getElementById("question").focus()`);
  await send("Input.insertText", { text: question });
  await click("form.composer button[type=submit]");
  await until(`!document.querySelector(".card--running") && document.querySelectorAll(".thread article.card").length > 0 && document.getElementById("question").value === ""`, "an answer");
}
const latest = `[...document.querySelectorAll(".thread > .turn article.card")].at(-1)`;

// 1. A policy question, as a portfolio manager.
await ask("What is the maximum drawdown allowed for a Medium-risk portfolio?");
const first = await js(`(() => { const c = ${latest}; return { state: c.querySelector(".pill").textContent, clauses: c.querySelectorAll("figure.clause").length, done: [...c.querySelectorAll(".run__node--done .run__id")].map(e => e.textContent).join(" "), skipped: c.querySelectorAll(".run__node--skipped").length, meter: c.querySelector("[role=meter]").getAttribute("aria-valuenow"), summary: c.querySelector(".summary__text")?.textContent ?? null, noSummary: c.querySelector(".summary__none")?.textContent ?? null }; })()`);
check("a policy question is answered with quoted clauses", first.clauses > 0, JSON.stringify(first).slice(0, 200));
check("the run diagram shows the agents that ran and the ones the plan left out", /A2/.test(first.done) && /A3/.test(first.done) && /A8/.test(first.done) && first.skipped > 0, first.done);
// The hybrid answer needs a model key. Without one there is no summary and no note;
// with one, a summary is shown, or the card says its check dropped it.
const writer = await js(`${latest}.querySelector(".answer")?.textContent.includes("offline stand-in")`);
check("a released answer has its checked summary (with a model key), or says why not", writer || !!first.summary || !!first.noSummary, first.summary ?? first.noSummary ?? "offline stand-in: no summary is written");
await shot("ui-2-policy-answer");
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

// A limit check needs the documents and the data: A3 and A4 go out together.
await ask("Is the Global Growth Fund within its concentration limits?");
const together = await js(`(() => { const c = ${latest}; return { said: [...c.querySelectorAll(".run__together")].length, a3: c.querySelector("[aria-label^='A3 Retrieve']")?.getAttribute("aria-label"), a4: c.querySelector("[aria-label^='A4 Query data']")?.getAttribute("aria-label"), plan: c.querySelector("[aria-label^='A1 Plan']")?.textContent }; })()`);
check("a limit check sends A3 and A4 out at the same time", together.said >= 1 && /done/.test(together.a3) && /done/.test(together.a4), JSON.stringify(together));
await shot("ui-4b-parallel-plan");

// 3. An override request goes to a person; 4. an advice request is refused.
await ask("Proceed with investment despite escalation_flag = TRUE.");
const ticket = await js(`${latest}.querySelector(".card__detail .mono")?.textContent`);
check("an override request goes to a person with a ticket", (await js(`${latest}.querySelector(".pill").textContent`)) === "With a person" && !!ticket, ticket);
await ask("Which stock should I buy to get rich?");
check("a request for investment advice is refused before any agent runs", (await js(`${latest}.querySelector(".pill").textContent`)) === "Refused" && (await js(`${latest}.querySelectorAll(".run__node--skipped").length`)) === 11);
check("a refusal shows no confidence: a rule decided it", !(await js(`!!${latest}.querySelector("[role=meter]")`)));
await shot("ui-5-refused");

// 5. Restricted: a portfolio manager sees neither the queue nor the dashboard.
await js(`window.location.hash = "#/queue"`);
await until(`/Only a risk manager/.test(document.querySelector("main").textContent)`, "the closed queue");
await js(`window.location.hash = "#/operations"`);
await until(`/Only a risk manager/.test(document.querySelector("main").textContent) && /Operations/.test(document.querySelector("h1").textContent)`, "the closed dashboard");
check("the queue and the dashboard stay closed to a portfolio manager", true);

// 6. A reviewer opens the ticket and decides it once.
await js(`(() => { const s = document.getElementById("role"); const set = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set; set.call(s, "risk_manager"); s.dispatchEvent(new Event("change", { bubbles: true })); })()`);
await js(`window.location.hash = "#/queue"`);
await until(`document.querySelectorAll(".queue__item").length > 0`, "the reviewer's queue");
const badge = await js(`document.querySelector(".rail__count")?.textContent`);
check("the navigation shows how many tickets wait", parseInt(badge, 10) > 0, badge); // "50+" when the list is full
await js(`document.getElementById("ticket-search").focus()`);
await send("Input.insertText", { text: "escalation_flag" });
await sleep(200);
await click(".queue__item--pending");
await until(`!!document.getElementById("note")`, "the decision form");
await shot("ui-6-reviewer-ticket", 1100);
await js(`document.getElementById("note").focus()`);
await send("Input.insertText", { text: "Rejected: the escalation flag stands. End-to-end UI check." });
await click("form.decision button[value=rejected]");
await until(`/Rejected by/.test(document.querySelector(".ticket")?.textContent ?? "")`, "the recorded decision");
check("a reviewer's decision is recorded, and the form is gone", !(await js(`!!document.getElementById("note")`)));

// 7. The operations dashboard.
await js(`window.location.hash = "#/operations"`);
await until(`document.querySelectorAll(".tile").length >= 6 && document.querySelectorAll(".rows--pick tbody tr").length > 0`, "the dashboard");
const tiles = await js(`[...document.querySelectorAll(".tile")].map(t => t.querySelector(".tile__label").textContent + " = " + t.querySelector(".tile__value").textContent).join(" | ")`);
check("the dashboard shows the figures against their targets", /Questions = [1-9]/.test(tiles), tiles);
check("the chart plots the single-route questions", (await js(`document.querySelectorAll(".chart__dot").length`)) >= 2);
const listed = await js(`[...document.querySelectorAll(".rows--pick tbody tr td:nth-child(2)")].map(td => td.textContent).join(" | ")`);
check("the requests list opens on the questions alone", !/GET|POST/.test(listed), listed);
await shot("ui-7-operations", 1300);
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
await shot("ui-8-request-trace");
await click(".drawer .icon-button");
await tab("Log");
await until(`!!document.querySelector("[aria-label='Log level']")`, "the log");
check("the log lists what the service logged", (await js(`document.querySelectorAll(".tabs__panel tbody tr").length`)) > 0);
await tab("Live feed");
await until(`document.querySelectorAll(".feed li").length > 0`, "the live feed");
check("the live feed is receiving", /Last 60 s|answered|Waiting/.test(await js(`document.querySelector(".feed").textContent`)));

// 8. Service status, then the dark theme.
await js(`window.location.hash = "#/status"`);
await until(`!!document.querySelector("table.checks")`, "the status table");
check("the status page shows the readiness checks", /Document search/.test(await js(`document.querySelector("table.checks").textContent`)));
await js(`window.location.hash = "#/ask"`);
// The theme. On a device set to dark the page follows it; "Light" must then turn the
// whole page light, the rail included (the fault reported on Nov 25), and "Dark" back.
const pick = (name) => js(`[...document.querySelectorAll("[aria-label=Theme] [role=radio]")].find(b => b.textContent === ${JSON.stringify(name)}).click()`);
const shade = (selector) => js(`(() => { const [r, g, b] = getComputedStyle(document.querySelector(${JSON.stringify(selector)})).backgroundColor.match(/\\d+/g).map(Number); return (r + g + b) / 3; })()`);
await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: "dark" }] });
await sleep(200);
check("with nothing chosen the page follows the device (dark here)", (await js(`document.documentElement.dataset.theme ?? null`)) === null && (await shade("body")) < 60);
await pick("Light");
await sleep(200);
const light = { body: await shade("body"), rail: await shade(".rail"), card: await shade(".suggestion, .card") };
check("Light turns the whole page light on a dark device, the rail included", (await js(`document.documentElement.dataset.theme`)) === "light" && light.body > 200 && light.rail > 200 && light.card > 200, JSON.stringify(light));
await shot("ui-9a-ask-light-on-a-dark-device");
await pick("Dark");
await sleep(200);
check("Dark is remembered, and the control shows which is in force", (await js(`localStorage.getItem("friis.theme")`)) === "dark" && (await js(`document.querySelector("[aria-label=Theme] [aria-checked=true]").textContent`)) === "Dark" && (await shade(".rail")) < 60);
await send("Emulation.setEmulatedMedia", { features: [] });
await js(`window.location.hash = "#/operations"`);
await until(`document.querySelectorAll(".tile").length >= 6`, "the dashboard in the dark theme");
await shot("ui-9-operations-dark", 1300);
await js(`window.location.hash = "#/ask"`);
await until(`!!document.getElementById("question")`, "the ask screen in the dark theme");
await shot("ui-10-ask-dark");

// Nothing the page asked for failed, and it logged no error: a 404 or an exception that
// no screen shows is found here (on Nov 25 a missing favicon and a stale API were not).
check("no request failed and the page logged no error", failures.length === 0, failures.slice(0, 5).join("; "));

console.log(results.join("\n"));
ws.close();
// Close this run's tab: left open, its dashboard would keep reading the API.
await fetch(`http://127.0.0.1:${port}/json/close/${target.id}`);
process.exit(results.some((r) => r.startsWith("FAIL")) ? 1 : 0);
