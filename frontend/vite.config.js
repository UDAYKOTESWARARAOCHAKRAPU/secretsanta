import { defineConfig } from "vite";

// JSX is compiled by esbuild directly (React 17+ automatic runtime).
export default defineConfig({
  esbuild: { jsx: "automatic" },
  server: {
    port: 5173,
    proxy: { "/api": "http://127.0.0.1:5000" },
  },
  build: { outDir: "dist", sourcemap: false },
});
