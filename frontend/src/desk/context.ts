"use client";

import { createContext, useContext } from "react";

import type { Api } from "../api/client";
import type { Role } from "../api/types";
import type { Session } from "../auth";

/** What every screen is given: the API it talks to, and who is asking. */
export interface DeskValue {
  api: Api;
  apiUrl: string;
  /** Who is asking: the signed-in user's role, or the one chosen in development. */
  role: Role;
  /** A risk manager, a compliance officer or the CIO. */
  reviewer: boolean;
  /** Someone signed in; null in development, where the role is chosen in the page. */
  session: Session | null;
  chooseRole: (role: Role) => void;
  /** Tickets waiting for a decision; null when not known, or not a reviewer's to see. */
  waiting: number | null;
  /** Count the waiting tickets again: after a decision, or an answer that opened one. */
  recount: () => void;
}

export const DeskContext = createContext<DeskValue | null>(null);

export function useDesk(): DeskValue {
  const desk = useContext(DeskContext);
  if (!desk) throw new Error("useDesk() needs <Desk> above it");
  return desk;
}
