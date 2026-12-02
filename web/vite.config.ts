import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

// Served at engineerfamily.net/wishlists/; in dev the API (and, where present, the site header) come from uvicorn.
export default defineConfig({
  base: "/wishlists/",
  plugins: [react()],
  server: {
    proxy: {
      "/wishlists/api": "http://localhost:8000",
      "/shared": "http://localhost:8000",
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    passWithNoTests: true,
  },
});
