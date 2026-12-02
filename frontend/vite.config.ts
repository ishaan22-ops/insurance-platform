/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// One origin for the browser: the dev server routes each API prefix to its service, so the
// services need no CORS. The same table is mirrored in nginx.conf for the container build.
const host = process.env.API_HOST ?? "http://127.0.0.1";
const svc = (port: number) => ({ target: `${host}:${port}`, changeOrigin: true });

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      // Must precede /api/v1/claims: claim documents belong to document-service.
      "^/api/v1/claims/[^/]+/documents": svc(8004),
      "/api/v1/documents": svc(8004),
      "/api/v1/customers": svc(8001),
      "/api/v1/auth": svc(8001),
      "/api/v1/policies": svc(8002),
      "/api/v1/claims": svc(8003),
      "/api/v1/fraud": svc(8005),
      "/api/v1/notifications": svc(8006),
    },
  },
  test: {
    environment: "jsdom",
    globals: false,
  },
});
