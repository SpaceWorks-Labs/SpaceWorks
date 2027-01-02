// @vitest-environment node

import { isAbsolute, resolve } from "node:path";
import { normalizePath } from "vite";
import { describe, expect, it } from "vitest";
import { previewNodeBuiltins } from "./preview-node-builtins";

const stubPath = resolve("preview-node-builtins-test-stub.ts");
const { resolveId } = previewNodeBuiltins(stubPath);
const specifiers = ["path", "crypto", "node:path", "node:fs/promises"];
const vendorImporters = [
  "/repo/frontend/node_modules/occt-import-js/dist/occt-import-js.js",
  "/repo/frontend/node_modules/@tracespace/core/dist/tracespace-core.js",
  "C:\\repo\\frontend\\node_modules\\occt-import-js\\dist\\occt-import-js.js",
  "C:\\repo\\frontend\\node_modules\\@tracespace\\core\\dist\\tracespace-core.js",
];

describe.each(vendorImporters)("preview built-ins from %s", (importer) => {
  it.each(specifiers)("resolves %s to the empty browser module", (source) => {
    expect(resolveId(source, importer)).toBe(normalizePath(stubPath));
  });

  it.each(["node:fs", "node:crypto", "path/subpath", "node:fs/promises-extra", "react"])(
    "leaves %s to Vite",
    (source) => expect(resolveId(source, importer)).toBeNull(),
  );
});

describe.each([
  "/repo/frontend/src/features/events/preview.worker.ts",
  "C:\\repo\\frontend\\src\\features\\events\\preview.worker.ts",
  "/repo/frontend/node_modules/occt-import-js-extra/index.js",
  "/repo/frontend/node_modules/@tracespace/core-extra/index.js",
  "/repo/frontend/node_modules/occt-import-js/node_modules/another-package/index.js",
  undefined,
])("importer outside the preview vendors (%s)", (importer) => {
  it.each(specifiers)("leaves %s to Vite", (source) => {
    expect(resolveId(source, importer)).toBeNull();
  });
});

it("defaults to the absolute path of the browser stub", () => {
  const defaultStubPath = previewNodeBuiltins().resolveId("path", vendorImporters[0]);
  expect(defaultStubPath).toMatch(/\/src\/lib\/nodeBuiltinStub\.ts$/);
  expect(isAbsolute(defaultStubPath ?? "")).toBe(true);
});
