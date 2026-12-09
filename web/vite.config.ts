import { svelte } from "@sveltejs/vite-plugin-svelte";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "vite";

// During development the browser talks to Vite, which forwards /api to the Go backend.
export default defineConfig({
  plugins: [tailwindcss(), svelte()],
  server: {
    host: true,
    proxy: { "/api": "http://localhost:8080" },
  },
  build: { outDir: "dist", emptyOutDir: true },
});
