/**
 * The source files a module pulls in statically: what is in its chunk or in a chunk it must wait for.
 * `import()` and `import type` are not followed. For download-size guards (aud-webperf).
 */
import { existsSync, readFileSync, statSync } from "node:fs";
import { dirname, join, relative, resolve } from "node:path";

const SRC = resolve(__dirname, "..");
const STATIC = /^\s*(?:import|export)\s+(?!type\b)(?:[\w*$\s{},]*?\sfrom\s+)?["'](\.{1,2}\/[^"']+)["']/gm;

function locate(from: string, spec: string): string | undefined {
  const base = resolve(dirname(from), spec);
  return ["", ".ts", ".tsx", "/index.ts", "/index.tsx"].map((end) => base + end)
    .find((path) => existsSync(path) && statSync(path).isFile());
}

export function staticImports(entry: string): string[] {
  const seen = new Set<string>();
  const queue = [join(SRC, entry)];
  while (queue.length) {
    const file = queue.pop()!;
    if (seen.has(file)) continue;
    seen.add(file);
    if (!/\.tsx?$/.test(file)) continue;
    for (const match of readFileSync(file, "utf8").matchAll(STATIC)) {
      const next = locate(file, match[1]);
      if (next) queue.push(next);
    }
  }
  return [...seen].map((file) => relative(SRC, file).replace(/\\/g, "/"));
}
