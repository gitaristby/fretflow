/// <reference types="vitest/config" />

import { fileURLToPath, URL } from "node:url";

import vue from "@vitejs/plugin-vue";
import { defineConfig } from "vite";

// Absolute asset URLs: the SPA is served from the site root and uses history
// routing, so a relative base resolves against path-like URLs (`/t/{id}/practice`
// looks for `/t/{id}/assets/...`). FastAPI serves the bundle from `/`
// (see backend/app/main.py).
export default defineConfig({
  base: "/",
  plugins: [vue()],
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },
  // `vitest` reads this block: the same `@/` alias as the build, a DOM for the
  // composables that touch `window`, and one setup file with the browser APIs
  // the tests replace (localStorage, animation frames).
  test: {
    environment: "happy-dom",
    setupFiles: ["./tests/setup.ts"],
    include: ["tests/**/*.spec.ts", "tests/**/*.test.ts"],
  },
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: fileURLToPath(new URL("../backend/app/static", import.meta.url)),
    emptyOutDir: true,
    sourcemap: false,
    rollupOptions: {
      output: {
        // The `?url` import of the AudioWorklet processor lands in the same
        // shared chunk as the library that uses it, so both files would get
        // the `spessasynth_processor.min-*` name. Name them by their role:
        // the chunk carrying the library code and the emitted processor file.
        chunkFileNames(chunk) {
          const isLibraryChunk = chunk.moduleIds.some((id) =>
            id.endsWith("spessasynth_processor.min.js?url"),
          );
          return isLibraryChunk
            ? "assets/spessasynth-lib-[hash].js"
            : "assets/[name]-[hash].js";
        },
        assetFileNames(asset) {
          const isProcessor = asset.names.some((name) =>
            name.endsWith("spessasynth_processor.min.js"),
          );
          return isProcessor
            ? "assets/spessasynth-processor-[hash][extname]"
            : "assets/[name]-[hash][extname]";
        },
      },
    },
  },
});
