"use client";

import { useEffect, useState, useSyncExternalStore } from "react";

import type { AccessChoice } from "../../api/types";
import { AccessView } from "../../views/AccessView";
import { useOutside } from "../context";

/** What the address carried after its "#": the link's token, and the button that was
    pressed in the email. */
interface Link {
  token: string | null;
  wanted: AccessChoice | null;
}

function read(hash: string): Link {
  const carried = new URLSearchParams(hash.replace(/^#/, ""));
  const wanted = carried.get("do");
  return {
    token: carried.get("t") || null,
    wanted: wanted === "approve" || wanted === "deny" ? wanted : null,
  };
}

/** Nothing tells a page that its "#" part changed in a way this screen follows: the
    link is read once, when the page wakes. */
const never = () => () => undefined;

/**
 * The page behind a button of one of FRIIS's emails (/access/#t=<token>&do=approve).
 * A browser never sends what follows "#" to a server, so the token reaches no log on
 * the way here. It is read once, kept in memory, and taken out of the address bar and
 * the history: a link that can approve an account should not stay on the screen.
 *
 * The page is drawn at build time too, where there is no address: there the "#" part
 * is null, and the reader's own arrives when the page wakes in their browser.
 */
export function AccessScreen() {
  const { api } = useOutside();
  const hash = useSyncExternalStore(
    never,
    () => window.location.hash,
    () => null,
  );
  const [link, setLink] = useState<Link | null>(null);
  // Kept from the first draw in the browser: clearing the address below must not lose it.
  if (link === null && hash !== null) setLink(read(hash));
  useEffect(() => {
    if (link !== null && window.location.hash) {
      window.history.replaceState(null, "", window.location.pathname + window.location.search);
    }
  }, [link]);
  if (link === null) return <p className="quiet">Opening…</p>;
  return <AccessView api={api} token={link.token} wanted={link.wanted} />;
}
