"use client";

import { useRef, useState } from "react";

import { type Api, ApiProblem } from "../api/client";
import type { CorpusDocument, DocumentList, Role } from "../api/types";
import { counted, whenOf } from "../documents";
import { screeningSaid } from "../screening";
import { Icon } from "./Icon";

/**
 * Where policy documents are added, up to five together (ADR-021; on the Documents screen
 * since ADR-020).
 *
 * A reader chooses PDFs. The API checks each one and stores nothing: it reads and screens
 * the file and says what an upload of it would keep, or why it would be refused. Once a
 * file has passed, the box asks whether to ingest, and one button ingests all that passed,
 * one after another. A file that is refused then stops none of the others.
 *
 * The files stay in the browser until they are ingested, so a list that is left behind
 * leaves nothing on the service. What the API decides is said here and decided there: a
 * file that is plainly no PDF or is over the limit is refused here without being sent, and
 * the API checks the same, and more, whatever a page sends.
 */

type State = "waiting" | "checking" | "ready" | "refused" | "ingesting" | "ingested";
type Item = { key: number; file: File; state: State; says: string[] };

const WORDS: Record<State, string> = {
  waiting: "Waiting",
  checking: "Checking…",
  ready: "Ready",
  refused: "Not accepted",
  ingesting: "Ingesting…",
  ingested: "Ingested",
};
const BADGES: Record<State, string> = {
  waiting: "badge",
  checking: "badge",
  ready: "badge badge--ok",
  refused: "badge badge--bad",
  ingesting: "badge",
  ingested: "badge badge--ok",
};
// Answers that say "not now" and not "not this file": it stays on the list, to be tried again.
const NOT_NOW = new Set([429, 503]);

function why(caught: unknown): string {
  return caught instanceof ApiProblem
    ? (caught.detail ?? caught.message)
    : "Something went wrong. Nothing was changed.";
}

function tryAgain(caught: unknown): boolean {
  return caught instanceof ApiProblem && (caught.status === null || NOT_NOW.has(caught.status));
}

/** Why a file need not be sent at all; null when the API is to say. */
function plainly(file: File, limits: DocumentList["limits"]): string | null {
  const pdf = file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf");
  if (!pdf) return "This is not a PDF.";
  if (file.size > limits.megabytes * 1024 * 1024) return `This file is larger than ${limits.megabytes} MB.`;
  return null;
}

function same(one: File, other: File): boolean {
  return one.name === other.name && one.size === other.size && one.lastModified === other.lastModified;
}

/** What is said once documents were ingested: who reads them, and until when. */
function ingestedSaid(stored: CorpusDocument[]): string {
  const one = stored.length === 1;
  const done = `${counted(stored.length, "document")} ${one ? "is" : "are"} ingested.`;
  const shared = stored.filter((document) => document.shared).length;
  const waiting = stored.length - shared;
  if (waiting === 0) return `${done} Every question searches ${one ? "it" : "them"} from now on.`;
  // Some of each: login is off, and an order was taken out of the ones that wait.
  const who =
    shared > 0
      ? `Every question searches ${shared} of them from now on, and ${waiting} ${waiting === 1 ? "waits" : "wait"} for a reviewer.`
      : `Only your questions read ${one ? "it" : "them"} until a reviewer shares ${one ? "it" : "them"}.`;
  const ends = stored.map((document) => document.kept_until).filter((at) => at != null);
  const until = whenOf(ends.sort()[0]);
  return [done, who, until && `What nobody shares is removed by itself on ${until}.`].filter(Boolean).join(" ");
}

export function UploadBox({
  api,
  role,
  list,
  onStored,
}: {
  api: Api;
  role: Role;
  list: DocumentList;
  /** Documents were ingested: the lists on the screen are older than they are. */
  onStored: (documents: CorpusDocument[]) => void;
}) {
  const [items, setItems] = useState<Item[]>([]);
  const [busy, setBusy] = useState<"checking" | "ingesting" | null>(null);
  const [left, setLeft] = useState<string | null>(null); // files there was no room for
  const [done, setDone] = useState<string | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const keys = useRef(0);
  const { limits } = list;

  if (list.uploads !== "on") {
    return (
      <section className="panel add" aria-label="Add documents">
        <p className="quiet">
          Uploads are switched off here (FRIIS_UPLOADS), so FRIIS answers from the policy documents
          alone.
        </p>
      </section>
    );
  }

  const held = list.documents.filter((document) => document.uploaded && document.yours).length;
  const ready = items.filter((item) => item.state === "ready");
  const full = held >= limits.each;

  function set(key: number, changes: Partial<Item>) {
    setItems((current) => current.map((item) => (item.key === key ? { ...item, ...changes } : item)));
  }

  async function check(files: File[]) {
    const waiting = items.filter((item) => item.state === "ready");
    const fresh: Item[] = [];
    let room = limits.each - held - waiting.length;
    let over = 0;
    for (const file of files) {
      if ([...waiting, ...fresh].some((item) => same(item.file, file))) continue;
      const refused = plainly(file, limits);
      if (!refused && room === 0) {
        over += 1;
        continue;
      }
      if (!refused) room -= 1;
      const key = (keys.current += 1);
      fresh.push({ key, file, state: refused ? "refused" : "waiting", says: refused ? [refused] : [] });
    }
    setItems([...waiting, ...fresh]);
    setDone(null);
    setLeft(
      over > 0
        ? `${counted(over, "file")} ${over === 1 ? "was" : "were"} left out: you may hold ${limits.each} uploads, and you hold ${held}.`
        : null,
    );
    setBusy("checking");
    for (const { key, file, state } of fresh) {
      if (state !== "waiting") continue;
      set(key, { state: "checking" });
      try {
        const found = await api.checkDocument(role, file);
        const size = `${counted(found.pages, "page")}, ${counted(found.passages, "passage")}.`;
        set(key, { state: "ready", says: [size, ...screeningSaid(found.screening)] });
      } catch (caught) {
        set(key, { state: "refused", says: [why(caught)] });
      }
    }
    setBusy(null);
  }

  async function ingest() {
    const stored: CorpusDocument[] = [];
    setBusy("ingesting");
    setDone(null);
    setLeft(null);
    for (const { key, file } of ready) {
      set(key, { state: "ingesting" });
      try {
        const document = await api.uploadDocument(role, file);
        stored.push(document);
        const what = `${document.doc_id}: ${counted(document.pages, "page")}, ${counted(document.passages, "passage")}.`;
        set(key, { state: "ingested", says: [what, ...screeningSaid(document.screening)] });
      } catch (caught) {
        set(key, { state: tryAgain(caught) ? "ready" : "refused", says: [why(caught)] });
      }
    }
    setBusy(null);
    if (stored.length > 0) {
      setDone(ingestedSaid(stored));
      onStored(stored);
    }
  }

  return (
    <section className="panel add" aria-label="Add documents">
      <div className="add__row">
        <div>
          <h2>Add documents</h2>
          <p className="quiet">
            Up to {limits.each} PDFs with text, each up to {limits.megabytes} MB and {limits.pages} pages.
            FRIIS checks them first and stores nothing; then you ingest them together. It keeps a
            document&apos;s passages, not the file: text that gives its reader an order is taken out,
            personal data and keys are masked, and a document about another subject is refused.
          </p>
          <p className="quiet">
            With login on, only your questions read what you add until a reviewer shares it
            {limits.keep_hours > 0 &&
              `, and what nobody shares is removed by itself after ${counted(limits.keep_hours, "hour")}`}
            .
          </p>
          {full && items.length === 0 && (
            <p className="quiet">
              You hold {held} uploads, which is the most. Remove one to add another.
            </p>
          )}
        </div>
        <input
          ref={picker}
          type="file"
          multiple
          accept="application/pdf,.pdf"
          className="visually-hidden"
          aria-label="PDFs to ingest"
          onChange={(change) => {
            const files = [...(change.target.files ?? [])];
            change.target.value = ""; // the same file may be chosen again after a refusal
            if (files.length > 0) void check(files);
          }}
        />
        <button
          type="button"
          className={`button${ready.length > 0 ? " button--plain" : ""}`}
          disabled={busy !== null || full}
          onClick={() => picker.current?.click()}
        >
          <Icon name="plus" size={16} />
          <span>{ready.length > 0 ? "Choose more PDFs" : "Choose PDFs"}</span>
        </button>
      </div>

      {items.length > 0 && (
        <ul className="batch" role="list" aria-label="Files to ingest">
          {items.map((item) => (
            <li key={item.key} className={`batch__file batch__file--${item.state}`}>
              <p className="batch__head">
                <strong className="documents__name">{item.file.name}</strong>
                <span className={BADGES[item.state]}>
                  {(item.state === "checking" || item.state === "ingesting") && (
                    <span className="spinner" aria-hidden="true" />
                  )}
                  {(item.state === "ready" || item.state === "ingested") && <Icon name="check" size={12} />}
                  {item.state === "refused" && <Icon name="warning" size={12} />}
                  <span>{WORDS[item.state]}</span>
                </span>
              </p>
              {busy === null && item.state !== "ingested" && (
                <button
                  type="button"
                  className="icon-button"
                  aria-label={`Take ${item.file.name} off the list`}
                  onClick={() => setItems((current) => current.filter((other) => other.key !== item.key))}
                >
                  <Icon name="close" size={14} />
                </button>
              )}
              {item.says.length > 0 && (
                <p className="batch__says">
                  {item.says.map((line) => (
                    <span key={line}>{line}</span>
                  ))}
                </p>
              )}
            </li>
          ))}
        </ul>
      )}

      {(items.length > 0 || left) && (
        <div className="batch__foot">
          <div>
            <p className={done ? "said" : undefined} role="status">
              {done && <Icon name="check" size={14} />}
              <span>{saidNow(items, ready, busy, done)}</span>
            </p>
            {left && <p className="quiet">{left}</p>}
          </div>
          {ready.length > 0 && busy !== "checking" && (
            <button type="button" className="button" disabled={busy !== null} onClick={() => void ingest()}>
              {busy === "ingesting" ? (
                <span className="spinner" aria-hidden="true" />
              ) : (
                <Icon name="database" size={16} />
              )}
              <span>Ingest {counted(ready.length, "document")}</span>
            </button>
          )}
          {busy === null && items.length > 0 && (
            <button
              type="button"
              className="button button--plain"
              onClick={() => {
                setItems([]);
                setDone(null);
                setLeft(null);
              }}
            >
              Clear
            </button>
          )}
        </div>
      )}
    </section>
  );
}

/** Where the list stands, in one sentence: it is read out as it changes. */
function saidNow(
  items: Item[],
  ready: Item[],
  busy: "checking" | "ingesting" | null,
  done: string | null,
): string {
  if (busy === "checking") return `Checking ${counted(items.length, "file")}…`;
  if (busy === "ingesting") return "Ingesting, one after another…";
  if (done) return done;
  if (ready.length === 0) return items.length > 0 ? "None of these files can be ingested." : "";
  const of = ready.length < items.length ? ` of ${counted(items.length, "file")}` : ` ${ready.length === 1 ? "file" : "files"}`;
  return `${ready.length}${of} ${ready.length === 1 ? "is" : "are"} ready to ingest.`;
}

/** What became of a share or a removal: in words, with its icon. */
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
