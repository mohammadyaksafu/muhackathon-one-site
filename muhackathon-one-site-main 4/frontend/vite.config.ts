import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The API base is read at runtime from VITE_API_BASE (default localhost:8080,
// i.e. the dockerized load balancer). A dev proxy also forwards /api in dev.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: process.env.VITE_API_BASE || "http://localhost:8080",
        changeOrigin: true,
        rewrite: (p) => p.replace(/^\/api/, ""),
        headers: { "X-Forwarded-Prefix": "/api" }, // /api/docs (Swagger) then loads /api/openapi.json
      },
    },
  },
});
