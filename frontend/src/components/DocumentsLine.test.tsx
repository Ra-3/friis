import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { type Api, ApiProblem } from "../api/client";
import type { DocumentList } from "../api/types";
import { listOf, upload } from "../test/documents";
import { DocumentsLine } from "./DocumentsLine";

function show(documents: () => Promise<DocumentList>) {
  const api = { documents: vi.fn(documents) } as unknown as Api;
  const view = render(<DocumentsLine api={api} role="portfolio_manager" />);
  return { api, ...view };
}

describe("the line under the question box", () => {
  it("says what FRIIS searches for this reader, and where the documents are", async () => {
    // Shared, the reader's own, and one that waits for a reviewer to share it: a reviewer
    // lists that one and their questions do not search it.
    const own = upload({ doc_id: "FRIIS-DOC-102", shared: false });
    const waits = upload({ doc_id: "FRIIS-DOC-103", shared: false, yours: false });
    show(async () => listOf([upload(), own, waits]));
    expect(await screen.findByText(/FRIIS searches 7 policy documents and 2 uploaded\./)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "See the documents or add one" })).toHaveAttribute("href", "/documents/");
  });

  it("does not name an upload when there is none", async () => {
    show(async () => listOf());
    expect(await screen.findByText(/FRIIS searches 7 policy documents\./)).toBeInTheDocument();
  });

  it("draws nothing while uploads are off, and nothing when the list cannot be read", async () => {
    const off = show(async () => listOf([], { uploads: "off" }));
    await waitFor(() => expect(off.api.documents).toHaveBeenCalled());
    expect(off.container).toBeEmptyDOMElement();
    off.unmount();

    const down = show(async () => {
      throw new ApiProblem("FRIIS is not reachable", null);
    });
    await waitFor(() => expect(down.api.documents).toHaveBeenCalled());
    expect(down.container).toBeEmptyDOMElement(); // the question box works as before
  });
});
