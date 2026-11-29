"use client";

import { useEffect, useRef, useState } from "react";

import { type Api, ApiProblem } from "../api/client";
import type { CorpusDocument, DocumentList, Role } from "../api/types";
import { screeningSaid } from "../screening";
import { Icon } from "./Icon";

/**
 * The documents strip under the question box (ADR-018): what FRIIS searches, and the
 * way to add a policy document to it.
 *
 * It is drawn only where uploads are switched on (`FRIIS_UPLOADS=on`); elsewhere, and
 * when the list cannot be read, the question box is what it always was. A reader picks
 * a PDF, the API reads and stores it, and the strip says what became of it: shared with
 * every question at once for one of the four roles, the reader's own until a reviewer
 * shares it for a visitor, and what the document screener masked or took out of it on
 * the way (ADR-019). The API decides all of that; this only says it.
 *
 * A file that is plainly no PDF or is over the limit is refused here without being
 * sent. That is a courtesy: the API checks the same, and more, whatever a page sends.
 */
/** "1 page", "2 pages": a count with its word. */
function counted(count: number, word: string): string {
  return `${count} ${word}${count === 1 ? "" : "s"}`;
}

export function DocumentsBar({ api, role }: { api: Api; role: Role }) {
  const [list, setList] = useState<DocumentList | null>(null);
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState<{ kind: "ok" | "problem"; text: string } | null>(null);
  const [removing, setRemoving] = useState<string | null>(null); // the upload asked about
  const picker = useRef<HTMLInputElement>(null);

  const [again, setAgain] = useState(0); // read the list again: after an upload, a removal

  useEffect(() => {
    let current = true;
    // The strip is an extra: where the list cannot be read there is none, and the
    // question box is what it always was.
    Promise.resolve()
      .then(() => api.documents(role))
      .then(
        (found) => current && setList(found),
        () => current && setList(null),
      );
    return () => {
      current = false;
    };
  }, [api, role, again]);

  if (!list || list.uploads !== "on") return null;
  const { limits } = list;
  const shippedCount = list.documents.filter((document) => !document.uploaded).length;
  const uploadedCount = list.documents.filter((document) => document.uploaded && document.shared).length;
  const mine = list.documents.filter((document) => document.uploaded && document.yours);

  function why(caught: unknown): string {
    if (caught instanceof ApiProblem) return caught.detail ?? caught.message;
    return "Something went wrong. Nothing was changed.";
  }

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
          `Stored as ${stored.doc_id}: ${counted(stored.pages, "page")}, ${counted(stored.passages, "passage")}.`,
          reach,
          ...screeningSaid(stored.screening),
        ].join(" "),
      });
      setAgain((count) => count + 1);
    } catch (caught) {
      setSaid({ kind: "problem", text: why(caught) });
    } finally {
      setBusy(false);
    }
  }

  async function remove(document: CorpusDocument) {
    setRemoving(null);
    setBusy(true);
    try {
      await api.removeDocument(role, document.doc_id);
      setSaid({ kind: "ok", text: `${document.name ?? document.doc_id} is removed.` });
      setAgain((count) => count + 1);
    } catch (caught) {
      setSaid({ kind: "problem", text: why(caught) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="docs" aria-label="Documents">
      <div className="docs__row">
        <p className="docs__what">
          <Icon name="doc" size={15} />
          FRIIS searches {shippedCount} policy documents
          {uploadedCount > 0 && ` and ${uploadedCount} uploaded`}.
        </p>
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
        <button
          type="button"
          className="icon-button docs__add"
          disabled={busy}
          onClick={() => picker.current?.click()}
        >
          {busy ? <span className="spinner" aria-hidden="true" /> : <Icon name="plus" size={15} />}
          <span>Upload a policy document</span>
        </button>
      </div>
      <p className="docs__limits quiet">
        A PDF with text, up to {limits.megabytes} MB and {limits.pages} pages. You may hold{" "}
        {limits.each}. FRIIS keeps its passages, not the file. Before it is stored, text that gives
        its reader an order is taken out, personal data and keys are masked, and a document about
        another subject is refused.
      </p>
      {said &&
        (said.kind === "ok" ? (
          <p className="docs__said" role="status">
            <Icon name="check" size={14} />
            {said.text}
          </p>
        ) : (
          <p className="docs__said docs__said--problem" role="alert">
            <Icon name="warning" size={14} />
            {said.text}
          </p>
        ))}
      {mine.length > 0 && (
        <ul className="docs__mine" role="list" aria-label="Your uploads">
          {mine.map((document) => (
            <li key={document.doc_id}>
              <span className="docs__name">{document.name}</span>
              <span className="mono quiet">{document.doc_id}</span>
              <span className="quiet">
                {counted(document.pages, "page")}, {counted(document.passages, "passage")}
              </span>
              <span className={`chip ${document.shared ? "chip--code" : ""}`}>
                {document.shared ? "Shared with every question" : "Only your questions read it"}
              </span>
              {document.screening && (
                <span className="docs__screened quiet">{screeningSaid(document.screening).join(" ")}</span>
              )}
              {removing === document.doc_id ? (
                <span className="docs__ask">
                  Remove it for good?
                  <button type="button" className="icon-button" onClick={() => void remove(document)}>
                    <span>Remove it</span>
                  </button>
                  <button type="button" className="icon-button" onClick={() => setRemoving(null)}>
                    <span>Keep it</span>
                  </button>
                </span>
              ) : (
                <button
                  type="button"
                  className="icon-button"
                  aria-label={`Remove ${document.name ?? document.doc_id}`}
                  disabled={busy}
                  onClick={() => setRemoving(document.doc_id)}
                >
                  <Icon name="close" size={14} />
                  <span>Remove</span>
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
