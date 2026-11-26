import type { Metadata } from "next";

import { AskScreen } from "../desk/screens/AskScreen";

// The layout's title pattern is for the folders below it, so this page says its whole title.
export const metadata: Metadata = { title: { absolute: "Ask | FRIIS" } };

export default function Page() {
  return <AskScreen />;
}
