import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// 构建产物在 dist/。后端找到 ../frontend/dist 时会顺带托管（见 backend/app/main.py 的 WEB_DIR）。
export default defineConfig({
  plugins: [react()],
  base: "./",
  build: { outDir: "dist", emptyOutDir: true, assetsDir: "assets" },
  server: {
    port: 5173,
    // 开发时把 API 反代到本地后端，前端跑 5173、后端跑 8000
    proxy: Object.fromEntries(
      ["/health","/articles","/drafts","/sources","/style","/brand-voices","/tone",
       "/settings","/jobs","/usage","/exports","/self-detector","/humanize","/translate",
       "/polish","/check","/naturalness","/rewrite","/compose","/confirm","/ignore",
       "/filter","/ingest","/external","/search","/publish","/m/","/platforms","/matrix",
       "/training","/detector","/workflow","/auth","/audit"].map((p) => [p, { target: "http://127.0.0.1:8000", changeOrigin: true }])
    ),
  },
});
