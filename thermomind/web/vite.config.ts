import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// Dev: agent na 127.0.0.1:8765 (python -m thermomind_agent --demo). Token podaj w adresie: http://localhost:5173/#token=...
const AGENT = process.env.THERMOMIND_AGENT ?? "http://127.0.0.1:8765";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: {
      "/api": { target: AGENT, changeOrigin: true },
      "/ws": { target: AGENT.replace("http", "ws"), ws: true, changeOrigin: true },
    },
  },
  build: {
    target: "es2022",
    chunkSizeWarningLimit: 900,
    rollupOptions: { output: { manualChunks: (id: string) => (/node_modules\/(echarts|zrender)\//.test(id) ? "echarts" : undefined) } },
  },
  test: { environment: "jsdom", include: ["src/**/*.test.{ts,tsx}"] },
});
