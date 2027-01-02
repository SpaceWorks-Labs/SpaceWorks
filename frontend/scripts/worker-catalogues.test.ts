// @vitest-environment node
import { existsSync } from "node:fs";
import { resolve } from "node:path";
import { build, type InlineConfig } from "vite";
import { describe, expect, it } from "vitest";
import config from "../vite.config";
import { kioskWorkerConfig } from "./kiosk-pwa";
import { WORKER_ENTRIES } from "./i18n-worker-closure.mjs";

const root = resolve(__dirname, "..");
/** Translated text from src/locales/de that must not travel in a worker. */
const GERMAN = "Tabelle durchsuchen";

async function code(options: InlineConfig, entry: string) {
  const result = await build({ configFile: false, root, publicDir: false, logLevel: "silent", ...options,
    build: { write: false, minify: false, rollupOptions: { input: resolve(root, entry), output: { format: "es", codeSplitting: false } }, ...options.build } });
  if (Array.isArray(result) || !("output" in result)) throw new Error("unexpected output");
  return result.output.map((item) => item.type === "chunk" ? item.code : "").join("");
}

describe("worker bundles", () => {
  it.each(WORKER_ENTRIES)("%s builds although the app has translated catalogues", async (entry) => {
    expect(existsSync(resolve(root, "src/locales/de/messages.po"))).toBe(true);
    const options = entry === "src/sw.ts" ? kioskWorkerConfig(root, [])
      : { plugins: (config as { worker: { plugins: () => InlineConfig["plugins"] } }).worker.plugins() };
    const text = await code(options, entry);
    expect(text.length).toBeGreaterThan(1000);
    expect(text).not.toContain(GERMAN);
  }, 60_000);
});
