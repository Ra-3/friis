// Shows whether a Next.js build or dev run tries to report usage to its maker.
//
// Loaded into every Node.js process of the run, it writes one line to PROBE_LOG for each
// request to the telemetry host and refuses the request, so nothing is sent while
// measuring. frontend/next.config.ts switches the reporting off; with that line in
// place the log stays empty (review log F67).
//
//   cd frontend
//   : > /tmp/probe.log
//   PROBE_LOG=/tmp/probe.log NODE_OPTIONS="--require $PWD/../scripts/next_telemetry_probe.cjs" npx next build --turbopack
//   sleep 4; wc -l /tmp/probe.log      # the last batch is sent after the build exits
const fs = require("node:fs");

const send = globalThis.fetch;
globalThis.fetch = function (input, init) {
  const url = typeof input === "string" ? input : (input && input.url) || String(input);
  if (!url.includes("telemetry.nextjs.org")) return send.apply(this, arguments);
  let events = "?";
  try {
    events = JSON.parse(init.body).events.map((event) => event.eventName).join(",");
  } catch (_) {
    // The body's shape changed: the request itself is still counted and refused.
  }
  fs.appendFileSync(process.env.PROBE_LOG, `pid ${process.pid} would send: ${events}\n`);
  return Promise.reject(new Error("refused by scripts/next_telemetry_probe.cjs"));
};
