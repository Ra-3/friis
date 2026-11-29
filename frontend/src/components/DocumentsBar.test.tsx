import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { type Api, ApiProblem } from "../api/client";
import type { CorpusDocument, DocumentList } from "../api/types";
import { DocumentsBar } from "./DocumentsBar";

const LIMITS = { megabytes: 5, pages: 40, passages: 400, each: 3 };

function shipped(n: number): CorpusDocument {
  return {
    doc_id: `FRIIS-DOC-00${n}`,
    name: null,
    uploaded: false,
    shared: true,
    yours: false,
    pages: 5,
    sections: 7,
    passages: 50,
  };
}

function upload(changes: Partial<CorpusDocument> = {}): CorpusDocument {
  return {
    doc_id: "FRIIS-DOC-101",
    name: "Vendor Risk Policy.pdf",
    uploaded: true,
    shared: true,
    yours: true,
    pages: 2,
    sections: 4,
    passages: 7,
    uploaded_role: "portfolio_manager",
    ...changes,
  };
}

function listOf(...uploads: CorpusDocument[]): DocumentList {
  return {
    uploads: "on",
    may_share: false,
    limits: LIMITS,
    documents: [...[1, 2, 3, 4, 5, 6, 7].map(shipped), ...uploads],
  };
}

function fakeApi(overrides: Partial<Api> = {}): Api {
  return { documents: vi.fn(async () => listOf()), ...overrides } as Api;
}

const PDF = new File(["%PDF-1.4 a small policy"], "Vendor Risk Policy.pdf", { type: "application/pdf" });

async function shown(api: Api) {
  render(<DocumentsBar api={api} role="portfolio_manager" />);
  return within(await screen.findByRole("region", { name: "Documents" }));
}

describe("the documents strip under the question box", () => {
  it("shows nothing while uploads are off, and nothing when the list cannot be read", async () => {
    const off = fakeApi({ documents: vi.fn(async () => ({ ...listOf(), uploads: "off" as const })) });
    const { container, unmount } = render(<DocumentsBar api={off} role="portfolio_manager" />);
    await waitFor(() => expect(off.documents).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
    unmount();

    const down = fakeApi({
      documents: vi.fn(async () => {
        throw new ApiProblem("FRIIS is not reachable", null);
      }),
    });
    const second = render(<DocumentsBar api={down} role="portfolio_manager" />);
    await waitFor(() => expect(down.documents).toHaveBeenCalled());
    expect(second.container).toBeEmptyDOMElement(); // the question box works as before
  });

  it("says what FRIIS searches and what an upload may be", async () => {
    const strip = await shown(fakeApi({ documents: vi.fn(async () => listOf(upload({ yours: false }))) }));
    expect(strip.getByText(/FRIIS searches 7 policy documents and 1 uploaded/)).toBeInTheDocument();
    expect(strip.getByRole("button", { name: "Upload a policy document" })).toBeEnabled();
    expect(strip.getByText(/A PDF with text, up to 5 MB and 40 pages. You may hold 3./)).toBeInTheDocument();
    // Somebody else's shared upload is searched, and is not listed as the reader's own.
    expect(strip.queryByRole("list", { name: "Your uploads" })).not.toBeInTheDocument();
  });

  it("uploads the chosen PDF, says what became of it, and lists it as the reader's own", async () => {
    const documents = vi
      .fn<Api["documents"]>()
      .mockResolvedValueOnce(listOf())
      .mockResolvedValue(listOf(upload()));
    const api = fakeApi({ documents, uploadDocument: vi.fn(async () => upload()) });
    const strip = await shown(api);
    await userEvent.upload(strip.getByLabelText("A PDF to upload"), PDF);

    expect(api.uploadDocument).toHaveBeenCalledWith("portfolio_manager", PDF);
    expect(await strip.findByRole("status")).toHaveTextContent(
      "Stored as FRIIS-DOC-101: 2 pages, 7 passages. Every question searches it from now on.",
    );
    const mine = within(await strip.findByRole("list", { name: "Your uploads" }));
    expect(mine.getByRole("listitem")).toHaveTextContent("Vendor Risk Policy.pdf");
    expect(mine.getByRole("listitem")).toHaveTextContent("Shared with every question");
  });

  it("tells a visitor their upload is theirs alone until a reviewer shares it", async () => {
    const private_ = upload({ shared: false, uploaded_role: "cio" });
    const documents = vi
      .fn<Api["documents"]>()
      .mockResolvedValueOnce(listOf())
      .mockResolvedValue(listOf(private_));
    const strip = await shown(fakeApi({ documents, uploadDocument: vi.fn(async () => private_) }));
    await userEvent.upload(strip.getByLabelText("A PDF to upload"), PDF);
    expect(await strip.findByRole("status")).toHaveTextContent(
      "Only your questions read it until a reviewer shares it.",
    );
    const mine = within(await strip.findByRole("list", { name: "Your uploads" }));
    expect(mine.getByRole("listitem")).toHaveTextContent("Only your questions read it");
  });

  it("refuses a file that is no PDF, or too large, without sending it", async () => {
    const api = fakeApi({ uploadDocument: vi.fn() });
    const strip = await shown(api);
    const user = userEvent.setup({ applyAccept: false }); // as a file dragged in would arrive
    await user.upload(strip.getByLabelText("A PDF to upload"), new File(["hello"], "notes.txt", { type: "text/plain" }));
    expect(await strip.findByRole("alert")).toHaveTextContent("Choose a PDF.");

    const large = new File([new Uint8Array(5 * 1024 * 1024 + 1)], "large.pdf", { type: "application/pdf" });
    await user.upload(strip.getByLabelText("A PDF to upload"), large);
    expect(await strip.findByRole("alert")).toHaveTextContent("This file is larger than 5 MB.");
    expect(api.uploadDocument).not.toHaveBeenCalled();
  });

  it("says what the screener did to an upload: what it masked and took out, and how it measures", async () => {
    const screening = {
      masked: { "email address": 2 },
      withheld_pages: [3],
      measured: 7,
      related: 6,
      judged_by: "measure" as const,
    };
    // A document that lost a passage is its uploader's alone until a reviewer shares it.
    const kept = upload({ shared: false, passages: 6, screening });
    const documents = vi.fn(async () => listOf()).mockResolvedValueOnce(listOf()).mockResolvedValue(listOf(kept));
    const api = fakeApi({ documents, uploadDocument: vi.fn(async () => kept) });
    const strip = await shown(api);
    await userEvent.upload(strip.getByLabelText("A PDF to upload"), PDF);
    const said = await strip.findByRole("status");
    expect(said).toHaveTextContent("Stored as FRIIS-DOC-101: 2 pages, 6 passages.");
    expect(said).toHaveTextContent("Only your questions read it until a reviewer shares it.");
    expect(said).toHaveTextContent("Taken out: text on page 3 that gave its reader an order.");
    expect(said).toHaveTextContent("Masked: 2 email addresses.");
    expect(said).toHaveTextContent("6 of 7 passages measured are close to the policy documents");
    // The same stands beside the upload afterwards, for as long as it is listed.
    const mine = within(await strip.findByRole("list", { name: "Your uploads" }));
    expect(mine.getByText(/Taken out: text on page 3/)).toBeInTheDocument();
  });

  it("says before anything is sent what FRIIS does to a document", async () => {
    const strip = await shown(fakeApi());
    expect(
      strip.getByText(/text that gives its reader an order is taken out, personal data and keys are masked/),
    ).toBeInTheDocument();
    expect(strip.getByText(/a document about another subject is refused/)).toBeInTheDocument();
  });

  it("shows the API's own reason when it does not store the document", async () => {
    const refused = new ApiProblem(
      "Unprocessable Content",
      422,
      "This document is not stored: it does not read as an investment, risk or compliance policy.",
    );
    const api = fakeApi({
      uploadDocument: vi.fn(async () => {
        throw refused;
      }),
    });
    const strip = await shown(api);
    await userEvent.upload(strip.getByLabelText("A PDF to upload"), PDF);
    expect(await strip.findByRole("alert")).toHaveTextContent(
      "This document is not stored: it does not read as an investment, risk or compliance policy.",
    );
    expect(strip.getByRole("button", { name: "Upload a policy document" })).toBeEnabled();
  });

  it("removes an upload only after the reader says so", async () => {
    const documents = vi
      .fn<Api["documents"]>()
      .mockResolvedValueOnce(listOf(upload()))
      .mockResolvedValue(listOf());
    const api = fakeApi({ documents, removeDocument: vi.fn(async () => upload()) });
    const strip = await shown(api);
    const user = userEvent.setup();

    await user.click(strip.getByRole("button", { name: "Remove Vendor Risk Policy.pdf" }));
    expect(api.removeDocument).not.toHaveBeenCalled(); // asked first
    await user.click(strip.getByRole("button", { name: "Keep it" }));
    expect(strip.getByRole("button", { name: "Remove Vendor Risk Policy.pdf" })).toBeInTheDocument();

    await user.click(strip.getByRole("button", { name: "Remove Vendor Risk Policy.pdf" }));
    await user.click(strip.getByRole("button", { name: "Remove it" }));
    expect(api.removeDocument).toHaveBeenCalledWith("portfolio_manager", "FRIIS-DOC-101");
    expect(await strip.findByRole("status")).toHaveTextContent("Vendor Risk Policy.pdf is removed.");
    await waitFor(() =>
      expect(strip.queryByRole("list", { name: "Your uploads" })).not.toBeInTheDocument(),
    );
  });
});
