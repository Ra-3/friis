import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTypeScript from "eslint-config-next/typescript";

export default defineConfig([
  ...nextVitals,
  ...nextTypeScript,
  // schema.ts is generated from docs/openapi.json; the rest is build output.
  globalIgnores([".next/**", "out/**", "next-env.d.ts", "src/api/schema.ts"]),
]);
