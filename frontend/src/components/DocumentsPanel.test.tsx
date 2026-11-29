import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { type Api, ApiProblem } from "../api/client";
import type { CorpusDocument, DocumentList, DocumentText } from "../api/types";
import { DocumentsPanel } from "./DocumentsPanel";

const LIMITS = { megabytes: 5, pages: 40, passages: 400, each: 3 };
const SHIPPED: CorpusDocument = {
  doc_id: "FRIIS-DOC-007",
  name: null,
  uploaded: false,
  shared: true,
  yours: false,
  pages: 6,
  sections: 8,
  passages: 61,
};
const WAITING: CorpusDocument = {
  doc_id: "FRIIS-DOC-101",
  name: "Vendor Risk Policy.pdf",
  uploaded: true,
  shared: false,
  yours: false,
  pages: 2,
  sections: 4,
  passages: 7,
  uploaded_role: "cio (protected view)",
  uploaded_at: "2026-11-28T16:00:00Z",
};
const SHARED: CorpusDocument = {
  ...WAITING,
  doc_id: "FRIIS-DOC-102",
  name: "Travel.pdf",
  shared: true,
  uploaded_role: "portfolio_manager",
};

function listOf(documents: CorpusDocument[], changes: Partial<DocumentList> = {}): DocumentList {
  return { uploads: "on", may_share: true, limits: LIMITS, documents, ...changes };
}

function fakeApi(overrides: Partial<Api> = {}): Api {
  return { documents: vi.fn(async () => listOf([SHIPPED, WAITING, SHARED])), ...overrides } as Api;
}

async function panel(api: Api) {
  render(<DocumentsPanel api={api} role="risk_manager" />);
  await screen.findByRole("table", { name: "Documents" });
  return userEvent.setup();
}

const row = (name: string) => within(screen.getByRole("row", { name: new RegExp(name) }));

describe("the Admin screen's documents", () => {
  it("lists what every question searches, and what waits for a reviewer", async () => {
    await panel(fakeApi());
    expect(row("FRIIS-DOC-007").getByText("Ships with FRIIS")).toBeInTheDocument();
    expect(row("FRIIS-DOC-101").getByText("Vendor Risk Policy.pdf")).toBeInTheDocument();
    expect(row("FRIIS-DOC-101").getByText("Waiting: only its uploader's questions read it")).toBeInTheDocument();
    expect(row("FRIIS-DOC-101").getByText("Uploaded by a visitor in a protected view")).toBeInTheDocument();
    expect(row("FRIIS-DOC-102").getByText("Uploaded by a Portfolio manager")).toBeInTheDocument();
    expect(row("FRIIS-DOC-102").getByText("Shared with every question")).toBeInTheDocument();
    // A shipped document is read, and neither shared nor removed.
    expect(row("FRIIS-DOC-007").getByRole("button", { name: "Read FRIIS-DOC-007" })).toBeInTheDocument();
    expect(row("FRIIS-DOC-007").queryByRole("button", { name: /Share|Remove/ })).not.toBeInTheDocument();
    expect(row("FRIIS-DOC-102").queryByRole("button", { name: /Share/ })).not.toBeInTheDocument();
  });

  it("says what the screener did to each upload, so a reviewer shares knowing it", async () => {
    const held: CorpusDocument = {
      ...WAITING,
      uploaded_role: "portfolio_manager",
      screening: {
        masked: { "phone number": 1 },
        withheld_pages: [2],
        measured: 7,
        related: 4,
        judged_by: "measure",
      },
    };
    await panel(fakeApi({ documents: vi.fn(async () => listOf([SHIPPED, held])) }));
    const mine = row("FRIIS-DOC-101");
    expect(mine.getByText(/Taken out: text on page 2 that gave its reader an order\./)).toBeInTheDocument();
    expect(mine.getByText(/Masked: 1 phone number\./)).toBeInTheDocument();
    expect(mine.getByText(/4 of 7 passages measured are close/)).toBeInTheDocument();
    // One of the four roles uploaded it, and it still waits: a passage was taken out of it.
    expect(mine.getByText("Waiting: only its uploader's questions read it")).toBeInTheDocument();
    expect(screen.getByText(/unless a passage was taken out of it/)).toBeInTheDocument();
  });

  it("shows a document's passages before it is shared, so sharing is never blind", async () => {
    const text: DocumentText = {
      document: WAITING,
      passages: [
        { chunk_id: "FRIIS-DOC-101:p1b", section: "p1b", section_title: "2. Limits", page: 1, kind: "section", text: "2. Limits" },
        { chunk_id: "FRIIS-DOC-101:p1b:clause:1", section: "p1b", section_title: "2. Limits", page: 1, kind: "clause", text: "A single vendor may hold at most 15% of client records." },
      ],
    };
    const api = fakeApi({ readDocument: vi.fn(async () => text) });
    const user = await panel(api);
    await user.click(screen.getByRole("button", { name: "Read Vendor Risk Policy.pdf" }));
    expect(api.readDocument).toHaveBeenCalledWith("risk_manager", "FRIIS-DOC-101");
    const passages = within(await screen.findByRole("region", { name: "Passages of Vendor Risk Policy.pdf" }));
    expect(passages.getAllByRole("listitem")).toHaveLength(2);
    expect(passages.getByText("A single vendor may hold at most 15% of client records.")).toBeInTheDocument();
    expect(passages.getAllByText(/§p1b, page 1/)).toHaveLength(2);
  });

  it("shares a waiting upload only after the reviewer says so, and says what follows", async () => {
    const documents = vi
      .fn<Api["documents"]>()
      .mockResolvedValueOnce(listOf([SHIPPED, WAITING]))
      .mockResolvedValue(listOf([SHIPPED, { ...WAITING, shared: true }]));
    const shareDocument = vi.fn(async () => ({ document: { ...WAITING, shared: true }, vectors: true }));
    const api = fakeApi({ documents, shareDocument });
    const user = await panel(api);

    await user.click(screen.getByRole("button", { name: "Share Vendor Risk Policy.pdf" }));
    expect(shareDocument).not.toHaveBeenCalled(); // asked first
    expect(screen.getByText(/Every question will search it/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Share it" }));
    expect(shareDocument).toHaveBeenCalledWith("risk_manager", "FRIIS-DOC-101");
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Vendor Risk Policy.pdf is shared: every question searches it from now on.",
    );
    await waitFor(() =>
      expect(row("FRIIS-DOC-101").getByText("Shared with every question")).toBeInTheDocument(),
    );
  });

  it("says so when the vector search has not followed a share yet", async () => {
    const shareDocument = vi.fn(async () => ({ document: { ...WAITING, shared: true }, vectors: false }));
    const user = await panel(fakeApi({ shareDocument }));
    await user.click(screen.getByRole("button", { name: "Share Vendor Risk Policy.pdf" }));
    await user.click(screen.getByRole("button", { name: "Share it" }));
    expect(await screen.findByRole("status")).toHaveTextContent(
      "The keyword search finds it for everybody now. The vector store did not answer: share it again in a moment.",
    );
  });

  it("removes an upload only after the reviewer says so, and shows the API's reason when it cannot", async () => {
    const removeDocument = vi
      .fn<Api["removeDocument"]>()
      .mockRejectedValueOnce(new ApiProblem("Service Unavailable", 503, "The vector store did not answer, so nothing was removed."))
      .mockResolvedValue(SHARED);
    const user = await panel(fakeApi({ removeDocument }));
    await user.click(screen.getByRole("button", { name: "Remove Travel.pdf" }));
    expect(removeDocument).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Remove it" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("nothing was removed");

    await user.click(screen.getByRole("button", { name: "Remove Travel.pdf" }));
    await user.click(screen.getByRole("button", { name: "Remove it" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Travel.pdf is removed.");
  });

  it("offers a visitor no share, and removal of their own upload only", async () => {
    const own = { ...WAITING, yours: true };
    const api = fakeApi({ documents: vi.fn(async () => listOf([SHIPPED, own, SHARED], { may_share: false })) });
    await panel(api);
    expect(screen.queryByRole("button", { name: /^Share/ })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Remove Vendor Risk Policy.pdf" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Remove Travel.pdf" })).not.toBeInTheDocument();
  });

  it("says when uploads are off, and when the list did not load", async () => {
    const off = fakeApi({ documents: vi.fn(async () => listOf([SHIPPED], { uploads: "off", may_share: false })) });
    const { unmount } = render(<DocumentsPanel api={off} role="risk_manager" />);
    expect(await screen.findByText(/Uploads are off here/)).toBeInTheDocument();
    unmount();

    const down = fakeApi({
      documents: vi.fn(async () => {
        throw new ApiProblem("FRIIS is not reachable", null, "No answer from http://friis.test.");
      }),
    });
    render(<DocumentsPanel api={down} role="risk_manager" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("FRIIS is not reachable");
  });
});
