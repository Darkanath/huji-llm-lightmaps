import { fileURLToPath } from "node:url";

import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

const here = (path: string): string => fileURLToPath(new URL(path, import.meta.url));

// Two pages: the workspace and the component gallery (specs/002-ui-workspace/plan.md).
export default defineConfig({
  plugins: [react()],
  build: {
    rollupOptions: {
      input: {
        index: here("./index.html"),
        gallery: here("./gallery.html"),
      },
    },
  },
  server: {
    // In development the stand-in runs on the host; in the container nginx does this.
    proxy: { "/api": "http://localhost:8000" },
  },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.{ts,tsx}", "tests/**/*.test.ts"],
    setupFiles: ["./tests/setup.ts"],
    css: { modules: { classNameStrategy: "non-scoped" } },
    // Removed once the first test exists (T008).
    passWithNoTests: true,
  },
});
