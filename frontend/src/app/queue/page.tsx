import type { Metadata } from "next";

import { QueueScreen } from "../../desk/screens/QueueScreen";

export const metadata: Metadata = { title: "Sign-off queue" };

export default function Page() {
  return <QueueScreen />;
}
