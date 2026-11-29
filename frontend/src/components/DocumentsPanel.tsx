"use client";

import { useEffect, useState } from "react";

import { type Api, ApiProblem } from "../api/client";
import type { CorpusDocument, DocumentList, DocumentText, Role } from "../api/types";
import { ROLES } from "../roles";
import { screeningSaid } from "../screening";
import { Icon } from "./Icon";

/**
 * The Admin screen's Documents tab (ADR-018): every document a question searches, and
 * the uploads that wait for a reviewer.
 *
 * A visitor's upload answers only that visitor's own questions until a reviewer who
 * may act shares it, and so does any upload the document screener took a passage out of
 * (ADR-019). So a reviewer reads its passages and what the screener did here first, then
 * shares it with every question, or removes it. Both ask before they act. What a caller may do is the
 * API's decision (`may_share`, `yours`); this draws the buttons it allows, and the API
 * refuses the rest whatever a page shows.
 */

type Ask = { what: "share" | "remove"; document: CorpusDocument };

function nameOf(document: CorpusDocument): string {
  return document.name ?? document.doc_id;
}

/** Who uploaded it, from the role the API recorded. */
function uploadedBy(role: string | null | undefined): string {
  if (!role) return "";
  if (role.includes("protected")) return "Uploaded by a visitor in a protected view";
  const label = ROLES.find((known) => known.value === role)?.label;
  return `Uploaded by a ${label ?? role}`;
}

function stateOf(document: CorpusDocument): string {
  if (!document.uploaded) return "Every question searches it";
  return document.shared
    ? "Shared with every question"
    : "Waiting: only its uploader's questions read it";
}

export function DocumentsPanel({ api, role }: { api: Api; role: Role }) {
  const [list, setList] = useState<DocumentList | null>(null);
  const [problem, setProblem] = useState<ApiProblem | null>(null);
  const [again, setAgain] = useState(0);
  const [busy, setBusy] = useState(false);
  const [asking, setAsking] = useState<Ask | null>(null);
  const [said, setSaid] = useState<{ kind: "ok" | "problem"; text: string } | null>(null);
  const [reading, setReading] = useState<DocumentText | null>(null);

  useEffect(() => {
    let current = true;
    api.documents(role).then(
      (found) => {
        if (!current) return;
        setList(found);
        setProblem(null);
      },
      (caught: unknown) => {
        if (!current) return;
        setProblem(caught instanceof ApiProblem ? caught : new ApiProblem("The documents did not load", null));
      },
    );
    return () => {
      current = false;
    };
  }, [api, role, again]);

  function why(caught: unknown): string {
    if (caught instanceof ApiProblem) return caught.detail ?? caught.message;
    return "Something went wrong. Nothing was changed.";
  }

  async function read(document: CorpusDocument) {
    if (reading?.document.doc_id === document.doc_id) return setReading(null); // close it
    try {
      setReading(await api.readDocument(role, document.doc_id));
    } catch (caught) {
      setSaid({ kind: "problem", text: why(caught) });
    }
  }

  async function act({ what, document }: Ask) {
    setAsking(null);
    setBusy(true);
    setSaid(null);
    try {
      if (what === "share") {
        const shared = await api.shareDocument(role, document.doc_id);
        setSaid({
          kind: "ok",
          text: shared.vectors
            ? `${nameOf(document)} is shared: every question searches it from now on.`
            : `${nameOf(document)}: The keyword search finds it for everybody now. The vector store did not answer: share it again in a moment.`,
        });
      } else {
        await api.removeDocument(role, document.doc_id);
        if (reading?.document.doc_id === document.doc_id) setReading(null);
        setSaid({ kind: "ok", text: `${nameOf(document)} is removed.` });
      }
      setAgain((count) => count + 1);
    } catch (caught) {
      setSaid({ kind: "problem", text: why(caught) });
    } finally {
      setBusy(false);
    }
  }

  if (problem) {
    return (
      <div className="problem" role="alert">
        <strong>{problem.message}</strong>
        {problem.detail && <p>{problem.detail}</p>}
      </div>
    );
  }
  if (!list) return <p className="quiet">Reading the documents…</p>;

  const waiting = list.documents.filter((document) => document.uploaded && !document.shared).length;
  return (
    <div className="documents">
      <section className="panel" aria-label="The documents a question searches">
        <header className="documents__head">
          <h2>What every question searches</h2>
          <p className="quiet">
            {list.uploads === "on"
              ? `The documents that ship with FRIIS, and the PDFs people uploaded from the Ask screen. One of the four roles' upload is shared at once, unless a passage was taken out of it. Such an upload, and a visitor's, waits here: only its uploader's questions read it until a reviewer shares it.${waiting > 0 ? ` ${waiting} ${waiting === 1 ? "waits" : "wait"}.` : ""}`
              : "Uploads are off here (FRIIS_UPLOADS). Every question searches the documents that ship with FRIIS, listed below."}
          </p>
        </header>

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

        <div className="rows__scroll">
          <table className="rows documents__table" aria-label="Documents">
            <thead>
              <tr>
                <th scope="col">Document</th>
                <th scope="col" className="figure">
                  Pages
                </th>
                <th scope="col" className="figure">
                  Passages
                </th>
                <th scope="col">Who reads it</th>
                <th scope="col">
                  <span className="visually-hidden">What you can do</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {list.documents.map((document) => {
                const name = nameOf(document);
                const mayRemove = document.uploaded && (list.may_share || document.yours);
                const mayShare = document.uploaded && !document.shared && list.may_share;
                const asked = asking?.document.doc_id === document.doc_id ? asking : null;
                return (
                  <tr key={document.doc_id}>
                    <th scope="row">
                      <span className="mono">{document.doc_id}</span>{" "}
                      <span className="documents__name">
                        {document.uploaded ? document.name : "Ships with FRIIS"}
                      </span>
                      {document.uploaded && (
                        <span className="documents__by quiet">{uploadedBy(document.uploaded_role)}</span>
                      )}
                      {screeningSaid(document.screening).map((sentence) => (
                        <span key={sentence} className="documents__by quiet">
                          {sentence}
                        </span>
                      ))}
                    </th>
                    <td className="figure">{document.pages}</td>
                    <td className="figure">{document.passages}</td>
                    <td>
                      <span
                        className={`chip ${!document.uploaded || document.shared ? "chip--code" : "chip--upload"}`}
                      >
                        {stateOf(document)}
                      </span>
                    </td>
                    <td className="documents__actions">
                      {asked ? (
                        <span className="docs__ask">
                          {asked.what === "share"
                            ? "Every question will search it, and its passages may be quoted to every reader."
                            : "Its passages and its vectors are removed for good."}
                          <button type="button" className="icon-button" onClick={() => void act(asked)}>
                            <span>{asked.what === "share" ? "Share it" : "Remove it"}</span>
                          </button>
                          <button type="button" className="icon-button" onClick={() => setAsking(null)}>
                            <span>{asked.what === "share" ? "Not yet" : "Keep it"}</span>
                          </button>
                        </span>
                      ) : (
                        <>
                          <button
                            type="button"
                            className="icon-button"
                            aria-label={`Read ${name}`}
                            aria-expanded={reading?.document.doc_id === document.doc_id}
                            onClick={() => void read(document)}
                          >
                            <Icon name="doc" size={14} />
                            <span>Read</span>
                          </button>
                          {mayShare && (
                            <button
                              type="button"
                              className="icon-button"
                              aria-label={`Share ${name}`}
                              disabled={busy}
                              onClick={() => setAsking({ what: "share", document })}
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
                              onClick={() => setAsking({ what: "remove", document })}
                            >
                              <Icon name="close" size={14} />
                              <span>Remove</span>
                            </button>
                          )}
                        </>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      {reading && (
        <section className="panel" aria-label={`Passages of ${nameOf(reading.document)}`}>
          <header className="documents__head">
            <h2>{nameOf(reading.document)}</h2>
            <p className="quiet">
              Its {reading.passages.length} passages, as an answer would quote them. The file itself
              is not kept.
            </p>
          </header>
          <ol className="documents__passages" role="list">
            {reading.passages.map((passage) => (
              <li key={passage.chunk_id}>
                <span className="documents__where quiet">
                  §{passage.section}, page {passage.page} · {passage.section_title}
                </span>
                <span className="documents__text">{passage.text}</span>
              </li>
            ))}
          </ol>
        </section>
      )}
    </div>
  );
}
