import type { Metadata } from "next";

import { OperationsScreen } from "../../desk/screens/OperationsScreen";

export const metadata: Metadata = { title: "Operations" };

export default function Page() {
  return <OperationsScreen />;
}
