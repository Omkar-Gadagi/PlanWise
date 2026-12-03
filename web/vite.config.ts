import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
// vitest/config's defineConfig = Vite's, plus typing for the `test` section.
import { defineConfig } from "vitest/config";

// In development the UI runs on http://localhost:5173 and forwards API calls to the
// FastAPI server, so the browser sees ONE origin (no CORS needed). Point it elsewhere
// with PLANWISE_API, e.g.  $env:PLANWISE_API="http://127.0.0.1:8010"; npm run dev
const api = process.env.PLANWISE_API ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  // Never turn small files into data: URLs: the Content-Security-Policy only allows files.
  build: { assetsInlineLimit: 0 },
  server: {
    port: 5173,
    proxy: { "/api": api, "/health": api },
    // The UI imports docs/example-queries.sql and tests/fixtures/plans/*.json from the
    // repo root (one level up), so the examples always match the backend's test data.
    fs: { allow: [".."] },
  },
  test: {
    environment: "node",
  },
});
