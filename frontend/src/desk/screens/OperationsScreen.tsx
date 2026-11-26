"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback } from "react";

import { OperationsView } from "../../views/OperationsView";
import { useDesk } from "../context";

/** `/operations/?request=<id>` opens on that request's steps, and the address follows
    the request that is open, so a trace can be linked to. */
function Operations() {
  const desk = useDesk();
  const router = useRouter();
  const request = useSearchParams().get("request");
  const follow = useCallback(
    (id: string | null) => router.replace(id ? `/operations/?request=${encodeURIComponent(id)}` : "/operations/"),
    [router],
  );
  return (
    <OperationsView api={desk.api} role={desk.role} apiUrl={desk.apiUrl} openRequest={request} onPick={follow} />
  );
}

export function OperationsScreen() {
  return (
    <Suspense fallback={null}>
      <Operations />
    </Suspense>
  );
}
