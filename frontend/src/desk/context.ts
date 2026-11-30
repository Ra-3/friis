"use client";

import { createContext, useContext } from "react";

import type { Api } from "../api/client";
import type { Role } from "../api/types";
import type { Session } from "../auth";
import type { Conversation } from "../views/AskView";

/** What every screen is given: the API it talks to, and who is asking. */
export interface DeskValue {
  api: Api;
  apiUrl: string;
  /** Who is asking: the signed-in user's role, or the one chosen in development. */
  role: Role;
  /** A risk manager, a compliance officer or the CIO. */
  reviewer: boolean;
  /** A visitor's login (ADR-016): every screen of its role, and nothing that changes
      anything. The screens hide the decision on a ticket and the ingestion run. */
  protected: boolean;
  /** Someone signed in; null in development, where the role is chosen in the page. */
  session: Session | null;
  chooseRole: (role: Role) => void;
  /** Tickets waiting for a decision; null when not known, or not a reviewer's to see. */
  waiting: number | null;
  /** Count the waiting tickets again: after a decision, or an answer that opened one. */
  recount: () => void;
  /** The conversation on the Ask screen, kept while another screen is open. In this page's
      memory alone: a reload starts again, and another login is another reader. */
  recall: () => Conversation | null;
  keep: (conversation: Conversation) => void;
}

export const DeskContext = createContext<DeskValue | null>(null);

/** What the one screen outside the login is given: the API, and nobody who is asking.
    Its proof is the signed link its address carries (the page behind an email's button). */
export const OutsideContext = createContext<{ api: Api } | null>(null);

export function useOutside(): { api: Api } {
  const outside = useContext(OutsideContext);
  if (!outside) throw new Error("useOutside() needs <Desk> above it, at an address outside the login");
  return outside;
}

export function useDesk(): DeskValue {
  const desk = useContext(DeskContext);
  if (!desk) throw new Error("useDesk() needs <Desk> above it");
  return desk;
}
