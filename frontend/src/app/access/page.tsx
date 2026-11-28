import type { Metadata } from "next";

import { AccessScreen } from "../../desk/screens/AccessScreen";

export const metadata: Metadata = { title: "Access request" };

export default function Page() {
  return <AccessScreen />;
}
