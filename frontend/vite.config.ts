import tailwind from "@tailwindcss/vite";
import { defineConfig } from "vitest/config";
export default defineConfig({
  plugins: [tailwind()],
  server: {
    host: "127.0.0.1",
    strictPort: true,
    proxy: {
      "/api/v1": "http://127.0.0.1:8000",
      "^/health/ready$": "http://127.0.0.1:8000",
    },
  },
  test: { environment: "jsdom" },
});
