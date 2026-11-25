import { useEffect, useState } from "react";

export type View = "ask" | "queue" | "operations" | "status";
const VIEWS: readonly View[] = ["ask", "queue", "operations", "status"];

export interface Place {
  view: View;
  /** What follows the "?" in the hash: `#/operations?request=<id>` opens that request. */
  query: URLSearchParams;
}

function current(): Place {
  const [name = "", query = ""] = window.location.hash.replace(/^#\/?/, "").split("?");
  return {
    view: VIEWS.includes(name as View) ? (name as View) : "ask",
    query: new URLSearchParams(query),
  };
}

/** The view named in the URL hash (#/queue), so a static host needs no rewrite rules. */
export function useHashRoute(): Place {
  const [place, setPlace] = useState<Place>(current);
  useEffect(() => {
    const onChange = () => setPlace(current());
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return place;
}
