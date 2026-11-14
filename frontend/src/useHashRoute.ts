import { useEffect, useState } from "react";

export type View = "ask" | "queue" | "status";
const VIEWS: readonly View[] = ["ask", "queue", "status"];

function current(): View {
  const name = window.location.hash.replace(/^#\/?/, "");
  return VIEWS.includes(name as View) ? (name as View) : "ask";
}

/** The view named in the URL hash (#/queue), so a static host needs no rewrite rules. */
export function useHashRoute(): View {
  const [view, setView] = useState<View>(current);
  useEffect(() => {
    const onChange = () => setView(current());
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return view;
}
