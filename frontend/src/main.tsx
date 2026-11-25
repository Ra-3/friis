import "@fontsource/ibm-plex-sans/400.css";
import "@fontsource/ibm-plex-sans/500.css";
import "@fontsource/ibm-plex-sans/600.css";
import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource/ibm-plex-mono/500.css";
import "@fontsource/ibm-plex-serif/400.css";
import "./styles.css";

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { createApi } from "./api/client";
import { App } from "./App";
import { loadConfig } from "./config";

const root = document.getElementById("root");
if (!root) throw new Error("index.html has no #root element");

// The API's address comes from config.json at run time (config.ts).
void loadConfig().then(({ apiUrl }) => {
  createRoot(root).render(
    <StrictMode>
      <App api={createApi(apiUrl)} apiUrl={apiUrl} />
    </StrictMode>,
  );
});
