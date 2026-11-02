import { defineConfig } from "tsup";

export default defineConfig({
  // fees.json is bundled into the output, so the published code carries the table itself.
  entry: { index: "src/index.ts" },
  format: ["esm", "cjs"],
  dts: true,
  sourcemap: true,
  clean: true,
  splitting: false,
  treeshake: true,
  target: "es2020",
  platform: "neutral",
});
