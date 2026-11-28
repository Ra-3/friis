"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { QueueView } from "../../views/QueueView";
import { useDesk } from "../context";

/** `/queue/?ticket=<id>` opens on that ticket. */
function Queue() {
  const desk = useDesk();
  const ticket = useSearchParams().get("ticket");
  return (
    <QueueView
      api={desk.api}
      role={desk.role}
      protectedView={desk.protected}
      openTicket={ticket}
      onDecided={desk.recount}
    />
  );
}

export function QueueScreen() {
  return (
    <Suspense fallback={null}>
      <Queue />
    </Suspense>
  );
}
