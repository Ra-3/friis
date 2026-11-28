"use client";

import { useState, type FormEvent } from "react";

import { ApiProblem, type Api } from "../api/client";
import type { TokenResponse } from "../api/types";

/** What FRIIS's own login gives back: the token, whose it is, and their role. */
export interface Issued {
  token: string;
  role: TokenResponse["role"];
  email: string;
}

/**
 * Sign in with Auth0. The buttons leave for Auth0's own pages; this page never sees a
 * password. A new user creates their account there, and then waits: FRIIS admits an
 * account once an administrator has given it a role, which is how a new user is
 * approved. `waiting` names the account that is in that state.
 *
 * `problem` is set when a login did not get the user in for another reason: Auth0 sent
 * them back with an error, the account's roles are wrong, or a login ended. They may
 * then log in again, or log out of Auth0 to come back as someone else.
 */
export function Auth0SignIn({
  problem,
  waiting = null,
  byEmail = false,
  onLogin,
  onSignup,
  onLogout,
}: {
  problem: string | null;
  waiting?: string | null;
  /** The owner approves from an email FRIIS sends them (ADR-016). */
  byEmail?: boolean;
  onLogin: () => void;
  onSignup: () => void;
  onLogout: () => void;
}) {
  if (waiting !== null) {
    return (
      <section className="sign-in" aria-label="Waiting for approval">
        <h1>Your account is waiting for approval</h1>
        {byEmail ? (
          <p role="status">
            You are signed in at Auth0 as <strong>{waiting}</strong>, and this account is not let
            in yet. The owner has been sent an email and approves or refuses there; once they have,
            check again. If you signed up with an email and a password, confirm your address from
            Auth0&apos;s message first: the owner is told after that.
          </p>
        ) : (
          <p role="status">
            You are signed in at Auth0 as <strong>{waiting}</strong>, and this account has no FRIIS
            role yet. An administrator approves it by giving it one. Tell them which account it is,
            then check again.
          </p>
        )}
        <div className="sign-in__actions">
          <button type="button" className="button" onClick={onLogin}>
            Check again
          </button>
          <button type="button" className="button button--plain" onClick={onLogout}>
            Log out of Auth0
          </button>
        </div>
        {problem && <p className="quiet">What FRIIS said: {problem}</p>}
      </section>
    );
  }
  return (
    <section className="sign-in" aria-label="Sign in">
      <h1>Sign in to FRIIS</h1>
      <p>
        FRIIS answers portfolio-risk and investment-policy questions from the policy documents and
        the portfolio database, and passes anything high-risk to a person.
      </p>
      {problem ? (
        <>
          <p role="alert" className="sign-in__error">
            {problem}
          </p>
          <div className="sign-in__actions">
            <button type="button" className="button" onClick={onLogin}>
              Log in again
            </button>
            <button type="button" className="button button--plain" onClick={onLogout}>
              Log out of Auth0
            </button>
          </div>
        </>
      ) : (
        <div className="sign-in__actions">
          <button type="button" className="button" onClick={onLogin}>
            Log in with Auth0
          </button>
          <button type="button" className="button button--plain" onClick={onSignup}>
            Create an account
          </button>
        </div>
      )}
      <p className="quiet">
        You log in, or create your account, on Auth0&apos;s page and come back here. An
        administrator approves a new account before it can be used.
      </p>
    </section>
  );
}

/** FRIIS's own login: an email and password; an administrator creates each account. */
export function PasswordSignIn({
  api,
  onSignedIn,
}: {
  api: Api;
  onSignedIn: (issued: Issued) => void;
}) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const issued = await api.login(email.trim(), password);
      onSignedIn({
        token: issued.access_token,
        role: issued.role,
        email: email.trim().toLowerCase(),
      });
    } catch (problem) {
      setError(problem instanceof ApiProblem ? (problem.detail ?? problem.title) : "Sign-in failed.");
    } finally {
      setBusy(false);
      setPassword("");
    }
  }

  return (
    <form className="sign-in" aria-label="Sign in" onSubmit={(event) => void submit(event)}>
      <h1>Sign in to FRIIS</h1>
      <label htmlFor="email">Email</label>
      <input
        id="email"
        type="email"
        autoComplete="username"
        required
        value={email}
        onChange={(change) => setEmail(change.target.value)}
      />
      <label htmlFor="password">Password</label>
      <input
        id="password"
        type="password"
        autoComplete="current-password"
        required
        value={password}
        onChange={(change) => setPassword(change.target.value)}
      />
      {error && (
        <p role="alert" className="sign-in__error">
          {error}
        </p>
      )}
      <button type="submit" className="button" disabled={busy}>
        {busy ? "Signing in…" : "Sign in"}
      </button>
      <p className="quiet">No account? Ask your FRIIS administrator.</p>
    </form>
  );
}
