import { defineConfig } from "vite";
import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";

// 构建产物在 dist/。后端找到 ../frontend/dist 时会顺带托管（见 backend/app/main.py 的 WEB_DIR）。
const demoModule = (name) => fileURLToPath(new URL("./src/demo/" + name, import.meta.url));
export default defineConfig(({mode}) => ({
  resolve: { alias: mode === "demo" ? [
    {find: /^\.{1,2}\/api\.js$/, replacement: demoModule("data.js")},
    ...["Settings", "Sources", "Voice", "Write"].map(name => ({find: "./pages/"+name+".jsx", replacement: demoModule(name+".jsx")})),
  ] : [] },
  plugins: [react()],
  base: "./",
  build: { chunkSizeWarningLimit: mode === "demo" ? 3200 : 500, modulePreload: mode !== "demo", outDir: mode === "demo" ? "dist-demo" : "dist", emptyOutDir: true, assetsDir: "assets" },
  server: {
    port: 5173,
    // 开发时把 API 反代到本地后端，前端跑 5173、后端跑 8000
    proxy: Object.fromEntries(
      ["/health", "/articles", "/drafts", "/sources", "/style", "/brand-voices",
       "/settings", "/jobs", "/usage", "/exports", "/confirm", "/ignore", "/filter",
       "/ingest", "/external", "/publish", "/workflow", "/auth", "/audit"].map((p) => [p, { target: "http://127.0.0.1:8000", changeOrigin: true }])
    ),
  },
}));
