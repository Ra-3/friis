"use client";

import { StatusView } from "../../views/StatusView";
import { useDesk } from "../context";

export function StatusScreen() {
  const desk = useDesk();
  return <StatusView api={desk.api} apiUrl={desk.apiUrl} />;
}
