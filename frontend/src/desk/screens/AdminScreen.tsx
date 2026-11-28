"use client";

import { AdminView } from "../../views/AdminView";
import { useDesk } from "../context";

export function AdminScreen() {
  const desk = useDesk();
  return <AdminView api={desk.api} role={desk.role} protectedView={desk.protected} />;
}
