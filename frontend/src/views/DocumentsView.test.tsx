import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { type Api, ApiProblem } from "../api/client";
import type { DocumentChanges, DocumentList, Role } from "../api/types";
import { dayOf, timeOf, whenOf } from "../documents";
import { change, checked, historyOf, INGESTED, listOf, SEVEN_INGESTED, shipped, upload } from "../test/documents";
import { DocumentsView } from "./DocumentsView";

const WAITING = upload({ shared: false, yours: false, shared_at: null, uploaded_role: "cio (protected view)" });
const TRAVEL = upload({ doc_id: "FRIIS-DOC-102", name: "Travel.pdf", yours: false });

beforeEach(() => {
  URL.createObjectURL = vi.fn(() => "blob:friis/1");
  URL.revokeObjectURL = vi.fn();
});

function fakeApi(overrides: Partial<Api> = {}): Api {
  return {
    documents: vi.fn(async () => listOf()),
    documentChanges: vi.fn(async () => historyOf(SEVEN_INGESTED)),
    documentFile: vi.fn(async () => new Blob(["%PDF-1.4"], { type: "application/pdf" })),
    readDocument: vi.fn(async () => ({ document: upload(), passages: [] })),
    ...overrides,
  } as Api;
}

async function show(overrides: Partial<Api> = {}, role: Role = "portfolio_manager") {
  const api = fakeApi(overrides);
  const view = render(<DocumentsView api={api} role={role} />);
  await screen.findByRole("table", { name: "Policy documents" });
  return { api, user: userEvent.setup(), ...view };
}

const listed = (list: DocumentList) => vi.fn(async () => list);
const told = (changes: DocumentChanges) => vi.fn(async () => changes);
const policy = (name: string) => within(screen.getByRole("row", { name: new RegExp(name) }));
const uploads = () => within(screen.getByRole("list", { name: "Uploaded documents" }));
// A name is written in pieces (it may break at its underscores), so it is found by the whole of it.
const mine = (name: string) =>
  within(uploads().getAllByRole("listitem").find((item) => item.querySelector("strong")!.textContent === name)!);
const history = () => within(screen.getByRole("region", { name: "Added and removed" }));

describe("the Documents screen: what every question searches", () => {
  it("lists the seven policy documents with their PDF, their size and when they were last ingested", async () => {
    await show();
    const table = within(screen.getByRole("table", { name: "Policy documents" }));
    expect(table.getAllByRole("row")).toHaveLength(8); // the seven, and the headings
    const framework = policy("Investment Risk Assessment Framework");
    expect(framework.getByText("FRIIS-DOC-007")).toBeInTheDocument();
    // The file's name is written in pieces, so that a narrow column breaks it at its underscores.
    expect(framework.getByRole("rowheader")).toHaveTextContent("07_Investment_Risk_Assessment_Framework.pdf");
    expect(framework.getByText("4 pages, 57 passages")).toBeInTheDocument();
    expect(framework.getByText(whenOf(INGESTED)!)).toBeInTheDocument();
    // They stay as they are: each is opened, and none is shared or removed.
    expect(table.getAllByRole("button", { name: /^View / })).toHaveLength(7);
    expect(table.queryByRole("button", { name: /Remove|Share/ })).not.toBeInTheDocument();
  });

  it("says so when the time of an ingestion was not kept, and how it will be", async () => {
    await show({ documents: listed(listOf([], { documents: [shipped(1, { ingested_at: null }), shipped(2)] })) });
    expect(policy("Investment Strategy").getByText("Not recorded")).toBeInTheDocument();
    expect(screen.getByText(/The next ingestion \(Admin, Ingestion\) records it/)).toBeInTheDocument();
  });

  it("does not speak of a time that was kept for all of them", async () => {
    await show();
    expect(screen.queryByText(/records it/)).not.toBeInTheDocument();
  });

  it("opens a policy document in a popup, and closes it again", async () => {
    const { api, user } = await show();
    const view = policy("Basel III").getByRole("button", { name: "View Basel III Risk Management Summary" });
    await user.click(view);
    const popup = within(screen.getByRole("dialog", { name: "Basel III Risk Management Summary" }));
    expect(await popup.findByTitle("Basel III Risk Management Summary, the PDF")).toBeInTheDocument();
    expect(api.documentFile).toHaveBeenCalledExactlyOnceWith("portfolio_manager", "FRIIS-DOC-006");
    await user.click(popup.getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(view).toHaveFocus(); // back where the reader was
  });

  it("says when nothing has been ingested, and who can", async () => {
    render(<DocumentsView api={fakeApi({ documents: listed(listOf([], { documents: [] })) })} role="cio" />);
    expect(await screen.findByText(/No document has been ingested yet/)).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });
});

describe("the Documents screen: uploads", () => {
  it("lists each upload with who reads it, who added it and when it was ingested", async () => {
    await show({ documents: listed(listOf([WAITING, TRAVEL])) });
    const waiting = mine("Vendor Risk Policy.pdf");
    expect(waiting.getByText("Waiting: only its uploader's questions read it")).toBeInTheDocument();
    expect(waiting.getByText(/uploaded by a visitor in a protected view/)).toBeInTheDocument();
    expect(waiting.getByText(/2 pages, 7 passages/)).toBeInTheDocument();
    expect(waiting.getByText(new RegExp(whenOf(WAITING.ingested_at)!))).toBeInTheDocument();
    expect(mine("Travel.pdf").getByText("Shared with every question")).toBeInTheDocument();
    expect(mine("Travel.pdf").getByText(/uploaded by a portfolio manager/)).toBeInTheDocument();
  });

  it("says whose an upload is when it is the reader's own", async () => {
    await show({ documents: listed(listOf([upload({ shared: false })])) });
    expect(mine("Vendor Risk Policy.pdf").getByText("Only your questions read it")).toBeInTheDocument();
    expect(mine("Vendor Risk Policy.pdf").getByText(/uploaded by you/)).toBeInTheDocument();
  });

  it("says until when an upload nobody shares is kept, and nothing of it for one that stays", async () => {
    const kept_until = "2026-11-30T15:46:29Z";
    const own = upload({ shared: false, kept_until });
    await show({ documents: listed(listOf([own, { ...TRAVEL, yours: true }])) });
    expect(
      mine("Vendor Risk Policy.pdf").getByText(`Removed by itself on ${whenOf(kept_until)}, unless a reviewer shares it.`),
    ).toBeInTheDocument();
    expect(mine("Travel.pdf").queryByText(/Removed by itself/)).not.toBeInTheDocument();
    expect(screen.getByText(/An upload is its uploader's alone until a reviewer shares it/)).toBeInTheDocument();
  });

  it("says what the screener did to each, so a reviewer shares knowing it", async () => {
    const screening = {
      masked: { "phone number": 1 },
      withheld_pages: [2],
      measured: 7,
      related: 4,
      judged_by: "measure" as const,
    };
    await show({ documents: listed(listOf([{ ...WAITING, screening }], { may_share: true })) }, "risk_manager");
    const held = mine("Vendor Risk Policy.pdf");
    expect(held.getByText(/Taken out: text on page 2 that gave its reader an order\./)).toBeInTheDocument();
    expect(held.getByText(/Masked: 1 phone number\./)).toBeInTheDocument();
    expect(screen.getByText(/1 waits for a reviewer/)).toBeInTheDocument();
  });

  it("opens an upload in the same popup", async () => {
    const { api, user } = await show({ documents: listed(listOf([upload()])) });
    await user.click(mine("Vendor Risk Policy.pdf").getByRole("button", { name: "View Vendor Risk Policy.pdf" }));
    expect(screen.getByRole("dialog", { name: "Vendor Risk Policy.pdf" })).toBeInTheDocument();
    await waitFor(() => expect(api.readDocument).toHaveBeenCalledWith("portfolio_manager", "FRIIS-DOC-101"));
    expect(api.documentFile).not.toHaveBeenCalled();
  });

  it("shares a waiting upload only after the reviewer says so, and reads both lists again", async () => {
    const documents = vi
      .fn<Api["documents"]>()
      .mockResolvedValueOnce(listOf([WAITING], { may_share: true }))
      .mockResolvedValue(listOf([{ ...WAITING, shared: true }], { may_share: true }));
    const documentChanges = vi
      .fn<Api["documentChanges"]>()
      .mockResolvedValueOnce(historyOf(SEVEN_INGESTED))
      .mockResolvedValue(historyOf(change({ change: "shared", role: null }), SEVEN_INGESTED));
    const shareDocument = vi.fn(async () => ({ document: { ...WAITING, shared: true }, vectors: true }));
    const { user } = await show({ documents, documentChanges, shareDocument }, "risk_manager");
    await user.click(screen.getByRole("button", { name: "Share Vendor Risk Policy.pdf" }));
    expect(shareDocument).not.toHaveBeenCalled(); // asked first
    expect(screen.getByText(/Every question will search it/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Share it" }));
    expect(shareDocument).toHaveBeenCalledWith("risk_manager", "FRIIS-DOC-101");
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Vendor Risk Policy.pdf is shared: every question searches it from now on.",
    );
    expect(await mine("Vendor Risk Policy.pdf").findByText("Shared with every question")).toBeInTheDocument();
    expect(await history().findByText("Shared")).toBeInTheDocument();
  });

  it("says so when the vector search has not followed a share yet", async () => {
    const shareDocument = vi.fn(async () => ({ document: { ...WAITING, shared: true }, vectors: false }));
    const { user } = await show({ documents: listed(listOf([WAITING], { may_share: true })), shareDocument }, "cio");
    await user.click(screen.getByRole("button", { name: "Share Vendor Risk Policy.pdf" }));
    await user.click(screen.getByRole("button", { name: "Share it" }));
    expect(await screen.findByRole("status")).toHaveTextContent(
      "The keyword search finds it for everybody now. The vector store did not answer: share it again in a moment.",
    );
  });

  it("removes an upload only after the reader says so, and shows the API's reason when it cannot", async () => {
    const removeDocument = vi
      .fn<Api["removeDocument"]>()
      .mockRejectedValueOnce(
        new ApiProblem("Service Unavailable", 503, "The vector store did not answer, so nothing was removed."),
      )
      .mockResolvedValue(upload());
    const { user, api } = await show({ documents: listed(listOf([upload()])), removeDocument });
    await user.click(screen.getByRole("button", { name: "Remove Vendor Risk Policy.pdf" }));
    expect(removeDocument).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Keep it" }));
    await user.click(screen.getByRole("button", { name: "Remove Vendor Risk Policy.pdf" }));
    await user.click(screen.getByRole("button", { name: "Remove it" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("nothing was removed");

    await user.click(screen.getByRole("button", { name: "Remove Vendor Risk Policy.pdf" }));
    await user.click(screen.getByRole("button", { name: "Remove it" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Vendor Risk Policy.pdf is removed.");
    expect(api.documents).toHaveBeenCalledTimes(2); // read again
    expect(api.documentChanges).toHaveBeenCalledTimes(2);
  });

  it("offers nobody what they may not do", async () => {
    const own = upload({ shared: false });
    await show({ documents: listed(listOf([own, TRAVEL])) });
    expect(screen.queryByRole("button", { name: /^Share/ })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Remove Vendor Risk Policy.pdf" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Remove Travel.pdf" })).not.toBeInTheDocument();
  });

  it("offers no sharing and no removal while uploads are off: the API would refuse both", async () => {
    await show({ documents: listed(listOf([WAITING], { may_share: true, uploads: "off" })) }, "cio");
    expect(mine("Vendor Risk Policy.pdf").getByRole("button", { name: /^View/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^(Share|Remove)/ })).not.toBeInTheDocument();
    expect(screen.getByText(/Uploads are switched off here/)).toBeInTheDocument();
  });

  it("says when nothing has been uploaded", async () => {
    await show();
    expect(screen.getByText(/Nothing has been uploaded/)).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Uploaded documents" })).not.toBeInTheDocument();
  });

  it("removes all of the reader's own documents at once, after asking, and nobody else's", async () => {
    const second = upload({ doc_id: "FRIIS-DOC-103", name: "Limits.pdf" });
    const documents = vi
      .fn<Api["documents"]>()
      .mockResolvedValueOnce(listOf([upload(), TRAVEL, second]))
      .mockResolvedValue(listOf([TRAVEL]));
    const removeDocument = vi.fn(async () => upload());
    const { user } = await show({ documents, removeDocument });
    await user.click(screen.getByRole("button", { name: "Remove all my documents" }));
    expect(removeDocument).not.toHaveBeenCalled(); // asked first
    expect(screen.getByText(/Both of your documents are removed for good/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Keep them" }));
    expect(screen.queryByText(/removed for good/)).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Remove all my documents" }));
    await user.click(screen.getByRole("button", { name: "Remove them" }));
    expect(await screen.findByText("2 documents are removed.")).toBeInTheDocument();
    expect(removeDocument.mock.calls).toEqual([
      ["portfolio_manager", "FRIIS-DOC-101"],
      ["portfolio_manager", "FRIIS-DOC-103"],
    ]);
    expect(screen.queryByRole("button", { name: "Remove all my documents" })).not.toBeInTheDocument();
  });

  it("says which of them could not be removed, and that the others are", async () => {
    const second = upload({ doc_id: "FRIIS-DOC-103", name: "Limits.pdf" });
    const removeDocument = vi
      .fn<Api["removeDocument"]>()
      .mockResolvedValueOnce(upload())
      .mockRejectedValueOnce(new ApiProblem("Service Unavailable", 503, "The vector store did not answer, so nothing was removed."));
    const { user, api } = await show({ documents: listed(listOf([upload(), second])), removeDocument });
    await user.click(screen.getByRole("button", { name: "Remove all my documents" }));
    await user.click(screen.getByRole("button", { name: "Remove them" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "1 document is removed. Limits.pdf is not: The vector store did not answer, so nothing was removed.",
    );
    expect(api.documents).toHaveBeenCalledTimes(2); // what is left is read again
  });

  it("offers the removal of all only where there is more than one, and while uploads are on", async () => {
    const own = [upload(), upload({ doc_id: "FRIIS-DOC-103", name: "Limits.pdf" })];
    const { unmount } = await show({ documents: listed(listOf([upload(), TRAVEL])) });
    expect(screen.queryByRole("button", { name: "Remove all my documents" })).not.toBeInTheDocument();
    unmount();
    await show({ documents: listed(listOf(own, { uploads: "off" })) });
    expect(screen.queryByRole("button", { name: "Remove all my documents" })).not.toBeInTheDocument();
  });

  it("adds a document, and both lists follow", async () => {
    const documents = vi.fn<Api["documents"]>().mockResolvedValueOnce(listOf()).mockResolvedValue(listOf([upload()]));
    const documentChanges = vi
      .fn<Api["documentChanges"]>()
      .mockResolvedValueOnce(historyOf(SEVEN_INGESTED))
      .mockResolvedValue(historyOf(change(), SEVEN_INGESTED));
    const { user } = await show({
      documents,
      documentChanges,
      checkDocument: vi.fn(async () => checked()),
      uploadDocument: vi.fn(async () => upload()),
    });
    const pdf = new File(["%PDF-1.4"], "Vendor Risk Policy.pdf", { type: "application/pdf" });
    await user.upload(screen.getByLabelText("PDFs to ingest"), pdf);
    await user.click(await screen.findByRole("button", { name: "Ingest 1 document" }));
    expect(await screen.findByRole("list", { name: "Uploaded documents" })).toBeInTheDocument();
    expect(mine("Vendor Risk Policy.pdf").getByText("Shared with every question")).toBeInTheDocument();
    expect(await history().findByText("Added")).toBeInTheDocument();
    // What became of it is still said after the lists were read again.
    expect(screen.getByRole("status")).toHaveTextContent("1 document is ingested.");
  });
});

describe("the Documents screen: what was added and removed", () => {
  it("tells each change with the PDF's name, when, and by which role", async () => {
    const removed = change({ change: "removed", at: "2026-11-29T16:12:00Z", role: "risk_manager" });
    const added = change({ at: "2026-11-28T09:30:00Z", role: "cio (protected view)", shared: true });
    await show({ documentChanges: told(historyOf(removed, SEVEN_INGESTED, added)) });
    const days = history().getAllByRole("heading", { level: 3 });
    expect(days.map((day) => day.textContent)).toEqual([dayOf(removed.at), dayOf(added.at)]);
    const lines = history().getAllByRole("listitem");
    expect(lines).toHaveLength(3);
    expect(lines[0]).toHaveTextContent("Removed");
    expect(lines[0]).toHaveTextContent("Vendor Risk Policy.pdf");
    expect(lines[0]).toHaveTextContent(timeOf(removed.at));
    expect(lines[0]).toHaveTextContent("by a risk manager");
    expect(lines[0]).toHaveTextContent("FRIIS-DOC-101");
    expect(lines[1]).toHaveTextContent("Ingested");
    expect(lines[1]).toHaveTextContent("The 7 policy documents");
    expect(lines[1]).toHaveTextContent("374 passages");
    expect(lines[2]).toHaveTextContent("Added");
    expect(lines[2]).toHaveTextContent("by a visitor in a protected view");
  });

  it("says a share is a reviewer's, and when a document is or was nobody else's", async () => {
    await show({
      documentChanges: told(
        historyOf(change({ change: "shared", role: null }), change({ shared: false }), change({ change: "removed", shared: false })),
      ),
    });
    const [shared, added, removed] = history().getAllByRole("listitem");
    expect(shared).toHaveTextContent("by a reviewer");
    expect(added).toHaveTextContent("Only its uploader's questions read it");
    expect(removed).toHaveTextContent("It was never shared");
  });

  it("says when FRIIS removed a document by itself, and why", async () => {
    const aged = change({ change: "removed", role: "automatic", shared: false });
    await show({ documentChanges: told(historyOf(aged)) });
    expect(history().getByRole("listitem")).toHaveTextContent("by FRIIS itself, because nobody shared it in time.");
  });

  it("opens a document that is still here from its line, and only names one that is gone", async () => {
    const gone = change({ change: "removed", doc_id: "FRIIS-DOC-103", name: "Gone.pdf" });
    const { user } = await show({
      documents: listed(listOf([upload()])),
      documentChanges: told(historyOf(change(), gone)),
    });
    await user.click(history().getByRole("button", { name: "Vendor Risk Policy.pdf" }));
    expect(screen.getByRole("dialog", { name: "Vendor Risk Policy.pdf" })).toBeInTheDocument();
    expect(history().getByText("Gone.pdf")).toBeInTheDocument();
    expect(history().queryByRole("button", { name: "Gone.pdf" })).not.toBeInTheDocument();
  });

  it("says when it is cut, and when there is nothing to tell", async () => {
    const { unmount } = await show({ documentChanges: told({ changes: [change()], total: 140 }) });
    expect(history().getByText("The newest 1 of 140.")).toBeInTheDocument();
    unmount();
    await show({ documentChanges: told({ changes: [], total: 0 }) });
    expect(history().getByText(/Nothing has been added or removed yet/)).toBeInTheDocument();
  });

  it("does not take the documents away when the history cannot be read", async () => {
    const documentChanges = vi.fn(async () => {
      throw new ApiProblem("The API is older than this page", 404, "Restart it (./start.sh), then reload this page.");
    });
    await show({ documentChanges });
    expect(await history().findByRole("alert")).toHaveTextContent("The API is older than this page");
    expect(screen.getByRole("table", { name: "Policy documents" })).toBeInTheDocument();
  });

  it("says why when the documents cannot be read", async () => {
    const documents = vi.fn(async () => {
      throw new ApiProblem("FRIIS is not reachable", null, "No answer from http://friis.test.");
    });
    render(<DocumentsView api={fakeApi({ documents })} role="portfolio_manager" />);
    expect(await screen.findByText(/No answer from http:\/\/friis.test\./)).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("reads both again for another role", async () => {
    const { api, rerender } = await show();
    rerender(<DocumentsView api={api} role="cio" />);
    await waitFor(() => expect(api.documents).toHaveBeenLastCalledWith("cio"));
    expect(api.documentChanges).toHaveBeenLastCalledWith("cio");
  });
});
