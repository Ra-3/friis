/**
 * FRIIS's post-login Action at Auth0 (deploy/README.md, "Login with Auth0"; ADR-011,
 * ADR-015, ADR-016). Paste this file as the Action's code, on the Login / Post Login
 * trigger. It writes into the access token what FRIIS's API reads on every request:
 *
 * - the user's FRIIS role, from the roles the owner gave them at Auth0;
 * - for a portfolio manager, the manager they are, from the user's app_metadata;
 * - for a login with no role at Auth0, what FRIIS answers about the account: one of the
 *   first Google logins takes an open seat, and any later account waits until the owner
 *   presses Approve in the email FRIIS sends (ADR-016).
 *
 * The last step needs two secrets on the Action (its Secrets tab):
 *   FRIIS_URL          the site's address, e.g. https://friis.example
 *   FRIIS_ACTION_KEY   the same value as FRIIS_ACCESS_ACTION_KEY on the API
 * Without them the Action does what it did before that step existed.
 *
 * A login that has a role never reaches that step, and whatever goes wrong in it leaves
 * the role claim empty, which FRIIS shows as "waiting for approval": a fault here can
 * make somebody wait, and can never let somebody in or keep a reviewer out.
 */
const ROLE_CLAIM = "https://friis.example/role"; // FRIIS_AUTH0_ROLE_CLAIM
const MANAGER_CLAIM = "https://friis.example/portfolio_manager"; // FRIIS_AUTH0_MANAGER_CLAIM
// The one role FRIIS can answer: a Chief Investment Officer in a protected view. It is
// written here as a constant too, so nothing FRIIS answers can put another role in a token.
const PROTECTED_ROLE = "cio_protected";
const WAIT_MS = 5000; // how long a login waits for FRIIS before it goes on without it

exports.onExecutePostLogin = async (event, api) => {
  const manager = event.user.app_metadata?.portfolio_manager;
  if (manager) api.accessToken.setCustomClaim(MANAGER_CLAIM, manager);

  const roles = event.authorization?.roles ?? [];
  if (roles.length > 0) {
    api.accessToken.setCustomClaim(ROLE_CLAIM, roles);
    return;
  }

  // No role at Auth0: a new account. FRIIS says where it stands.
  const answer = await askFriis(event);
  if (answer?.state === "denied") {
    api.access.deny("FRIIS: the owner has refused this account.");
    return;
  }
  const role = answer?.role === PROTECTED_ROLE ? [PROTECTED_ROLE] : [];
  api.accessToken.setCustomClaim(ROLE_CLAIM, role);
};

/** FRIIS's answer about this login, or null when it cannot be had. It never throws. */
async function askFriis(event) {
  const site = event.secrets?.FRIIS_URL;
  const key = event.secrets?.FRIIS_ACTION_KEY;
  if (!site || !key) return null;
  try {
    const reply = await fetch(`${site.replace(/\/+$/, "")}/api/v1/access-requests`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${key}` },
      body: JSON.stringify({
        subject: event.user.user_id,
        email: event.user.email ?? "",
        email_verified: event.user.email_verified === true,
        name: event.user.name ?? "",
        // How the account logged in: "google-oauth2" for Google, "auth0" for a password.
        connection: event.connection?.strategy ?? "unknown",
      }),
      signal: AbortSignal.timeout(WAIT_MS),
    });
    return reply.ok ? await reply.json() : null;
  } catch {
    return null; // FRIIS did not answer, or not in time: the account waits
  }
}
