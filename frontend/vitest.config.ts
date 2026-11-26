import { defineConfig } from "vitest/config";

// The tests run on Vitest with jsdom. Next.js builds the app (Turbopack); nothing here
// is part of that build. JSX is compiled by the test runner itself.
export default defineConfig({
  esbuild: { jsx: "automatic" },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["src/test/setup.ts"],
    css: false,
    exclude: ["node_modules", ".next", "out"],
  },
});
