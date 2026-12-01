import type { CorpusDocument } from "./api/types";
import { ROLES } from "./roles";

/** A document, a moment and a person, as the Documents screen writes them (ADR-020). */

/** "1 page", "2 pages": a count with its word. */
export function counted(count: number, word: string): string {
  return `${count} ${word}${count === 1 ? "" : "s"}`;
}

/** What a document is called. A policy document's file is "03_Regulatory_….pdf": its
    number and its underscores are the file's, not the document's. An upload is called
    what its file was called, as it was sent. */
export function titleOf(document: Pick<CorpusDocument, "doc_id" | "name" | "uploaded">): string {
  if (!document.name) return document.doc_id;
  if (document.uploaded) return document.name;
  return document.name.replace(/\.pdf$/i, "").replace(/^\d+_/, "").replaceAll("_", " ");
}

/** A moment, in the reader's own time zone; null for one that was not kept. */
export function whenOf(at: string | null | undefined): string | null {
  if (!at) return null;
  return new Date(at).toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/** The day of a moment, in the reader's own time zone. */
export function dayOf(at: string): string {
  return new Date(at).toLocaleDateString(undefined, { year: "numeric", month: "long", day: "numeric" });
}

/** The time of day of a moment, in the reader's own time zone. */
export function timeOf(at: string): string {
  return new Date(at).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
}

/** Who did something, by the role the API recorded. Nobody is named. */
export function whoOf(role: string | null | undefined): string | null {
  if (!role) return null;
  if (role.includes("protected")) return "a visitor in a protected view";
  // An upload nobody shared within its hours is removed by the service (ADR-021).
  if (role === "automatic") return "FRIIS itself, because nobody shared it in time";
  return `a ${ROLES.find((known) => known.value === role)?.label.toLowerCase() ?? role}`;
}
