import "@fontsource-variable/bricolage-grotesque";
import "@fontsource/ibm-plex-sans/400.css";
import "@fontsource/ibm-plex-sans/500.css";
import "@fontsource/ibm-plex-sans/600.css";
import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource/ibm-plex-mono/500.css";
import "@fontsource/ibm-plex-serif/400.css";
import "../styles/tokens.css";
import "../styles/base.css";
import "../styles/shell.css";
import "../styles/run.css";
import "../styles/answer.css";
import "../styles/figures.css";
import "../styles/documents.css";
import "../styles/screens.css";
import "../styles/flow.css";

import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";

import { Desk } from "../desk/Desk";
import { THEME_SCRIPT } from "../themeScript";

export const metadata: Metadata = {
  title: { default: "FRIIS", template: "%s | FRIIS" },
  description:
    "FRIIS: cited answers to portfolio-risk and investment-policy questions. Advisory only; synthetic data.",
};

export const viewport: Viewport = {
  colorScheme: "light dark",
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f3f5fa" },
    { media: "(prefers-color-scheme: dark)", color: "#070b14" },
  ],
};

/**
 * The document every address shares. It is written at build time (a static export:
 * plain files any web server can serve), so nothing here knows the API or the reader.
 * <Desk> finds both in the browser.
 */
export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    // The theme script sets data-theme before React wakes: the one attribute React is
    // told not to compare with what it drew at build time.
    <html lang="en" data-scroll-behavior="smooth" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} />
      </head>
      <body>
        <Desk>{children}</Desk>
      </body>
    </html>
  );
}
