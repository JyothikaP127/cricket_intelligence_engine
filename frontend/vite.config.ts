import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { loadEnv } from "vite";
import { defineConfig } from "vitest/config";

// The browser calls `${VITE_API_BASE_URL}/api/v1/...`. Leave VITE_API_BASE_URL empty in
// development: the dev/preview server then proxies /api and /health to the FastAPI backend
// (API_PROXY_TARGET, default http://localhost:8000), so no CORS setup is needed locally.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, "..", "");
  const target = env.API_PROXY_TARGET || "http://localhost:8000";
  const proxy = {
    "/api": { target, changeOrigin: true },
    "/health": { target, changeOrigin: true },
  };
  return {
    envDir: "..", // the repository-root .env (only VITE_* variables reach the browser)
    plugins: [react(), tailwindcss()],
    server: { port: 5173, proxy },
    preview: { port: 4173, proxy },
    build: { sourcemap: true },
    test: {
      environment: "jsdom",
      globals: true,
      setupFiles: ["./src/test/setup.ts"],
      css: false,
      restoreMocks: true,
      // Form tests type with userEvent; on a busy machine they can pass the 5 s default.
      testTimeout: 15_000,
      // Tests never depend on a developer's .env: same-origin API, mocked fetch.
      env: { VITE_API_BASE_URL: "" },
    },
  };
});
