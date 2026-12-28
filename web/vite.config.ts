import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  // The built app is committed, so running it needs Python only.
  build: { outDir: "../agentflow/web", emptyOutDir: true },
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
});
