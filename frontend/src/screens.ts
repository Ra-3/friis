import type { IconName } from "./components/Icon";

/** The screens of the web client. Each is a real address (a folder with its own
    index.html in the static export), so a link to one can be shared and reloaded. */
type View = "ask" | "documents" | "queue" | "operations" | "admin" | "status";

interface Screen {
  view: View;
  href: string;
  label: string;
  icon: IconName;
  /** What it is for, in a few words: the command palette shows it. */
  hint: string;
  /** Only a risk manager, a compliance officer or the CIO may open it. */
  reviewers?: boolean;
  /** The key that follows "g" to go there. */
  key: string;
}

export const SCREENS: Screen[] = [
  { view: "ask", href: "/", label: "Ask", icon: "ask", hint: "Ask a question, read the cited answer", key: "a" },
  {
    view: "documents",
    href: "/documents/",
    label: "Documents",
    icon: "doc",
    hint: "What is searched, what was added or removed, upload a policy",
    key: "p",
  },
  {
    view: "queue",
    href: "/queue/",
    label: "Sign-off queue",
    icon: "queue",
    hint: "Decide what FRIIS passed to a person",
    reviewers: true,
    key: "q",
  },
  {
    view: "operations",
    href: "/operations/",
    label: "Operations",
    icon: "operations",
    hint: "Latency, cost, requests, the log",
    reviewers: true,
    key: "o",
  },
  {
    view: "admin",
    href: "/admin/",
    label: "Admin",
    icon: "admin",
    hint: "Agents, budgets, prompts, policy, access, data",
    reviewers: true,
    key: "d",
  },
  { view: "status", href: "/status/", label: "Service status", icon: "status", hint: "Is the API ready", key: "s" },
];

/** The screen an address belongs to: "/queue/" and "/queue" are the queue. */
export function screenOf(pathname: string | null): View {
  const first = (pathname ?? "/").split("/").filter(Boolean)[0];
  return SCREENS.find((screen) => screen.view === first)?.view ?? "ask";
}
