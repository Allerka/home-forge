import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    // The API runs separately; proxying keeps the frontend on one origin so
    // there is nothing to configure when it is served from the backend later.
    proxy: {
      "/api": { target: "http://127.0.0.1:8766", changeOrigin: true },
    },
  },
  test: {
    // A browser's worth of globals: localStorage and location are what the
    // settings and the addresses are made of.
    environment: "jsdom",
    include: ["src/**/*.test.ts", "src/**/*.test.tsx"],
  },
});
