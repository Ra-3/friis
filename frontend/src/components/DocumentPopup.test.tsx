import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { type Api, ApiProblem } from "../api/client";
import type { CorpusDocument, DocumentText } from "../api/types";
import { shipped, upload } from "../test/documents";
import { DocumentPopup } from "./DocumentPopup";

const FRAMEWORK = shipped(7, { passages: 46 });
const TITLE = "Investment Risk Assessment Framework";
const TEXT: DocumentText = {
  document: FRAMEWORK,
  passages: [
    { chunk_id: "FRIIS-DOC-007:2", section: "2", section_title: "2. Risk tiers", page: 2, kind: "section", text: "2. Risk tiers" },
    { chunk_id: "FRIIS-DOC-007:2:clause:1", section: "2", section_title: "2. Risk tiers", page: 2, kind: "clause", text: "A score above 80 is Tier 4." },
  ],
};
const PDF = new Blob(["%PDF-1.4 the policy"], { type: "application/pdf" });

let made: Blob[];

beforeEach(() => {
  made = [];
  // jsdom has no object URLs: what the page would show is kept here instead.
  URL.createObjectURL = vi.fn((blob: Blob | MediaSource) => {
    made.push(blob as Blob);
    return `blob:friis/${made.length}`;
  });
  URL.revokeObjectURL = vi.fn();
});

function fakeApi(overrides: Partial<Api> = {}): Api {
  return {
    documentFile: vi.fn(async () => PDF),
    readDocument: vi.fn(async () => TEXT),
    ...overrides,
  } as Api;
}

function show(api: Api, document: CorpusDocument = FRAMEWORK) {
  const onClose = vi.fn();
  const view = render(<DocumentPopup api={api} role="portfolio_manager" document={document} onClose={onClose} />);
  return { onClose, ...view };
}

describe("the popup that shows a document", () => {
  it("shows a policy document's own PDF, with what it is", async () => {
    const api = fakeApi();
    show(api);
    const popup = within(screen.getByRole("dialog", { name: TITLE }));
    const frame = await popup.findByTitle(`${TITLE}, the PDF`);
    expect(frame).toHaveAttribute("src", "blob:friis/1#navpanes=0&view=FitH");
    expect(api.documentFile).toHaveBeenCalledExactlyOnceWith("portfolio_manager", "FRIIS-DOC-007");
    expect(made).toEqual([PDF]);
    expect(popup.getByText("07_Investment_Risk_Assessment_Framework.pdf")).toBeInTheDocument();
    expect(popup.getByText(/4 pages, 46 passages/)).toBeInTheDocument();
    expect(popup.getByRole("link", { name: "Open the PDF in a new tab" })).toHaveAttribute("href", "blob:friis/1");
    // The passages are read when their tab is opened, not before.
    expect(api.readDocument).not.toHaveBeenCalled();
  });

  it("shows the same document as FRIIS reads it, in a tab of its own", async () => {
    const api = fakeApi();
    show(api);
    const popup = within(screen.getByRole("dialog", { name: TITLE }));
    await userEvent.click(popup.getByRole("tab", { name: /As FRIIS reads it/ }));
    const passages = within(await popup.findByRole("list", { name: `Passages of ${TITLE}` }));
    expect(passages.getAllByRole("listitem")).toHaveLength(2);
    expect(passages.getByText("A score above 80 is Tier 4.")).toBeInTheDocument();
    expect(passages.getAllByText(/§2, page 2/)).toHaveLength(2);
    expect(api.readDocument).toHaveBeenCalledExactlyOnceWith("portfolio_manager", "FRIIS-DOC-007");
    // Back to the PDF: it is not asked for again.
    await userEvent.click(popup.getByRole("tab", { name: "The PDF" }));
    expect(await popup.findByTitle(`${TITLE}, the PDF`)).toBeInTheDocument();
    expect(api.documentFile).toHaveBeenCalledOnce();
  });

  it("shows an upload's passages and says that its file is not kept", async () => {
    const mine = upload();
    const api = fakeApi({ readDocument: vi.fn(async () => ({ ...TEXT, document: mine })) });
    show(api, mine);
    const popup = within(screen.getByRole("dialog", { name: "Vendor Risk Policy.pdf" }));
    expect(await popup.findByText("A score above 80 is Tier 4.")).toBeInTheDocument();
    expect(popup.getByText(/FRIIS keeps an uploaded document's passages, not its file/)).toBeInTheDocument();
    expect(popup.queryByRole("tab")).not.toBeInTheDocument(); // there is one way to read it
    expect(api.documentFile).not.toHaveBeenCalled();
  });

  it("says when a document was last ingested, and when that was not kept", async () => {
    const { unmount } = show(fakeApi(), shipped(7, { ingested_at: "2026-11-29T15:28:00Z" }));
    expect(screen.getByText(/Last ingested .*2026/)).toBeInTheDocument();
    unmount();
    show(fakeApi(), shipped(7, { ingested_at: null }));
    expect(screen.getByText(/Last ingested: not recorded/)).toBeInTheDocument();
  });

  it("closes by its button, by Escape and by the page behind it, and gives the focus back", async () => {
    const before = document.createElement("button");
    document.body.append(before);
    before.focus();
    const { onClose, unmount } = show(fakeApi());
    expect(screen.getByRole("button", { name: "Close" })).toHaveFocus();
    await userEvent.keyboard("{Escape}");
    await userEvent.click(screen.getByRole("button", { name: "Close" }));
    await userEvent.click(screen.getByRole("button", { name: "Close the document" })); // the scrim
    expect(onClose).toHaveBeenCalledTimes(3);
    unmount();
    expect(before).toHaveFocus();
    before.remove();
  });

  it("gives the PDF's memory back when it closes", async () => {
    const { unmount } = show(fakeApi());
    await screen.findByTitle(`${TITLE}, the PDF`);
    expect(URL.revokeObjectURL).not.toHaveBeenCalled();
    unmount();
    expect(URL.revokeObjectURL).toHaveBeenCalledExactlyOnceWith("blob:friis/1");
  });

  it("makes nothing of a PDF that arrives after it was closed", async () => {
    let arrive: (blob: Blob) => void = () => undefined;
    const documentFile = vi.fn(() => new Promise<Blob>((resolve) => (arrive = resolve)));
    const { unmount } = show(fakeApi({ documentFile }));
    unmount();
    arrive(PDF);
    await Promise.resolve();
    expect(URL.createObjectURL).not.toHaveBeenCalled();
  });

  it("says why the PDF cannot be shown, and the passages are still there to read", async () => {
    const documentFile = vi.fn(async () => {
      throw new ApiProblem("Not Found", 404, "No policy document that ships with FRIIS has this ID.");
    });
    show(fakeApi({ documentFile }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("No policy document that ships with FRIIS has this ID.");
    await userEvent.click(screen.getByRole("tab", { name: /As FRIIS reads it/ }));
    expect(await screen.findByText("A score above 80 is Tier 4.")).toBeInTheDocument();
  });

  it("says why the passages cannot be read", async () => {
    const readDocument = vi.fn(async () => {
      throw new ApiProblem("FRIIS is not reachable", null, "No answer from http://friis.test.");
    });
    show(fakeApi({ readDocument }), upload());
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("No answer from http://friis.test."));
  });
});
