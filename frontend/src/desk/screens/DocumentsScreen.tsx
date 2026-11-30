"use client";

import { DocumentsView } from "../../views/DocumentsView";
import { useDesk } from "../context";

export function DocumentsScreen() {
  const desk = useDesk();
  // Keyed by the role: in development another role is another reader, and what the last
  // one was told or asked must not stay on the screen.
  return <DocumentsView key={desk.role} api={desk.api} role={desk.role} />;
}
