import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Dev: `npm run dev` on 5173 proxies the API to `eki serve` on 8000 (same-origin, no CORS).
// Prod: `npm run build` -> dist/, served by FastAPI (EKI_FRONTEND_DIR) from the same container.
const API = process.env.EKI_API_URL ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": API,
      "/auth": API,
      "/health": API,
    },
  },
  build: { outDir: "dist", sourcemap: false },
});
