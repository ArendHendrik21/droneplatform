import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import path from "node:path";

// Unit/component tests only (no live backend, DB, or browser) - complements
// the backend's pytest suite, not a replacement for real end-to-end
// verification (ARCHITECTURE.md §28 names Playwright for that; not set up
// yet, see this milestone's report for why).
export default defineConfig({
  plugins: [react()],
  test: {
    environment: "jsdom",
    setupFiles: ["./vitest.setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
  },
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
});
