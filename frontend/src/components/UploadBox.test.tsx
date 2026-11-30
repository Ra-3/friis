import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { type Api, ApiProblem } from "../api/client";
import type { DocumentList } from "../api/types";
import { listOf, upload } from "../test/documents";
import { UploadBox } from "./UploadBox";

const PDF = new File(["%PDF-1.4 a small policy"], "Vendor Risk Policy.pdf", { type: "application/pdf" });

function show(overrides: Partial<Api> = {}, list: DocumentList = listOf()) {
  const onStored = vi.fn();
  const api = { ...overrides } as Api;
  render(<UploadBox api={api} role="portfolio_manager" list={list} onStored={onStored} />);
  return { onStored, box: within(screen.getByRole("region", { name: "Add a document" })) };
}

describe("where a document is added", () => {
  it("says before anything is sent what an upload may be and what FRIIS does to it", () => {
    const { box } = show();
    expect(box.getByRole("button", { name: "Upload a policy document" })).toBeEnabled();
    expect(box.getByText(/A PDF with text, up to 5 MB and 40 pages. You may hold 3./)).toBeInTheDocument();
    expect(
      box.getByText(/text that gives its reader an order is taken out, personal data and keys are masked/),
    ).toBeInTheDocument();
    expect(box.getByText(/a document about another subject is refused/)).toBeInTheDocument();
  });

  it("says so where uploads are switched off, and offers nothing that would be refused", () => {
    const { box } = show({}, listOf([], { uploads: "off" }));
    expect(box.getByText(/Uploads are switched off here/)).toBeInTheDocument();
    expect(box.getByText(/FRIIS_UPLOADS/)).toBeInTheDocument();
    expect(box.queryByRole("button")).not.toBeInTheDocument();
  });

  it("uploads the chosen PDF, says what became of it, and tells the screen", async () => {
    const stored = upload();
    const uploadDocument = vi.fn(async () => stored);
    const { box, onStored } = show({ uploadDocument });
    await userEvent.upload(box.getByLabelText("A PDF to upload"), PDF);
    expect(uploadDocument).toHaveBeenCalledWith("portfolio_manager", PDF);
    expect(await box.findByRole("status")).toHaveTextContent(
      "Vendor Risk Policy.pdf is stored as FRIIS-DOC-101: 2 pages, 7 passages. Every question searches it from now on.",
    );
    expect(onStored).toHaveBeenCalledExactlyOnceWith(stored);
  });

  it("tells a visitor their upload is theirs alone until a reviewer shares it", async () => {
    const { box } = show({ uploadDocument: vi.fn(async () => upload({ shared: false })) });
    await userEvent.upload(box.getByLabelText("A PDF to upload"), PDF);
    expect(await box.findByRole("status")).toHaveTextContent(
      "Only your questions read it until a reviewer shares it.",
    );
  });

  it("says what the screener did: what it masked and took out, and how the document measures", async () => {
    const screening = {
      masked: { "email address": 2 },
      withheld_pages: [3],
      measured: 7,
      related: 6,
      judged_by: "measure" as const,
    };
    const kept = upload({ shared: false, passages: 6, screening });
    const { box } = show({ uploadDocument: vi.fn(async () => kept) });
    await userEvent.upload(box.getByLabelText("A PDF to upload"), PDF);
    const said = await box.findByRole("status");
    expect(said).toHaveTextContent("Taken out: text on page 3 that gave its reader an order.");
    expect(said).toHaveTextContent("Masked: 2 email addresses.");
    expect(said).toHaveTextContent("6 of 7 passages measured are close to the policy documents");
  });

  it("refuses a file that is no PDF, or too large, without sending it", async () => {
    const uploadDocument = vi.fn();
    const { box, onStored } = show({ uploadDocument });
    const user = userEvent.setup({ applyAccept: false }); // as a file dragged in would arrive
    await user.upload(box.getByLabelText("A PDF to upload"), new File(["hello"], "notes.txt", { type: "text/plain" }));
    expect(await box.findByRole("alert")).toHaveTextContent("Choose a PDF.");
    const large = new File([new Uint8Array(5 * 1024 * 1024 + 1)], "large.pdf", { type: "application/pdf" });
    await user.upload(box.getByLabelText("A PDF to upload"), large);
    expect(await box.findByRole("alert")).toHaveTextContent("This file is larger than 5 MB.");
    expect(uploadDocument).not.toHaveBeenCalled();
    expect(onStored).not.toHaveBeenCalled();
  });

  it("shows the API's own reason when it does not store the document, and can be used again", async () => {
    const reason = "This document is not stored: it does not read as an investment, risk or compliance policy.";
    const uploadDocument = vi.fn(async () => {
      throw new ApiProblem("Unprocessable Content", 422, reason);
    });
    const { box, onStored } = show({ uploadDocument });
    await userEvent.upload(box.getByLabelText("A PDF to upload"), PDF);
    expect(await box.findByRole("alert")).toHaveTextContent(reason);
    expect(box.getByRole("button", { name: "Upload a policy document" })).toBeEnabled();
    expect(onStored).not.toHaveBeenCalled();
  });

  it("says something even when what went wrong has no words of its own", async () => {
    const uploadDocument = vi.fn(async () => {
      throw new TypeError("boom");
    });
    const { box } = show({ uploadDocument });
    await userEvent.upload(box.getByLabelText("A PDF to upload"), PDF);
    expect(await box.findByRole("alert")).toHaveTextContent("Something went wrong. Nothing was changed.");
  });
});
