import { readdirSync, readFileSync } from "node:fs";
import { dirname, join, relative, resolve } from "node:path";
import ts from "typescript";
import { expect, it } from "vitest";
import baseline from "./wireTypes.baseline.json";

// Decision 2279 (api-contract, "A lasting check"): the type of a server answer comes from `src/generated/api.ts`
// (narrowed with `Refine<>`), so a field the server does not send fails to compile. The baseline holds the calls that
// still use a hand-written type, per file. It may only shrink: never raise a number, and lower it after a migration.
const SRC = resolve(__dirname, "..");
const GENERATED = join(SRC, "generated", "api.ts");
const REQUESTS = new Set(["staffRequest", "memberRequest", "useStaffGet", "tenantPublicRequest", "usePaginatedQuery", "giverRequest",
  "stationRequest", "mfaRequest", "usePrivateRequest", "tenantMemberRequest", "publicAnonymousRequest", "publicV1Request",
  "operatorRequest", "apiGet", "profileRequest", "payLinkRequest", "screenRequest", "fetchJson", "useStaffQuery", "useProgrammeQuery"]);
/** Wrappers without fields of their own that matter here: only what they hold is checked. */
const WRAPPERS = new Set(["Array", "ReadonlyArray", "Partial", "Required", "Readonly", "Pick", "Omit", "Extract", "Exclude", "NonNullable",
  "Record", "Paginated", "Refine"]);
type Source = { file: ts.SourceFile; types: Map<string, ts.Node>; imports: Map<string, { from: string; name: string }> };
const sources = new Map<string, Source | null>();

function modulePath(from: string, specifier: string): string | null {
  if (!specifier.startsWith(".")) return null;
  const base = resolve(dirname(from), specifier);
  return [`${base}.ts`, `${base}.tsx`, join(base, "index.ts"), join(base, "index.tsx")].find(path => ts.sys.fileExists(path)) ?? null;
}

function load(path: string): Source | null {
  const known = sources.get(path);
  if (known !== undefined) return known;
  const file = ts.createSourceFile(path, readFileSync(path, "utf8"), ts.ScriptTarget.Latest, false, path.endsWith("x") ? ts.ScriptKind.TSX : ts.ScriptKind.TS);
  const source: Source = { file, types: new Map(), imports: new Map() };
  for (const node of file.statements) {
    if (ts.isTypeAliasDeclaration(node) || ts.isInterfaceDeclaration(node)) source.types.set(node.name.text, node);
    const specifier = (ts.isImportDeclaration(node) || ts.isExportDeclaration(node)) && node.moduleSpecifier;
    if (!specifier || !ts.isStringLiteral(specifier)) continue;
    const from = modulePath(path, specifier.text);
    const names = ts.isImportDeclaration(node) ? node.importClause?.namedBindings : node.exportClause;
    if (!from || !names || !(ts.isNamedImports(names) || ts.isNamedExports(names))) continue;
    for (const item of names.elements) source.imports.set(item.name.text, { from, name: (item.propertyName ?? item.name).text });
  }
  sources.set(path, source);
  return source;
}

/** True when the type names fields that nobody checked against the server's schema. */
function handWritten(node: ts.Node | undefined, path: string, seen: Set<string>): boolean {
  if (!node) return false;
  if (ts.isTypeLiteralNode(node)) return node.members.length > 0;
  if (ts.isInterfaceDeclaration(node)) return node.members.length > 0
    || (node.heritageClauses ?? []).some(clause => clause.types.some(type => named(type.expression.getText(load(path)?.file), type.typeArguments, path, seen)));
  if (ts.isTypeAliasDeclaration(node)) return handWritten(node.type, path, seen);
  if (ts.isTypeReferenceNode(node)) return named(node.typeName.getText(load(path)?.file), node.typeArguments, path, seen);
  if (node.kind === ts.SyntaxKind.AnyKeyword || ts.isImportTypeNode(node)) return true;
  if (ts.isIndexedAccessTypeNode(node)) return handWritten(node.objectType, path, seen);
  if (ts.isUnionTypeNode(node) || ts.isIntersectionTypeNode(node)) return node.types.some(type => handWritten(type, path, seen));
  if (ts.isTupleTypeNode(node)) return node.elements.some(type => handWritten(type, path, seen));
  if (ts.isArrayTypeNode(node)) return handWritten(node.elementType, path, seen);
  if (ts.isParenthesizedTypeNode(node) || ts.isTypeOperatorNode(node)) return handWritten(node.type, path, seen);
  return false;
}

function named(name: string, args: readonly ts.Node[] | undefined, path: string, seen: Set<string>): boolean {
  // `Refine` itself checks its second argument against the generated type.
  if (WRAPPERS.has(name)) return (name === "Refine" ? args?.slice(0, 1) : args)?.some(arg => handWritten(arg, path, seen)) ?? false;
  if (path === GENERATED) return false;
  const key = `${path}:${name}`;
  if (seen.has(key)) return false;
  seen.add(key);
  const source = load(path);
  const local = source?.types.get(name);
  if (local) return handWritten(local, path, seen) || (args?.some(arg => handWritten(arg, path, seen)) ?? false);
  const imported = source?.imports.get(name);
  // A type parameter or a platform type (Blob) is not an answer's shape; an import that cannot be followed is not proven.
  return imported ? named(imported.name, args, imported.from, seen) : false;
}

function handTypedCalls(path: string): number {
  const source = load(path);
  let count = 0;
  const visit = (node: ts.Node) => {
    if (ts.isCallExpression(node) && ts.isIdentifier(node.expression) && REQUESTS.has(node.expression.text)
      && handWritten(node.typeArguments?.[0], path, new Set())) count += 1;
    ts.forEachChild(node, visit);
  };
  if (source) visit(source.file);
  return count;
}

const files = (readdirSync(SRC, { recursive: true, encoding: "utf8" })).filter(name => /\.tsx?$/.test(name) && !/\.test\.|\.d\.ts$|^generated|^test[\\/]/.test(name));

it("types every new server answer from the generated API, and only ever shrinks the list of old ones", () => {
  const allowed = baseline as Record<string, number>;
  const found = Object.fromEntries(files.map(name => [relative(SRC, join(SRC, name)).replaceAll("\\", "/"), handTypedCalls(join(SRC, name))] as const)
    .filter(([, count]) => count > 0));
  if (process.env.WIRE_TYPES_REPORT) process.stdout.write(`WIRE_TYPES ${JSON.stringify(found)}\n`);
  const grown = Object.entries(found).filter(([name, count]) => count > (allowed[name] ?? 0)).map(([name, count]) =>
    `${name}: ${count} hand-typed calls, ${allowed[name] ?? 0} allowed. Use the type in src/generated/api.ts (Refine<> narrows it).`);
  expect(grown).toEqual([]);
}, 60_000);

it("recognises a hand-written type, a generated one and a narrowed one", () => {
  const path = join(SRC, "features", "finance", "eventPayouts", "types.ts");
  expect(named("Payout", undefined, path, new Set())).toBe(true);
  expect(named("FinanceDashboardData", undefined, path, new Set())).toBe(false);
});
