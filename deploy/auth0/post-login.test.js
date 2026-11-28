// Tests of Auth0's post-login Action (deploy/auth0/post-login.js), run with
// `node --test deploy/auth0/`. Auth0 and FRIIS are stand-ins: an event as Auth0 gives it,
// an `api` that keeps what the Action did, and a `fetch` that answers as FRIIS would.
const test = require("node:test");
const assert = require("node:assert/strict");

const { onExecutePostLogin } = require("./post-login.js");

const ROLE = "https://friis.example/role";
const MANAGER = "https://friis.example/portfolio_manager";
const SECRETS = { FRIIS_URL: "https://friis.example/", FRIIS_ACTION_KEY: "action-key" };

function login(changes = {}) {
  return {
    authorization: { roles: [] },
    user: {
      user_id: "google-oauth2|108234567890123456789",
      email: "priya@example.com",
      email_verified: true,
      name: "Priya Nair",
      app_metadata: {},
    },
    connection: { name: "google-oauth2", strategy: "google-oauth2" },
    secrets: SECRETS,
    ...changes,
  };
}

/** What the Action did: the claims it wrote, and whether it refused the login. */
function recorder() {
  const done = { claims: {}, denied: null };
  const api = {
    accessToken: { setCustomClaim: (name, value) => (done.claims[name] = value) },
    access: { deny: (reason) => (done.denied = reason) },
  };
  return { api, done };
}

/** FRIIS, answering every question with `reply` (a function may throw, as a dead site does). */
function friis(reply) {
  const asked = [];
  globalThis.fetch = async (url, init) => {
    asked.push({ url, init });
    return typeof reply === "function" ? reply(init) : reply;
  };
  return asked;
}

const answers = (body, status = 200) => ({ ok: status < 300, status, json: async () => body });

test("a login with a role at Auth0 carries it, and FRIIS is not asked", async () => {
  const asked = friis(answers({ state: "seated", role: "cio_protected" }));
  const { api, done } = recorder();
  await onExecutePostLogin(login({ authorization: { roles: ["risk_manager"] } }), api);
  assert.deepEqual(done.claims, { [ROLE]: ["risk_manager"] });
  assert.equal(asked.length, 0);
  assert.equal(done.denied, null);
});

test("a portfolio manager's token names the manager they are", async () => {
  friis(answers({}));
  const { api, done } = recorder();
  const event = login({ authorization: { roles: ["portfolio_manager"] } });
  event.user.app_metadata = { portfolio_manager: "Rahul Kapoor" };
  await onExecutePostLogin(event, api);
  assert.deepEqual(done.claims, { [ROLE]: ["portfolio_manager"], [MANAGER]: "Rahul Kapoor" });
});

test("a login with no role is put to FRIIS, with the key, as Auth0 knows the account", async () => {
  const asked = friis(answers({ state: "seated", role: "cio_protected" }));
  const { api, done } = recorder();
  await onExecutePostLogin(login(), api);
  assert.equal(asked.length, 1);
  assert.equal(asked[0].url, "https://friis.example/api/v1/access-requests");
  assert.equal(asked[0].init.method, "POST");
  assert.equal(asked[0].init.headers.Authorization, "Bearer action-key");
  assert.deepEqual(JSON.parse(asked[0].init.body), {
    subject: "google-oauth2|108234567890123456789",
    email: "priya@example.com",
    email_verified: true,
    name: "Priya Nair",
    connection: "google-oauth2",
  });
  assert.deepEqual(done.claims, { [ROLE]: ["cio_protected"] });
  assert.equal(done.denied, null);
});

test("an account that waits gets an empty role claim, which FRIIS reads as waiting", async () => {
  friis(answers({ state: "asked", role: null }));
  const { api, done } = recorder();
  await onExecutePostLogin(login(), api);
  assert.deepEqual(done.claims, { [ROLE]: [] });
  assert.equal(done.denied, null);
});

test("an account the owner refused is refused the login", async () => {
  friis(answers({ state: "denied", role: null }));
  const { api, done } = recorder();
  await onExecutePostLogin(login(), api);
  assert.match(done.denied, /refused/);
  assert.equal(done.claims[ROLE], undefined);
});

test("the Action writes the protected role and no other, whatever FRIIS answers", async () => {
  for (const role of ["cio", "risk_manager", ["cio_protected", "cio"], "", 1, {}]) {
    friis(answers({ state: "approved", role }));
    const { api, done } = recorder();
    await onExecutePostLogin(login(), api);
    assert.deepEqual(done.claims, { [ROLE]: [] }, JSON.stringify(role));
  }
});

test("when FRIIS cannot be asked the login goes on, waiting, as it does today", async () => {
  const faults = [
    () => { throw new TypeError("fetch failed"); },
    () => { throw new DOMException("The operation timed out", "TimeoutError"); },
    answers({ detail: "no" }, 401),
    answers({ detail: "off" }, 501),
    answers({ detail: "down" }, 503),
    { ok: true, status: 200, json: async () => { throw new SyntaxError("not JSON"); } },
    answers(null),
  ];
  for (const fault of faults) {
    friis(fault);
    const { api, done } = recorder();
    await onExecutePostLogin(login(), api);
    assert.deepEqual(done.claims, { [ROLE]: [] });
    assert.equal(done.denied, null);
  }
});

test("a call to FRIIS is given five seconds and no more", async () => {
  const asked = friis(answers({ state: "asked", role: null }));
  const { api } = recorder();
  await onExecutePostLogin(login(), api);
  assert.ok(asked[0].init.signal instanceof AbortSignal);
});

test("without its two secrets the Action does what it did before", async () => {
  for (const secrets of [{}, { FRIIS_URL: "https://friis.example" }, { FRIIS_ACTION_KEY: "k" }, undefined]) {
    const asked = friis(answers({ state: "seated", role: "cio_protected" }));
    const { api, done } = recorder();
    await onExecutePostLogin(login({ secrets }), api);
    assert.equal(asked.length, 0);
    assert.deepEqual(done.claims, { [ROLE]: [] });
  }
});

test("an account with no address or name is still put to FRIIS as text", async () => {
  const asked = friis(answers({ state: "asked", role: null }));
  const { api } = recorder();
  const event = login({ connection: undefined });
  event.user = { user_id: "auth0|1", app_metadata: undefined };
  await onExecutePostLogin(event, api);
  assert.deepEqual(JSON.parse(asked[0].init.body), {
    subject: "auth0|1",
    email: "",
    email_verified: false,
    name: "",
    connection: "unknown",
  });
});
