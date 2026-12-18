import { fileURLToPath } from "node:url";
import { normalizePath, type Plugin } from "vite";

export function previewNodeBuiltins(stubPath?: string) {
  if (stubPath === undefined) {
    const moduleUrl = new URL(import.meta.url);
    if (moduleUrl.protocol !== "file:") {
      throw new Error("previewNodeBuiltins requires a stub path when loaded outside the filesystem.");
    }
    stubPath = fileURLToPath(new URL("../src/lib/nodeBuiltinStub.ts", moduleUrl));
  }
  const normalizedStubPath = normalizePath(stubPath);

  return {
    name: "spaceworks-preview-node-builtins",
    enforce: "pre",
    applyToEnvironment: ({ config }) => config.consumer === "client",
    resolveId(source: string, importer?: string) {
      if (!["path", "crypto", "node:path", "node:fs/promises"].includes(source)) return null;
      const packageFile = importer?.replace(/\\/g, "/").split(/(?:^|\/)node_modules\//).slice(1).pop();
      if (!packageFile || !/^(?:occt-import-js|@tracespace\/core)\//.test(packageFile)) return null;
      return normalizedStubPath;
    },
  } satisfies Plugin;
}
