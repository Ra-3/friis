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
 * Sign in with Auth0. The button leaves for Auth0's own login page; this page never
 * sees a password. `problem` is set when a login did not get the user in: Auth0 let
 * them in and FRIIS did not (the login has no FRIIS role yet), Auth0 sent them back
 * with an error, or a login ended. They may then log in again, or log out of Auth0 to
 * come back as someone else.
 */
export function Auth0SignIn({
  problem,
  onLogin,
  onLogout,
}: {
  problem: string | null;
  onLogin: () => void;
  onLogout: () => void;
}) {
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
        <button type="button" className="button" onClick={onLogin}>
          Log in with Auth0
        </button>
      )}
      <p className="quiet">
        You log in on Auth0&apos;s page and come back here. No account? Ask your FRIIS administrator.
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
