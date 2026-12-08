/// <reference types="vitest/config" />
import path from "node:path";
import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// The app's Content-Security-Policy. Added only to the production build because
// Vite's dev server injects inline scripts. 'wasm-unsafe-eval' is for the meshopt
// decoder that loads the terrain model.
const CSP = [
  "default-src 'self'",
  "script-src 'self' 'wasm-unsafe-eval'",
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self'",
  // The hosted read-only store (deploy/query) that the live dashboard queries; render.yaml allows it too.
  "connect-src 'self' https://foothold-query.onrender.com",
  "worker-src 'self' blob:",
  "base-uri 'none'",
  "form-action 'none'",
].join("; ");

function cspMeta(): Plugin {
  return {
    name: "foothold-csp-meta",
    apply: "build",
    transformIndexHtml: () => [
      { tag: "meta", attrs: { "http-equiv": "Content-Security-Policy", content: CSP }, injectTo: "head-prepend" },
    ],
  };
}

export default defineConfig({
  plugins: [react(), tailwindcss(), cspMeta()],
  resolve: { alias: { "@": path.resolve(__dirname, "./src") } },
  build: { target: "es2022", chunkSizeWarningLimit: 900 },
  // In development the hosted store answers through this proxy: its CORS list names only the deployed origins.
  server: {
    proxy: {
      "/live": {
        target: "https://foothold-query.onrender.com",
        changeOrigin: true,
        rewrite: (p) => p.replace(/^\/live/, ""),
        configure: (proxy) => proxy.on("proxyReq", (req) => req.removeHeader("origin")),
      },
    },
  },
  test: { environment: "node", include: ["src/**/*.test.ts"] },
});
