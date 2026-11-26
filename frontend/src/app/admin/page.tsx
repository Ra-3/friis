import type { Metadata } from "next";

import { AdminScreen } from "../../desk/screens/AdminScreen";

export const metadata: Metadata = { title: "Admin" };

export default function Page() {
  return <AdminScreen />;
}
