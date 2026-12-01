"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import type { Api } from "../api/client";
import type { DocumentList, Role } from "../api/types";
import { Icon } from "./Icon";

/**
 * The line under the question box: what FRIIS searches beside the seven policy
 * documents, and the way to the screen that lists them and adds one (ADR-020).
 *
 * It is drawn only where uploads are switched on (`FRIIS_UPLOADS=on`). Elsewhere, and
 * when the list cannot be read, the question box is what it always was.
 */
export function DocumentsLine({ api, role }: { api: Api; role: Role }) {
  const [list, setList] = useState<DocumentList | null>(null);

  useEffect(() => {
    let current = true;
    // The line is an extra: where the list cannot be read there is none.
    Promise.resolve()
      .then(() => api.documents(role))
      .then(
        (found) => current && setList(found),
        () => current && setList(null),
      );
    return () => {
      current = false;
    };
  }, [api, role]);

  if (!list || list.uploads !== "on") return null;
  const policies = list.documents.filter((document) => !document.uploaded).length;
  // What this reader's questions search: a reviewer also lists uploads that wait to be shared.
  const uploaded = list.documents.filter(
    (document) => document.uploaded && (document.shared || document.yours),
  ).length;
  return (
    <section className="searched" aria-label="Documents">
      <p>
        <Icon name="doc" size={15} />
        FRIIS searches {policies} policy documents
        {uploaded > 0 && ` and ${uploaded} uploaded`}.
      </p>
      <Link className="link" href="/documents/">
        See the documents or add one
      </Link>
    </section>
  );
}
