/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// base "./": every asset path is relative, so the same build runs under any path on
// any static host (GitHub Pages serves a project at /<repository>/). Routes live in
// the URL hash for the same reason: a static host needs no rewrite rules.
export default defineConfig({
  base: "./",
  plugins: [react()],
  build: { outDir: "dist", sourcemap: true },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["src/test/setup.ts"],
    css: false,
  },
});
