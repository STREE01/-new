import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    fs: {
      allow: [".."],
    },
    proxy: {
      "/api": "http://127.0.0.1:8866",
      "/assets": "http://127.0.0.1:8866",
      "^/auth-.*": "http://127.0.0.1:8866",
      "^/507d24dae0acaad880de537760361971\\.png$": "http://127.0.0.1:8866",
      "^/ref-border-.*": "http://127.0.0.1:8866",
      "^/border-study/.*": "http://127.0.0.1:8866",
      "/login.html": "http://127.0.0.1:8866",
      "/register.html": "http://127.0.0.1:8866"
    },
  },
  build: {
    outDir: "dist",
    emptyOutDir: true,
  },
});
