import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import path from "node:path";

// 客户端渲染进程构建：产物以 file:// 加载，base 必须为 ./
export default defineConfig({
  root: __dirname,
  base: "./",
  plugins: [react()],
  build: {
    outDir: path.resolve(__dirname, "../../dist/renderer"),
    emptyOutDir: true,
    target: "chrome120",
  },
});
