"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback } from "react";

import { AskView } from "../../views/AskView";
import { useDesk } from "../context";

/** `/?ask=<question>` opens with that question in the box (the command palette's
    examples), never sent: a question costs a model call, so the reader sends it. Once
    it is in the box the address goes back to "/", so the same example can be chosen again. */
function Ask() {
  const desk = useDesk();
  const router = useRouter();
  const prefill = useSearchParams().get("ask");
  const taken = useCallback(() => router.replace("/"), [router]);
  return (
    <AskView
      api={desk.api}
      role={desk.role}
      prefill={prefill}
      onPrefilled={taken}
      onEscalated={desk.recount}
      recall={desk.recall}
      keep={desk.keep}
    />
  );
}

// Reading the address's query is something only the browser can do, so a screen that
// does it is drawn there (React asks for the boundary).
export function AskScreen() {
  return (
    <Suspense fallback={null}>
      <Ask />
    </Suspense>
  );
}
