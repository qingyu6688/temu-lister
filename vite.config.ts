/// <reference types="vitest/config" />
import path from "node:path";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

import { devBackend } from "./scripts/dev-backend.ts";

const DEV_PORT = 1430;

export default defineConfig({
  plugins: [react(), tailwindcss(), devBackend()],
  resolve: { alias: { "@": path.resolve(import.meta.dirname, "src") } },
  // 不清屏，避免挡住 Rust 的编译报错
  clearScreen: false,
  server: {
    host: "127.0.0.1",
    port: DEV_PORT,
    strictPort: true,
    watch: { ignored: ["**/src-tauri/**", "**/backend/**", "**/target/**", "**/.dev-data/**"] },
  },
  build: { chunkSizeWarningLimit: 1024 },
  test: { include: ["src/**/*.test.ts"] },
});
