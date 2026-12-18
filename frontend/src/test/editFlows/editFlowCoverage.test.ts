/// <reference types="node" />
// Decision 1123: every edit form / mutation hook is registered with the tests that prove it in each object state.
// Shared by UI-EDIT-A and UI-EDIT-B: each lane owns its own `<area>.ts` registry in this folder; this file only reads
// them. Population: every non-test source file under src/ with a `useMutation(` call that some registry owns.
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, relative, resolve } from "node:path";
import { describe, expect, it } from "vitest";
import type { AreaRegistry, EditFlow, PendingFlow, StateProof } from "./types";

const modules = import.meta.glob<{ registry: AreaRegistry }>(["./*.ts", "!./types.ts", "!./*.test.ts"], { eager: true });
const registries = Object.values(modules).map(module => module.registry);

function srcRoot() {
  for (let directory = resolve(process.cwd()); ; directory = dirname(directory)) {
    for (const candidate of [resolve(directory, "src"), resolve(directory, "frontend/src")]) {
      if (existsSync(resolve(candidate, "test/editFlows/types.ts"))) return candidate;
    }
    if (dirname(directory) === directory) throw new Error("edit-flow guard cannot locate frontend/src");
  }
}
const src = srcRoot();

function sources(directory: string): string[] {
  return readdirSync(directory).flatMap(name => {
    const path = resolve(directory, name);
    if (statSync(path).isDirectory()) return ["generated", "test", "node_modules"].includes(name) ? [] : sources(path);
    return /\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name) ? [path] : [];
  });
}
const mutationFiles = sources(src).filter(path => readFileSync(path, "utf8").includes("useMutation("))
  .map(path => relative(src, path).split("\\").join("/")).sort();

const owns = (registry: AreaRegistry, file: string) => registry.owns.some(path => path.endsWith("/") ? file.startsWith(path) : file === path);
const isPending = (entry: EditFlow | PendingFlow): entry is PendingFlow => "pending" in entry;
const testText = new Map<string, string | null>();
function proven(ref: string): string | null {
  const [file, ...rest] = ref.split(" > ");
  const title = rest.join(" > ");
  if (!testText.has(file)) testText.set(file, existsSync(resolve(src, file)) ? readFileSync(resolve(src, file), "utf8") : null);
  const text = testText.get(file);
  if (text === null || text === undefined) return `${ref}: test file not found`;
  return [`"${title}"`, `'${title}'`, `\`${title}\``].some(quoted => text.includes(quoted)) ? null : `${ref}: no test with that title`;
}
const refsOf = (proof: StateProof) => ("na" in proof ? [] : proof);

describe("edit-flow coverage guard (decision 1123)", () => {
  it("finds the registries and the mutation population", () => {
    expect(registries.length).toBeGreaterThan(0);
    expect(mutationFiles.length).toBeGreaterThan(100);
  });

  it("gives every mutation file an owning area", () => {
    expect(mutationFiles.filter(file => !registries.some(registry => owns(registry, file)))).toEqual([]);
  });

  it("gives every owned file exactly one owning area", () => {
    const clashes = mutationFiles.map(file => [file, registries.filter(registry => owns(registry, file)).map(registry => registry.area)] as const)
      .filter(([, areas]) => areas.length > 1).map(([file, areas]) => `${file}: ${areas.join(" + ")}`);
    expect(clashes).toEqual([]);
  });

  for (const registry of registries) {
    describe(`${registry.area} (${registry.owner})`, () => {
      it("registers every owned edit form and mutation hook", () => {
        expect(mutationFiles.filter(file => owns(registry, file) && !(file in registry.flows))).toEqual([]);
      });

      it("registers nothing it does not own or that no longer mutates", () => {
        expect(Object.keys(registry.flows).filter(file => !owns(registry, file) || !mutationFiles.includes(file))).toEqual([]);
      });

      it("maps every state to tests that exist, or to a reviewed reason", () => {
        const problems: string[] = [];
        for (const [file, entry] of Object.entries(registry.flows)) {
          if (isPending(entry)) {
            if (!entry.pending.trim()) problems.push(`${file}: pending without a reason`);
            for (const ref of entry.tests ?? []) { const problem = proven(ref); if (problem) problems.push(`${file}: ${problem}`); }
            continue;
          }
          if (!Object.keys(entry.states).length) problems.push(`${file}: no states`);
          for (const [state, proof] of Object.entries(entry.states)) {
            if ("na" in proof) { if (!proof.na.trim()) problems.push(`${file} [${state}]: N/A without a reason`); continue; }
            if (!refsOf(proof).length) problems.push(`${file} [${state}]: no tests`);
            for (const ref of refsOf(proof)) { const problem = proven(ref); if (problem) problems.push(`${file} [${state}]: ${problem}`); }
          }
        }
        expect(problems).toEqual([]);
      });

      it("keeps the pending list a ratchet", () => {
        expect(Object.values(registry.flows).filter(isPending).length).toBe(registry.pendingCeiling);
      });
    });
  }
});
