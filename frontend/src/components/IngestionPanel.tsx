"use client";

import { useState } from "react";

import { type Api, ApiProblem } from "../api/client";
import type { IngestionReport, Role } from "../api/types";
import { Icon } from "./Icon";

/** The pipeline's six stages and what each does, before any run has put numbers on them. */
const STAGES: { key: string; name: string; does: string }[] = [
  { key: "read", name: "Read the PDFs", does: "The seven policy documents shipped with the service, page by page." },
  { key: "tables", name: "Tables first", does: "A table's rows are cut before the prose around it, each with its column headings." },
  { key: "chunk", name: "One chunk per clause or row", does: "Each chunk knows its document, its section and its page, so an answer can cite it." },
  { key: "signs", name: "Signs read as signs", does: "A sign drawn in a font of signs (≤, ≥, →) is read as the sign, not as the letter the PDF stores." },
  { key: "store", name: "Store the text in PostgreSQL", does: "The chunks' text and a keyword index. Citations always come from here." },
  { key: "embed", name: "Embed and store the vectors", does: "One vector per chunk, for the search by meaning." },
];

/**
 * Ingestion, from the Admin screen: the pipeline that turns the seven policy PDFs into
 * what an answer quotes. A preview runs the reading stages for real and writes nothing;
 * a run also stores the chunks and their vectors, after the reader confirms it.
 */
export function IngestionPanel({
  api,
  role,
  protectedView = false,
}: {
  api: Api;
  role: Role;
  /** A visitor's login: the preview is offered, and the run is not. */
  protectedView?: boolean;
}) {
  const [report, setReport] = useState<IngestionReport | null>(null);
  const [busy, setBusy] = useState<"preview" | "run" | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [problem, setProblem] = useState<ApiProblem | null>(null);

  async function start(mode: "preview" | "run") {
    setBusy(mode);
    setConfirming(false);
    setProblem(null);
    try {
      setReport(await api.ingest(role, mode));
    } catch (caught) {
      setProblem(caught instanceof ApiProblem ? caught : new ApiProblem("Something went wrong", null));
    } finally {
      setBusy(null);
    }
  }

  const said = new Map((report?.stages ?? []).map((stage) => [stage.key as string, stage]));
  return (
    <div className="ingestion">
      <section className="panel" aria-label="Ingestion pipeline">
        <header className="ingestion__head">
          <div>
            <h2>How a PDF becomes what an answer quotes</h2>
            <p className="quiet">
              A preview runs the reading stages on the real documents and writes nothing. A run also
              replaces the stored chunks and their vectors, and leaves an audit row with your role.
            </p>
          </div>
          <div className="ingestion__actions">
            <button type="button" className="button" disabled={busy !== null} onClick={() => void start("preview")}>
              {busy === "preview" ? <span className="spinner" aria-hidden="true" /> : <Icon name="search" size={16} />}
              {busy === "preview" ? "Reading…" : "Preview the pipeline"}
            </button>
            {!protectedView && (
              <button
                type="button"
                className="button button--plain"
                disabled={busy !== null}
                onClick={() => setConfirming(true)}
              >
                Run it
              </button>
            )}
          </div>
        </header>
        {protectedView && (
          <p className="quiet" role="note">
            Protected view: you can preview the pipeline. Running it is for a reviewer with a full role.
          </p>
        )}

        {confirming && (
          <div className="ingestion__confirm" role="alertdialog" aria-label="Confirm the run">
            <p>
              <strong>This replaces every stored chunk and embeds them again.</strong> The documents
              are the same seven, so answers should not change; it takes up to a minute.
            </p>
            <button type="button" className="button" onClick={() => void start("run")}>
              Store the chunks and vectors now
            </button>
            <button type="button" className="button button--plain" onClick={() => setConfirming(false)}>
              Cancel
            </button>
          </div>
        )}
        {busy === "run" && <p className="quiet" aria-live="polite">Storing the chunks and embedding them…</p>}
        {problem && (
          <div className="problem" role="alert">
            <strong>{problem.title}.</strong> {problem.detail}
          </div>
        )}

        <ol className="ingestion__stages">
          {STAGES.map((stage, index) => {
            const result = said.get(stage.key);
            return (
              <li
                key={stage.key}
                className={`ingestion__stage${result?.done ? " ingestion__stage--done" : ""}`}
              >
                <span className="ingestion__step">{index + 1}</span>
                <div>
                  <h3>
                    {stage.name}{" "}
                    {result && (
                      <span className={`badge ${result.done ? "badge--ok" : "badge--quiet"}`}>
                        {result.done ? "Done" : report?.mode === "preview" ? "Not in a preview" : "Not done"}
                      </span>
                    )}
                  </h3>
                  <p>{result ? result.says : stage.does}</p>
                </div>
              </li>
            );
          })}
        </ol>
        {report && (
          <p className="quiet">
            {report.mode === "preview" ? "Preview" : "Run"} of{" "}
            <span className="mono">{report.corpus_version}</span> in {Math.round(report.took_ms).toLocaleString()} ms.{" "}
            {report.stored_version === null
              ? "Nothing is stored yet."
              : report.changes
                ? "This differs from what is stored."
                : "This is the corpus that is stored: a run would change nothing an answer cites."}
          </p>
        )}
      </section>

      {report && (
        <div className="policy__pair">
          <section className="panel" aria-label="Documents read">
            <h2>The documents, and what was cut from each</h2>
            <div className="rows__scroll">
              <table className="rows">
                <thead>
                  <tr>
                    <th scope="col">Document</th>
                    <th scope="col" className="figure">Pages</th>
                    <th scope="col" className="figure">Sections</th>
                    <th scope="col" className="figure">Clauses</th>
                    <th scope="col" className="figure">Table rows</th>
                    <th scope="col" className="figure">Chunks</th>
                  </tr>
                </thead>
                <tbody>
                  {report.documents.map((document) => (
                    <tr key={document.doc_id}>
                      <th scope="row">
                        <span className="mono ingestion__doc" title={document.file}>
                          {document.doc_id}
                        </span>
                      </th>
                      <td className="figure">{document.pages}</td>
                      <td className="figure">{document.sections}</td>
                      <td className="figure">{document.clauses}</td>
                      <td className="figure">{document.table_rows}</td>
                      <td className="figure">{document.chunks}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
          <section className="panel" aria-label="Sample chunks">
            <h2>Two chunks, as they are stored</h2>
            {report.samples.map((sample) => (
              <figure key={sample.chunk_id} className="ingestion__sample">
                <figcaption>
                  <span className="chip chip--quiet">{sample.kind.replace("_", " ")}</span>{" "}
                  <span className="mono">{sample.doc_id}</span> §{sample.section} {sample.section_title}, page{" "}
                  {sample.page}
                </figcaption>
                <blockquote className="clause">{sample.text}</blockquote>
              </figure>
            ))}
          </section>
        </div>
      )}
    </div>
  );
}
