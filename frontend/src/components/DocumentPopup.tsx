"use client";

import { useEffect, useRef, useState } from "react";

import { type Api, ApiProblem } from "../api/client";
import type { CorpusDocument, DocumentText, Role } from "../api/types";
import { counted, titleOf, whenOf } from "../documents";
import { Overlay } from "../ui/motion";
import { Icon } from "./Icon";
import { Tabs } from "./Tabs";

type Way = "pdf" | "text";

function why(caught: unknown): string {
  return caught instanceof ApiProblem ? (caught.detail ?? caught.message) : "It could not be read.";
}

/**
 * One document, in a popup over the page (ADR-020).
 *
 * A policy document is shown as its own PDF, by the browser's reader, and in a second tab
 * as FRIIS reads it: the passages an answer may quote, so the two can be held beside each
 * other. An uploaded document has the passages alone, because its file is never kept.
 *
 * The PDF is fetched with the reader's login and shown from the page's own memory, which
 * is given back when the popup closes.
 */
export function DocumentPopup({
  api,
  role,
  document: shown,
  onClose,
}: {
  api: Api;
  role: Role;
  document: CorpusDocument;
  onClose: () => void;
}) {
  const title = titleOf(shown);
  const [way, setWay] = useState<Way>(shown.uploaded ? "text" : "pdf");
  const [pdf, setPdf] = useState<string | null>(null);
  const [noPdf, setNoPdf] = useState<string | null>(null);
  const [text, setText] = useState<DocumentText | null>(null);
  const [noText, setNoText] = useState<string | null>(null);
  const shut = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  useEffect(() => {
    // The popup takes the focus while it is open, and gives it back when it closes.
    const before = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    shut.current?.focus();
    return () => before?.focus();
  }, []);

  useEffect(() => {
    if (shown.uploaded) return; // its file was never kept
    let current = true;
    let made: string | null = null;
    api.documentFile(role, shown.doc_id).then(
      (file) => {
        if (!current) return;
        made = URL.createObjectURL(file);
        setPdf(made);
      },
      (caught: unknown) => current && setNoPdf(why(caught)),
    );
    return () => {
      current = false;
      if (made) URL.revokeObjectURL(made);
    };
  }, [api, role, shown]);

  // The passages are read when they are asked for, once.
  const wanted = way === "text" && text === null && noText === null;
  useEffect(() => {
    if (!wanted) return;
    let current = true;
    api.readDocument(role, shown.doc_id).then(
      (found) => current && setText(found),
      (caught: unknown) => current && setNoText(why(caught)),
    );
    return () => {
      current = false;
    };
  }, [api, role, shown, wanted]);

  const passages = (
    <>
      {noText && (
        <p className="problem" role="alert">
          {noText}
        </p>
      )}
      {!text && !noText && <p className="quiet">Reading its passages…</p>}
      {text && (
        <ol className="reader__passages" role="list" aria-label={`Passages of ${title}`}>
          {text.passages.map((passage) => (
            <li key={passage.chunk_id}>
              <span className="reader__where">
                §{passage.section}, page {passage.page}: {passage.section_title}
              </span>
              <span className="reader__text">{passage.text}</span>
            </li>
          ))}
        </ol>
      )}
    </>
  );

  return (
    <Overlay>
      <button type="button" className="scrim" aria-label="Close the document" onClick={onClose} />
      <div className="reader" role="dialog" aria-modal="true" aria-label={title}>
        <header className="reader__head">
          <div>
            <h2>{title}</h2>
            <p className="reader__facts">
              <span className="mono">{shown.doc_id}</span>
              {!shown.uploaded && shown.name && <span className="mono reader__file">{shown.name}</span>}
              <span>
                {counted(shown.pages, "page")}, {counted(shown.passages, "passage")}.{" "}
                {shown.ingested_at
                  ? `Last ingested ${whenOf(shown.ingested_at)}.`
                  : "Last ingested: not recorded."}
              </span>
            </p>
          </div>
          <button type="button" className="icon-button" ref={shut} onClick={onClose} aria-label="Close">
            <Icon name="close" />
          </button>
        </header>

        {shown.uploaded ? (
          <div className="reader__body reader__body--text">
            <p className="quiet">
              As an answer would quote it. FRIIS keeps an uploaded document&apos;s passages, not its
              file.
            </p>
            {passages}
          </div>
        ) : (
          <div className="reader__body">
            <Tabs<Way>
              tabs={[
                { id: "pdf", label: "The PDF" },
                { id: "text", label: "As FRIIS reads it", count: shown.passages },
              ]}
              active={way}
              onChange={setWay}
              label={`Ways to read ${title}`}
            >
              {way === "pdf" ? (
                <div className="reader__pdf">
                  {noPdf && (
                    <p className="problem" role="alert">
                      {noPdf}
                    </p>
                  )}
                  {!pdf && !noPdf && <p className="quiet">Fetching the PDF…</p>}
                  {pdf && (
                    <>
                      {/* The browser's own reader: the page at the popup's full width, and no
                          column of small pages beside it. */}
                      <iframe src={`${pdf}#navpanes=0&view=FitH`} title={`${title}, the PDF`} />
                      <a className="link" href={pdf} target="_blank" rel="noopener">
                        Open the PDF in a new tab
                      </a>
                    </>
                  )}
                </div>
              ) : (
                passages
              )}
            </Tabs>
          </div>
        )}
      </div>
    </Overlay>
  );
}
