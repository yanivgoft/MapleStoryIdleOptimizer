/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  build: {
    rollupOptions: {
      output: {
        assetFileNames: (asset) =>
          asset.names.includes("eng.traineddata.gz")
            ? "assets/ocr/[hash]/[name][extname]"
            : "assets/[name]-[hash][extname]",
      },
    },
  },
  server: { port: 5173 },
  test: { environment: "node", include: ["src/**/*.test.{ts,tsx}"] },
});
