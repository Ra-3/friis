"use client";

import { Fragment, useCallback, useEffect, useState } from "react";

import { type Api, ApiProblem } from "../api/client";
import type { CorpusDocument, DocumentChange, DocumentChanges, DocumentList, Role } from "../api/types";
import { DocumentPopup } from "../components/DocumentPopup";
import { Icon, type IconName } from "../components/Icon";
import { Said, UploadBox } from "../components/UploadBox";
import { counted, dayOf, timeOf, titleOf, whenOf, whoOf } from "../documents";
import { screeningSaid } from "../screening";

/**
 * The Documents screen (ADR-020): what every question searches, what was added to it or
 * removed, and the way to add a document.
 *
 * The policy documents ship with FRIIS and stay as they are: each is opened in a popup,
 * and none is changed from here. An upload is opened the same way, shared by a reviewer
 * who may act, and removed by its uploader or by such a reviewer; both ask first. What a
 * caller may do, and whose names they are told, is the API's decision: this draws what it
 * answers, and the API refuses the rest whatever a page shows.
 */

type Ask = { what: "share" | "remove"; document: CorpusDocument };

const SIGNS: Record<DocumentChange["change"], IconName> = {
  added: "plus",
  shared: "check",
  removed: "minus",
  ingested: "refresh",
};
const VERBS: Record<DocumentChange["change"], string> = {
  added: "Added",
  shared: "Shared",
  removed: "Removed",
  ingested: "Ingested",
};

function why(caught: unknown): string {
  return caught instanceof ApiProblem
    ? (caught.detail ?? caught.message)
    : "Something went wrong. Nothing was changed.";
}

function asProblem(caught: unknown, title: string): ApiProblem {
  return caught instanceof ApiProblem ? caught : new ApiProblem(title, null);
}

/** A file's name. It may have no spaces, so a narrow column may break it at its underscores. */
function FileName({ name }: { name: string }) {
  const parts = name.split("_");
  return parts.map((part, at) => (
    <Fragment key={at}>
      {part}
      {at < parts.length - 1 && (
        <>
          _<wbr />
        </>
      )}
    </Fragment>
  ));
}

/** The seven policy documents: each with its PDF's name, and when it was last ingested. */
function PolicyDocuments({
  documents,
  onOpen,
}: {
  documents: CorpusDocument[];
  onOpen: (document: CorpusDocument) => void;
}) {
  const untimed = documents.some((document) => !document.ingested_at);
  return (
    <section className="panel" aria-label="The policy documents">
      <header className="documents__head">
        <h2>Policy documents</h2>
        <p className="quiet">They ship with FRIIS and stay as they are: nobody adds to them or removes one here.</p>
      </header>
      {documents.length === 0 ? (
        <p className="empty">
          <Icon name="doc" size={22} />
          No document has been ingested yet. A reviewer can run the ingestion under Admin, Ingestion.
        </p>
      ) : (
        <div className="rows__scroll">
          <table className="documents__table" aria-label="Policy documents">
            <thead>
              <tr>
                <th scope="col">Document</th>
                <th scope="col">Last ingested</th>
                <th scope="col">
                  <span className="visually-hidden">View</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {documents.map((document) => {
                const title = titleOf(document);
                return (
                  <tr key={document.doc_id}>
                    <th scope="row">
                      <span className="documents__name">{title}</span>
                      {document.name && (
                        <span className="mono documents__file">
                          <FileName name={document.name} />
                        </span>
                      )}
                      <span className="documents__facts">
                        <span className="mono documents__id">{document.doc_id}</span>
                        <span>
                          {counted(document.pages, "page")}, {counted(document.passages, "passage")}
                        </span>
                      </span>
                    </th>
                    <td className="documents__when">
                      {whenOf(document.ingested_at) ?? <span className="quiet">Not recorded</span>}
                    </td>
                    <td className="documents__actions">
                      <button
                        type="button"
                        className="icon-button"
                        aria-label={`View ${title}`}
                        onClick={() => onOpen(document)}
                      >
                        <Icon name="doc" size={14} />
                        <span>View</span>
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {untimed && (
        <p className="quiet documents__note">
          A document that says &ldquo;Not recorded&rdquo; was ingested before FRIIS kept the time. The next
          ingestion (Admin, Ingestion) records it.
        </p>
      )}
    </section>
  );
}

function readBy(document: CorpusDocument): string {
  if (document.shared) return "Shared with every question";
  return document.yours ? "Only your questions read it" : "Waiting: only its uploader's questions read it";
}

/** One upload: what it is, who reads it, what the screener did, and what may be done. */
function Upload({
  document,
  list,
  asked,
  busy,
  onOpen,
  onAsk,
  onAct,
}: {
  document: CorpusDocument;
  list: DocumentList;
  asked: Ask["what"] | null;
  busy: boolean;
  onOpen: (document: CorpusDocument) => void;
  onAsk: (ask: Ask | null) => void;
  onAct: (ask: Ask) => void;
}) {
  const name = titleOf(document);
  const on = list.uploads === "on"; // off, the API refuses a share and a removal
  const mayShare = on && !document.shared && list.may_share;
  const mayRemove = on && (list.may_share || document.yours);
  const who = document.yours ? "you" : whoOf(document.uploaded_role);
  return (
    <li className="upload">
      <p className="upload__head">
        <strong className="documents__name">
          <FileName name={name} />
        </strong>
        <span className="mono documents__id">{document.doc_id}</span>
      </p>
      <div className="upload__actions">
        <button type="button" className="icon-button" aria-label={`View ${name}`} onClick={() => onOpen(document)}>
          <Icon name="doc" size={14} />
          <span>View</span>
        </button>
        {mayShare && (
          <button
            type="button"
            className="icon-button"
            aria-label={`Share ${name}`}
            disabled={busy}
            onClick={() => onAsk({ what: "share", document })}
          >
            <Icon name="check" size={14} />
            <span>Share</span>
          </button>
        )}
        {mayRemove && (
          <button
            type="button"
            className="icon-button"
            aria-label={`Remove ${name}`}
            disabled={busy}
            onClick={() => onAsk({ what: "remove", document })}
          >
            <Icon name="close" size={14} />
            <span>Remove</span>
          </button>
        )}
      </div>
      <div className="upload__what">
        <p>
          <span className={`chip ${document.shared ? "chip--code" : "chip--upload"}`}>{readBy(document)}</span>
        </p>
        <p className="quiet">
          {counted(document.pages, "page")}, {counted(document.passages, "passage")}. Ingested{" "}
          {whenOf(document.ingested_at) ?? "at a time that was not recorded"}
          {who && `, uploaded by ${who}`}.
        </p>
        {document.kept_until && (
          <p className="quiet">
            Removed by itself on {whenOf(document.kept_until)}, unless a reviewer shares it.
          </p>
        )}
        {document.screening && <p className="quiet">{screeningSaid(document.screening).join(" ")}</p>}
        {asked && (
          <p className="asks">
            <span>
              {asked === "share"
                ? "Every question will search it, and its passages may be quoted to every reader."
                : "Its passages and its vectors are removed for good. Its name stays in the history."}
            </span>
            <button type="button" className="button button--plain" onClick={() => onAct({ what: asked, document })}>
              {asked === "share" ? "Share it" : "Remove it"}
            </button>
            <button type="button" className="button button--plain" onClick={() => onAsk(null)}>
              {asked === "share" ? "Not yet" : "Keep it"}
            </button>
          </p>
        )}
      </div>
    </li>
  );
}

/** One line of the history: the sign, what happened to which PDF, when, and by whom. */
function Line({
  change,
  here,
  onOpen,
}: {
  change: DocumentChange;
  /** The document, while it is still listed: its name then opens it. A removed one's number
      is never given again, so it names no other. */
  here: CorpusDocument | undefined;
  onOpen: (document: CorpusDocument) => void;
}) {
  const name = change.name ?? `The ${counted(change.documents, "policy document")}`;
  const who = change.change === "shared" ? "a reviewer" : whoOf(change.role);
  return (
    <li className={`ledger__line ledger__line--${change.change}`}>
      <span className="ledger__sign" aria-hidden="true">
        <Icon name={SIGNS[change.change]} size={14} />
      </span>
      <p className="ledger__what">
        <strong>{VERBS[change.change]}</strong>{" "}
        {here ? (
          <button type="button" className="link" onClick={() => onOpen(here)}>
            <FileName name={name} />
          </button>
        ) : (
          <span>
            <FileName name={name} />
          </span>
        )}
      </p>
      <p className="ledger__how">
        {timeOf(change.at)}
        {who && ` by ${who}`}
        {change.change === "ingested" ? `, ${counted(change.passages, "passage")}.` : "."}{" "}
        {change.change === "added" && !change.shared && "Only its uploader's questions read it. "}
        {change.change === "removed" && !change.shared && "It was never shared. "}
        {change.doc_id && <span className="mono documents__id">{change.doc_id}</span>}
      </p>
    </li>
  );
}

/** What was added, shared and removed, newest first, a day at a time. */
function History({
  told,
  problem,
  documents,
  onOpen,
}: {
  told: DocumentChanges | null;
  problem: ApiProblem | null;
  documents: CorpusDocument[];
  onOpen: (document: CorpusDocument) => void;
}) {
  const days: { day: string; changes: DocumentChange[] }[] = [];
  for (const change of told?.changes ?? []) {
    const day = dayOf(change.at);
    const last = days[days.length - 1];
    if (last?.day === day) last.changes.push(change);
    else days.push({ day, changes: [change] });
  }
  return (
    <section className="panel ledger" aria-label="Added and removed">
      <header className="documents__head">
        <h2>Added and removed</h2>
        <p className="quiet">
          {told && told.changes.length < told.total
            ? `The newest ${told.changes.length} of ${told.total}.`
            : "Newest first."}
        </p>
      </header>
      {problem && (
        <p className="problem" role="alert">
          <strong>{problem.title}.</strong> {problem.detail}
        </p>
      )}
      {!told && !problem && <span className="skeleton" />}
      {told && told.changes.length === 0 && (
        <p className="quiet">Nothing has been added or removed yet.</p>
      )}
      {days.length > 0 && (
        <div className="ledger__days">
          {days.map(({ day, changes }) => (
            <div key={day}>
              <h3>{day}</h3>
              <ol role="list">
                {changes.map((change) => (
                  <Line
                    key={`${change.change}-${change.doc_id}-${change.at}`}
                    change={change}
                    here={documents.find((document) => document.doc_id === change.doc_id)}
                    onOpen={onOpen}
                  />
                ))}
              </ol>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

export function DocumentsView({ api, role }: { api: Api; role: Role }) {
  const [list, setList] = useState<DocumentList | null>(null);
  const [problem, setProblem] = useState<ApiProblem | null>(null);
  const [told, setTold] = useState<DocumentChanges | null>(null);
  const [untold, setUntold] = useState<ApiProblem | null>(null);
  const [again, setAgain] = useState(0); // read both again: after an upload, a share, a removal
  const [busy, setBusy] = useState(false);
  const [asking, setAsking] = useState<Ask | null>(null);
  const [askingAll, setAskingAll] = useState(false); // remove every document of the reader's
  const [said, setSaid] = useState<{ kind: "ok" | "problem"; text: string } | null>(null);
  const [opened, setOpened] = useState<CorpusDocument | null>(null);
  const close = useCallback(() => setOpened(null), []);

  useEffect(() => {
    let current = true;
    api.documents(role).then(
      (found) => {
        if (!current) return;
        setList(found);
        setProblem(null);
      },
      (caught: unknown) => current && setProblem(asProblem(caught, "The documents did not load")),
    );
    // The history is read beside the list, and the list stands without it.
    api.documentChanges(role).then(
      (found) => {
        if (!current) return;
        setTold(found);
        setUntold(null);
      },
      (caught: unknown) => current && setUntold(asProblem(caught, "The history did not load")),
    );
    return () => {
      current = false;
    };
  }, [api, role, again]);

  async function act({ what, document }: Ask) {
    const name = titleOf(document);
    setAsking(null);
    setBusy(true);
    setSaid(null);
    try {
      if (what === "share") {
        const shared = await api.shareDocument(role, document.doc_id);
        setSaid({
          kind: "ok",
          text: shared.vectors
            ? `${name} is shared: every question searches it from now on.`
            : `${name}: The keyword search finds it for everybody now. The vector store did not answer: share it again in a moment.`,
        });
      } else {
        await api.removeDocument(role, document.doc_id);
        setSaid({ kind: "ok", text: `${name} is removed.` });
      }
      setAgain((count) => count + 1);
    } catch (caught) {
      setSaid({ kind: "problem", text: why(caught) });
    } finally {
      setBusy(false);
    }
  }

  /** Every document of the reader's own, one after another: one that stays is named. */
  async function removeAll(own: CorpusDocument[]) {
    let removed = 0;
    const stayed: string[] = [];
    setAskingAll(false);
    setBusy(true);
    setSaid(null);
    for (const document of own) {
      try {
        await api.removeDocument(role, document.doc_id);
        removed += 1;
      } catch (caught) {
        stayed.push(`${titleOf(document)} is not: ${why(caught)}`);
      }
    }
    const gone = `${counted(removed, "document")} ${removed === 1 ? "is" : "are"} removed.`;
    setSaid({ kind: stayed.length > 0 ? "problem" : "ok", text: [gone, ...stayed].join(" ") });
    setBusy(false);
    setAgain((count) => count + 1);
  }

  const documents = list?.documents ?? [];
  const policies = documents.filter((document) => !document.uploaded);
  const uploads = documents.filter((document) => document.uploaded);
  const waiting = uploads.filter((document) => !document.shared).length;
  const own = uploads.filter((document) => document.yours);
  const mayRemoveAll = list?.uploads === "on" && own.length > 1;

  return (
    <div className="view view--wide">
      <header className="view__head">
        <div>
          <h1>Documents</h1>
          <p className="lede">
            What every question searches: the policy documents that ship with FRIIS, and what people
            added to them.
          </p>
        </div>
      </header>

      {problem && (
        <div className="problem" role="alert">
          <strong>{problem.title}.</strong> {problem.detail}
        </div>
      )}
      {!list && !problem && (
        <div className="overview" aria-busy="true">
          <span className="visually-hidden">Reading the documents…</span>
          <span className="skeleton skeleton--block" />
          <span className="skeleton skeleton--block" />
        </div>
      )}

      {list && (
        <>
          <UploadBox api={api} role={role} list={list} onStored={() => setAgain((count) => count + 1)} />
          <div className="documents">
            <div className="documents__lists">
              <PolicyDocuments documents={policies} onOpen={setOpened} />
              <section className="panel" aria-label="The uploads">
                <header className="documents__head">
                  <h2>Uploaded documents</h2>
                  <p className="quiet">
                    An upload is its uploader&apos;s alone until a reviewer shares it: nobody else&apos;s
                    questions read it, and nobody else sees its name. Where nobody logs in, every
                    question reads it at once.
                    {waiting > 0 && ` ${waiting} ${waiting === 1 ? "waits" : "wait"} for a reviewer.`}
                  </p>
                  {mayRemoveAll && !askingAll && (
                    <p>
                      <button
                        type="button"
                        className="icon-button"
                        disabled={busy}
                        onClick={() => setAskingAll(true)}
                      >
                        <Icon name="close" size={14} />
                        <span>Remove all my documents</span>
                      </button>
                    </p>
                  )}
                  {mayRemoveAll && askingAll && (
                    <p className="asks">
                      <span>
                        {own.length === 2 ? "Both" : `All ${own.length}`} of your documents are removed for
                        good, with their passages and vectors. Their names stay in the history.
                      </span>
                      <button type="button" className="button button--plain" onClick={() => void removeAll(own)}>
                        Remove them
                      </button>
                      <button type="button" className="button button--plain" onClick={() => setAskingAll(false)}>
                        Keep them
                      </button>
                    </p>
                  )}
                </header>
                {said && <Said said={said} />}
                {uploads.length === 0 ? (
                  <p className="quiet">Nothing has been uploaded, or nothing that you may read.</p>
                ) : (
                  <ul className="uploads" role="list" aria-label="Uploaded documents">
                    {uploads.map((document) => (
                      <Upload
                        key={document.doc_id}
                        document={document}
                        list={list}
                        asked={asking?.document.doc_id === document.doc_id ? asking.what : null}
                        busy={busy}
                        onOpen={setOpened}
                        onAsk={setAsking}
                        onAct={(ask) => void act(ask)}
                      />
                    ))}
                  </ul>
                )}
              </section>
            </div>
            <History told={told} problem={untold} documents={documents} onOpen={setOpened} />
          </div>
        </>
      )}

      {opened && <DocumentPopup api={api} role={role} document={opened} onClose={close} />}
    </div>
  );
}
