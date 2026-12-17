import tailwindcss from "@tailwindcss/vite";
import { sveltekit } from "@sveltejs/kit/vite";
import { svelteTesting } from "@testing-library/svelte/vite";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [tailwindcss(), sveltekit()],
  test: {
    projects: [
      {
        // Logic, stores, server code: Node, as before.
        extends: true,
        test: {
          name: "node",
          include: ["src/**/*.test.ts"],
          exclude: ["src/**/*.svelte.test.ts"],
          environment: "node",
        },
      },
      {
        // Component tests (*.svelte.test.ts): jsdom with Svelte's browser build.
        extends: true,
        plugins: [svelteTesting()],
        test: {
          name: "dom",
          include: ["src/**/*.svelte.test.ts"],
          environment: "jsdom",
        },
      },
    ],
  },
});
