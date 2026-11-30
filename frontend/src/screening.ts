import type { DocumentScreening } from "./api/types";

/**
 * What the document screener (agent A9) did to an upload before it was stored, as
 * sentences a reader can take in at a glance (ADR-019). The API reports counts and page
 * numbers only; this puts words round them and decides nothing.
 */

/** Each kind of thing that is masked, as more than one of it is written. */
const SEVERAL: Record<string, string> = {
  "email address": "email addresses",
  "phone number": "phone numbers",
  "account number": "account numbers",
  "card number": "card numbers",
  "ID number": "ID numbers",
  "key or password": "keys or passwords",
};

/** "2", "2 and 5", "2, 5 and 9". */
function listed(parts: (string | number)[]): string {
  const last = parts[parts.length - 1];
  return parts.length < 2 ? `${last}` : `${parts.slice(0, -1).join(", ")} and ${last}`;
}

export function screeningSaid(screening: DocumentScreening | null | undefined): string[] {
  if (!screening) return [];
  const said: string[] = [];
  // Page 0 stands for the file's own name.
  if (screening.withheld_pages.includes(0)) {
    said.push("The file's own name gave an order and is not kept.");
  }
  const pages = screening.withheld_pages.filter((page) => page > 0);
  if (pages.length > 0) {
    said.push(
      `Taken out: text on page${pages.length === 1 ? "" : "s"} ${listed(pages)} that gave its reader an order.`,
    );
  }
  const masked = Object.entries(screening.masked).filter(([, count]) => count > 0);
  if (masked.length > 0) {
    const each = masked.map(([kind, count]) => `${count} ${count === 1 ? kind : (SEVERAL[kind] ?? `${kind}s`)}`);
    said.push(`Masked: ${each.join(", ")}.`);
  }
  if (screening.measured === 0) {
    said.push("Not measured against the shipped documents: no embedding model is set here.");
  } else {
    const close = `${screening.related} of ${screening.measured} passages measured are close to the policy documents that ship with FRIIS`;
    said.push(screening.judged_by === "model" ? `${close}, and GPT-5 Mini judged it the same subject.` : `${close}.`);
  }
  return said;
}

/**
 * Whether one of an answer's sources is a passage of an uploaded document. FRIIS's own
 * policy documents are numbered below 100 and an upload from 101 (ADR-018), which is how
 * the API tells them apart as well (`summary.from_upload`).
 */
export function fromUpload(source: string): boolean {
  const found = /^FRIIS-DOC-(\d{3})\b/.exec(source);
  return found !== null && Number(found[1]) >= 100;
}

