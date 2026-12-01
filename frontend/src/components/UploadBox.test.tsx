import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { type Api, ApiProblem } from "../api/client";
import type { DocumentList } from "../api/types";
import { whenOf } from "../documents";
import { checked, listOf, upload } from "../test/documents";
import { UploadBox } from "./UploadBox";

const pdf = (name: string) => new File([`%PDF-1.4 ${name}`], name, { type: "application/pdf" });
const VENDORS = pdf("Vendor Risk Policy.pdf");
const TRAVEL = pdf("Travel Policy.pdf");
const KEPT = "2026-12-02T10:30:00Z";
const OFF_SUBJECT = "This document is not stored: it does not read as an investment, risk or compliance policy.";

function show(overrides: Partial<Api> = {}, list: DocumentList = listOf()) {
  const onStored = vi.fn();
  const api = {
    checkDocument: vi.fn(async (_role, file: File) => checked({ name: file.name })),
    uploadDocument: vi.fn(async (_role, file: File) =>
      upload({ name: file.name, shared: false, shared_at: null, kept_until: KEPT }),
    ),
    ...overrides,
  } as unknown as Api;
  render(<UploadBox api={api} role="cio" list={list} onStored={onStored} />);
  const box = within(screen.getByRole("region", { name: "Add documents" }));
  // A file dragged in arrives whatever the picker's filter says.
  const user = userEvent.setup({ applyAccept: false });
  const choose = (...files: File[]) => user.upload(box.getByLabelText("PDFs to ingest"), files);
  const file = (name: string) =>
    within(box.getAllByRole("listitem").find((item) => item.querySelector("strong")!.textContent === name)!);
  return { api, onStored, box, user, choose, file };
}

describe("where documents are added: before anything is sent", () => {
  it("says what may be added, what FRIIS does to it, who reads it and for how long", () => {
    const { box } = show();
    expect(box.getByRole("button", { name: "Choose PDFs" })).toBeEnabled();
    expect(box.getByText(/Up to 5 PDFs with text, each up to 5 MB and 40 pages/)).toBeInTheDocument();
    expect(box.getByText(/checks them first and stores nothing/)).toBeInTheDocument();
    expect(box.getByText(/gives its reader an order is taken out, personal data and keys are masked/)).toBeInTheDocument();
    expect(box.getByText(/only your questions read what you add until a reviewer shares it/)).toBeInTheDocument();
    expect(box.getByText(/removed by itself after 24 hours/)).toBeInTheDocument();
    expect(box.queryByRole("button", { name: /Ingest/ })).not.toBeInTheDocument();
  });

  it("does not speak of a time where uploads are kept for good", () => {
    const { box } = show({}, listOf([], { limits: { ...listOf().limits, keep_hours: 0 } }));
    expect(box.queryByText(/removed by itself/)).not.toBeInTheDocument();
  });

  it("says so where uploads are switched off, and offers nothing that would be refused", () => {
    const { box } = show({}, listOf([], { uploads: "off" }));
    expect(box.getByText(/Uploads are switched off here/)).toBeInTheDocument();
    expect(box.getByText(/FRIIS_UPLOADS/)).toBeInTheDocument();
    expect(box.queryByRole("button")).not.toBeInTheDocument();
  });

  it("offers no more when the reader holds as many as they may, and says what to do", () => {
    const five = [1, 2, 3, 4, 5].map((n) => upload({ doc_id: `FRIIS-DOC-10${n}` }));
    const { box } = show({}, listOf(five));
    expect(box.getByRole("button", { name: "Choose PDFs" })).toBeDisabled();
    expect(box.getByText(/You hold 5 uploads, which is the most. Remove one to add another./)).toBeInTheDocument();
  });

  it("counts the reader's own uploads only", () => {
    const others = [1, 2, 3, 4, 5].map((n) => upload({ doc_id: `FRIIS-DOC-10${n}`, yours: false }));
    const { box } = show({}, listOf(others));
    expect(box.getByRole("button", { name: "Choose PDFs" })).toBeEnabled();
  });
});

describe("where documents are added: each file is checked", () => {
  it("checks every file, then asks whether to ingest them, and has stored nothing", async () => {
    const { box, choose, api, file } = show();
    await choose(VENDORS, TRAVEL);
    expect(await box.findByRole("button", { name: "Ingest 2 documents" })).toBeEnabled();
    expect(box.getByRole("status")).toHaveTextContent("2 files are ready to ingest.");
    expect(file("Vendor Risk Policy.pdf").getByText("Ready")).toBeInTheDocument();
    expect(file("Travel Policy.pdf").getByText(/2 pages, 7 passages\./)).toBeInTheDocument();
    expect(api.checkDocument).toHaveBeenCalledTimes(2);
    expect(api.checkDocument).toHaveBeenCalledWith("cio", VENDORS);
    expect(api.uploadDocument).not.toHaveBeenCalled();
  });

  it("offers no ingestion while a file is still being checked", async () => {
    let finish: (found: ReturnType<typeof checked>) => void = () => undefined;
    const checkDocument = vi
      .fn<Api["checkDocument"]>()
      .mockResolvedValueOnce(checked())
      .mockImplementationOnce(() => new Promise((resolve) => (finish = resolve)));
    const { box, choose, file } = show({ checkDocument });
    await choose(VENDORS, TRAVEL);
    await waitFor(() => expect(file("Vendor Risk Policy.pdf").getByText("Ready")).toBeInTheDocument());
    expect(file("Travel Policy.pdf").getByText("Checking…")).toBeInTheDocument();
    expect(box.getByRole("status")).toHaveTextContent("Checking 2 files…");
    expect(box.queryByRole("button", { name: /Ingest/ })).not.toBeInTheDocument();
    expect(box.getByRole("button", { name: "Choose more PDFs" })).toBeDisabled();
    finish(checked());
    expect(await box.findByRole("button", { name: "Ingest 2 documents" })).toBeEnabled();
  });

  it("says what would be masked and taken out, before anything is kept", async () => {
    const screening = {
      masked: { "email address": 2 },
      withheld_pages: [3],
      measured: 7,
      related: 6,
      judged_by: "measure" as const,
    };
    const { choose, file } = show({ checkDocument: vi.fn(async () => checked({ screening })) });
    await choose(VENDORS);
    const row = file("Vendor Risk Policy.pdf");
    expect(await row.findByText(/Taken out: text on page 3 that gave its reader an order\./)).toBeInTheDocument();
    expect(row.getByText(/Masked: 2 email addresses\./)).toBeInTheDocument();
    expect(row.getByText(/6 of 7 passages measured are close/)).toBeInTheDocument();
  });

  it("shows the API's reason for a file that does not pass, and offers the others", async () => {
    const checkDocument = vi.fn(async (_role, file: File) => {
      if (file === TRAVEL) throw new ApiProblem("Unprocessable Content", 422, OFF_SUBJECT);
      return checked({ name: file.name });
    });
    const { box, choose, file } = show({ checkDocument });
    await choose(TRAVEL, VENDORS);
    expect(await box.findByRole("button", { name: "Ingest 1 document" })).toBeEnabled();
    expect(box.getByRole("status")).toHaveTextContent("1 of 2 files is ready to ingest.");
    expect(file("Travel Policy.pdf").getByText("Not accepted")).toBeInTheDocument();
    expect(file("Travel Policy.pdf").getByText(OFF_SUBJECT)).toBeInTheDocument();
  });

  it("offers nothing when no file passes", async () => {
    const checkDocument = vi.fn(async () => {
      throw new TypeError("boom");
    });
    const { box, choose, file } = show({ checkDocument });
    await choose(VENDORS);
    expect(await box.findByText("None of these files can be ingested.")).toBeInTheDocument();
    expect(file("Vendor Risk Policy.pdf").getByText("Something went wrong. Nothing was changed.")).toBeInTheDocument();
    expect(box.queryByRole("button", { name: /Ingest/ })).not.toBeInTheDocument();
    expect(box.getByRole("button", { name: "Choose PDFs" })).toBeEnabled(); // and it can be used again
  });

  it("refuses a file that is no PDF, or too large, without sending it", async () => {
    const { box, choose, file, api } = show();
    const large = new File([new Uint8Array(5 * 1024 * 1024 + 1)], "large.pdf", { type: "application/pdf" });
    await choose(new File(["hello"], "notes.txt", { type: "text/plain" }), large);
    expect(file("notes.txt").getByText("This is not a PDF.")).toBeInTheDocument();
    expect(file("large.pdf").getByText("This file is larger than 5 MB.")).toBeInTheDocument();
    expect(api.checkDocument).not.toHaveBeenCalled();
    expect(box.getByText("None of these files can be ingested.")).toBeInTheDocument();
  });

  it("takes as many as there is room for, and says how many were left out", async () => {
    const held = [1, 2].map((n) => upload({ doc_id: `FRIIS-DOC-10${n}` }));
    const { box, choose, api } = show({}, listOf(held));
    await choose(...[1, 2, 3, 4, 5].map((n) => pdf(`Policy ${n}.pdf`)));
    expect(await box.findByRole("button", { name: "Ingest 3 documents" })).toBeInTheDocument();
    expect(api.checkDocument).toHaveBeenCalledTimes(3);
    expect(box.getByText("2 files were left out: you may hold 5 uploads, and you hold 2.")).toBeInTheDocument();
  });

  it("takes the same file once, and adds to a list that waits", async () => {
    const { box, choose, api } = show();
    await choose(VENDORS);
    await box.findByRole("button", { name: "Ingest 1 document" });
    await choose(VENDORS, TRAVEL);
    expect(await box.findByRole("button", { name: "Ingest 2 documents" })).toBeInTheDocument();
    expect(api.checkDocument).toHaveBeenCalledTimes(2); // the one that waits is not checked again
  });

  it("drops a file, or all of them, before anything is ingested", async () => {
    const { box, choose, user } = show();
    await choose(VENDORS, TRAVEL);
    await box.findByRole("button", { name: "Ingest 2 documents" });
    await user.click(box.getByRole("button", { name: "Take Travel Policy.pdf off the list" }));
    expect(box.getByRole("button", { name: "Ingest 1 document" })).toBeInTheDocument();
    await user.click(box.getByRole("button", { name: "Clear" }));
    expect(box.queryByRole("list")).not.toBeInTheDocument();
    expect(box.queryByRole("button", { name: /Ingest/ })).not.toBeInTheDocument();
  });
});

describe("where documents are added: ingested together", () => {
  it("ingests every file that passed, one after another, and says who reads them and until when", async () => {
    const { box, choose, user, api, onStored, file } = show();
    await choose(VENDORS, TRAVEL);
    await user.click(await box.findByRole("button", { name: "Ingest 2 documents" }));
    expect(await box.findByText(/2 documents are ingested\./)).toBeInTheDocument();
    expect(vi.mocked(api.uploadDocument).mock.calls.map(([, sent]) => sent.name)).toEqual([
      "Vendor Risk Policy.pdf",
      "Travel Policy.pdf",
    ]);
    const said = box.getByRole("status");
    expect(said).toHaveTextContent("Only your questions read them until a reviewer shares them.");
    expect(said).toHaveTextContent(`What nobody shares is removed by itself on ${whenOf(KEPT)}.`);
    expect(file("Vendor Risk Policy.pdf").getByText("Ingested")).toBeInTheDocument();
    expect(file("Vendor Risk Policy.pdf").getByText(/FRIIS-DOC-101: 2 pages, 7 passages\./)).toBeInTheDocument();
    expect(onStored).toHaveBeenCalledTimes(1); // the lists are read again once, for all of them
    expect(box.queryByRole("button", { name: /^Ingest/ })).not.toBeInTheDocument(); // not twice
  });

  it("says every question searches them where nobody logs in", async () => {
    const { box, choose, user } = show({ uploadDocument: vi.fn(async () => upload()) });
    await choose(VENDORS);
    await user.click(await box.findByRole("button", { name: "Ingest 1 document" }));
    expect(await box.findByText(/1 document is ingested\. Every question searches it from now on\./)).toBeInTheDocument();
  });

  it("tells apart what every question searches and what waits, when nobody logs in", async () => {
    // With login off an upload is everybody's, but one an order was taken from is not.
    const stored = [
      upload({ name: VENDORS.name }),
      upload({ name: TRAVEL.name, shared: false, shared_at: null, kept_until: KEPT }),
    ];
    const uploadDocument = vi.fn(async () => stored.shift()!);
    const { box, choose, user } = show({ uploadDocument });
    await choose(VENDORS, TRAVEL);
    await user.click(await box.findByRole("button", { name: "Ingest 2 documents" }));
    expect(await box.findByText(/2 documents are ingested\./)).toBeInTheDocument();
    const said = box.getByRole("status");
    expect(said).toHaveTextContent("Every question searches 1 of them from now on, and 1 waits for a reviewer.");
    expect(said).toHaveTextContent(`What nobody shares is removed by itself on ${whenOf(KEPT)}.`);
    expect(said).not.toHaveTextContent("Only your questions");
  });

  it("goes on with the others when one is refused, and says which", async () => {
    const uploadDocument = vi.fn(async (_role, sent: File) => {
      if (sent === VENDORS) throw new ApiProblem("Unprocessable Content", 422, OFF_SUBJECT);
      return upload({ name: sent.name, shared: false, kept_until: KEPT });
    });
    const { box, choose, user, file, onStored } = show({ uploadDocument });
    await choose(VENDORS, TRAVEL);
    await user.click(await box.findByRole("button", { name: "Ingest 2 documents" }));
    expect(await box.findByText(/1 document is ingested\./)).toBeInTheDocument();
    expect(file("Vendor Risk Policy.pdf").getByText("Not accepted")).toBeInTheDocument();
    expect(file("Vendor Risk Policy.pdf").getByText(OFF_SUBJECT)).toBeInTheDocument();
    expect(onStored).toHaveBeenCalledTimes(1);
  });

  it.each([
    ["the service is busy", new ApiProblem("Service Unavailable", 503, "Another upload is being read. Try again in a moment.")],
    ["this address is asked to slow down", new ApiProblem("Too Many Requests", 429, "Wait a minute and try again.")],
    ["nobody answered", new ApiProblem("FRIIS is not reachable", null, "No answer from http://friis.test.")],
  ])("keeps a file ready to be tried again when %s", async (_why, problem) => {
    const uploadDocument = vi
      .fn<Api["uploadDocument"]>()
      .mockRejectedValueOnce(problem)
      .mockResolvedValue(upload({ shared: false, kept_until: KEPT }));
    const { box, choose, user, file, onStored } = show({ uploadDocument });
    await choose(VENDORS);
    await user.click(await box.findByRole("button", { name: "Ingest 1 document" }));
    expect(await file("Vendor Risk Policy.pdf").findByText(problem.detail!)).toBeInTheDocument();
    expect(onStored).not.toHaveBeenCalled();
    await user.click(box.getByRole("button", { name: "Ingest 1 document" }));
    expect(await box.findByText(/1 document is ingested\./)).toBeInTheDocument();
  });

  it("starts a new list for the next files", async () => {
    const { box, choose, user } = show();
    await choose(VENDORS);
    await user.click(await box.findByRole("button", { name: "Ingest 1 document" }));
    await box.findByText(/1 document is ingested\./);
    await choose(TRAVEL);
    expect(await box.findByRole("button", { name: "Ingest 1 document" })).toBeInTheDocument();
    expect(box.getAllByRole("listitem")).toHaveLength(1);
    expect(box.queryByText(/is ingested/)).not.toBeInTheDocument();
  });
});
