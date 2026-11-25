/**
 * Reads an answer's text into the parts a reader should see differently.
 *
 * FRIIS writes an answer as plain lines (the API contract carries one `answer` string):
 * a quoted clause starts with its reference, a database row is "- column: value; …",
 * and a few fixed sentences say who has the question and how the answer was written.
 * This turns those lines into blocks, so a clause is set as a quotation beside its
 * reference and rows become a table. A line that fits no pattern stays a paragraph,
 * so nothing an answer says is ever dropped.
 */
export type Block =
  | { kind: "clause"; citation: string; title: string; text: string }
  | { kind: "rows"; count: string | null; columns: string[]; rows: string[][] }
  | { kind: "handoff"; text: string }
  | { kind: "gap"; text: string }
  | { kind: "note"; text: string }
  | { kind: "text"; text: string };

const CLAUSE = /^(FRIIS-DOC-\d{3} §\S+) \(([^)]*)\): (.+)$/;
const ROW = /^- (.+)$/;
const COUNT = /^\d+ rows? from \S+\.$/;
const MORE_ROWS = /^… more rows/;
// How the answer was written, and what was left out: said once, quietly.
const NOTES = [
  "Compiled from cited policy clauses and calculated findings.",
  "Listed from the database by code: no language model wrote this answer.",
  "Drafted without a language model",
  "Part of this question has no source in the evidence",
  "Further findings, not shown here",
];

function cells(line: string): [string, string][] {
  return line.split("; ").map((pair) => {
    const at = pair.indexOf(": ");
    return at < 0 ? ["", pair] : [pair.slice(0, at), pair.slice(at + 2)];
  });
}

export function readAnswer(answer: string): Block[] {
  const blocks: Block[] = [];
  let count: string | null = null;
  for (const line of answer.split("\n").filter((text) => text.trim())) {
    const clause = CLAUSE.exec(line);
    const row = ROW.exec(line);
    const last = blocks.at(-1);
    if (clause) {
      const [, citation = "", title = "", text = ""] = clause;
      blocks.push({ kind: "clause", citation, title, text });
    } else if (COUNT.test(line)) {
      count = line; // the table that follows carries it as its caption
    } else if (row) {
      const found = cells(row[1] ?? "");
      const columns = found.map(([name]) => name);
      const values = found.map(([, value]) => value);
      if (last?.kind === "rows" && last.columns.join() === columns.join()) {
        last.rows.push(values);
      } else {
        blocks.push({ kind: "rows", count, columns, rows: [values] });
        count = null;
      }
    } else if (MORE_ROWS.test(line) || NOTES.some((note) => line.startsWith(note))) {
      blocks.push({ kind: "note", text: line });
    } else if (line.startsWith("Passed to ")) {
      blocks.push({ kind: "handoff", text: line });
    } else if (line.startsWith("Not established: ")) {
      blocks.push({ kind: "gap", text: line });
    } else {
      blocks.push({ kind: "text", text: line });
    }
  }
  if (count) blocks.unshift({ kind: "text", text: count }); // rows were promised, none listed
  return blocks;
}
