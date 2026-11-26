import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = { title: "No such page" };

/** An address FRIIS does not have. The static export writes it as 404.html, which the
    web server sends for any unknown path. */
export default function NotFound() {
  return (
    <div className="view">
      <header className="view__head">
        <div>
          <h1>No such page</h1>
          <p className="lede">This address is not one of FRIIS&apos;s screens.</p>
        </div>
      </header>
      <p>
        <Link className="button" href="/">
          Go to Ask
        </Link>
      </p>
    </div>
  );
}
