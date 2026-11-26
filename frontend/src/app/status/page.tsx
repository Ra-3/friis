import type { Metadata } from "next";

import { StatusScreen } from "../../desk/screens/StatusScreen";

export const metadata: Metadata = { title: "Service status" };

export default function Page() {
  return <StatusScreen />;
}
