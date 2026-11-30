"use client";

import { useRef, useState } from "react";

import { type Api, ApiProblem } from "../api/client";
import type { CorpusDocument, DocumentList, Role } from "../api/types";
import { counted } from "../documents";
import { screeningSaid } from "../screening";
import { Icon } from "./Icon";

/**
 * Where a policy document is added (ADR-018, on the Documents screen since ADR-020).
 *
 * A reader picks a PDF, the API reads, screens and stores it, and the box says what
 * became of it: shared with every question at once for one of the four roles, the
 * reader's own until a reviewer shares it for a visitor, and what the document screener
 * masked or took out of it on the way (ADR-019). The API decides all of that; this only
 * says it. Where uploads are switched off the box says so, and offers nothing that would
 * be refused.
 *
 * A file that is plainly no PDF or is over the limit is refused here without being
 * sent. That is a courtesy: the API checks the same, and more, whatever a page sends.
 */
export function UploadBox({
  api,
  role,
  list,
  onStored,
}: {
  api: Api;
  role: Role;
  list: DocumentList;
  /** A document was stored: the lists on the screen are older than it. */
  onStored: (document: CorpusDocument) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState<{ kind: "ok" | "problem"; text: string } | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const { limits } = list;

  async function send(file: File) {
    const pdf = file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf");
    if (!pdf) return setSaid({ kind: "problem", text: "Choose a PDF." });
    if (file.size > limits.megabytes * 1024 * 1024) {
      return setSaid({ kind: "problem", text: `This file is larger than ${limits.megabytes} MB.` });
    }
    setBusy(true);
    setSaid(null);
    try {
      const stored = await api.uploadDocument(role, file);
      const reach = stored.shared
        ? "Every question searches it from now on."
        : "Only your questions read it until a reviewer shares it.";
      setSaid({
        kind: "ok",
        text: [
          `${stored.name ?? "The document"} is stored as ${stored.doc_id}: ${counted(stored.pages, "page")}, ${counted(stored.passages, "passage")}.`,
          reach,
          ...screeningSaid(stored.screening),
        ].join(" "),
      });
      onStored(stored);
    } catch (caught) {
      setSaid({
        kind: "problem",
        text:
          caught instanceof ApiProblem
            ? (caught.detail ?? caught.message)
            : "Something went wrong. Nothing was changed.",
      });
    } finally {
      setBusy(false);
    }
  }

  if (list.uploads !== "on") {
    return (
      <section className="panel add" aria-label="Add a document">
        <p className="quiet">
          Uploads are switched off here (FRIIS_UPLOADS), so FRIIS answers from the policy documents
          alone.
        </p>
      </section>
    );
  }
  return (
    <section className="panel add" aria-label="Add a document">
      <div className="add__row">
        <div>
          <h2>Add a document</h2>
          <p className="quiet">
            A PDF with text, up to {limits.megabytes} MB and {limits.pages} pages. You may hold{" "}
            {limits.each}. FRIIS keeps its passages, not the file. Before it is stored, text that gives
            its reader an order is taken out, personal data and keys are masked, and a document about
            another subject is refused.
          </p>
        </div>
        <input
          ref={picker}
          type="file"
          accept="application/pdf,.pdf"
          className="visually-hidden"
          aria-label="A PDF to upload"
          onChange={(change) => {
            const file = change.target.files?.[0];
            change.target.value = ""; // the same file may be chosen again after a refusal
            if (file) void send(file);
          }}
        />
        <button type="button" className="button" disabled={busy} onClick={() => picker.current?.click()}>
          {busy ? <span className="spinner" aria-hidden="true" /> : <Icon name="plus" size={16} />}
          <span>Upload a policy document</span>
        </button>
      </div>
      {said && <Said said={said} />}
    </section>
  );
}

/** What became of an upload, a share or a removal: in words, with its icon. */
export function Said({ said }: { said: { kind: "ok" | "problem"; text: string } }) {
  return said.kind === "ok" ? (
    <p className="said" role="status">
      <Icon name="check" size={14} />
      {said.text}
    </p>
  ) : (
    <p className="said said--problem" role="alert">
      <Icon name="warning" size={14} />
      {said.text}
    </p>
  );
}
