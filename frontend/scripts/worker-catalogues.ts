import type { Plugin } from "vite";

/**
 * Workers show no text, but some modules they share with the app import lib/i18n.ts, which loads every
 * translated catalogue. A worker build has no Lingui plugin to compile a .po file, and a megabyte of
 * translations does not belong in a worker either, so there a catalogue is empty.
 */
export function noWorkerCatalogues(): Plugin {
  return {
    name: "spaceworks-no-worker-catalogues",
    enforce: "pre",
    load(id) { return /\.po(?:\?|$)/.test(id) ? { code: "export const messages = {};", moduleType: "js" } : null; },
  };
}
