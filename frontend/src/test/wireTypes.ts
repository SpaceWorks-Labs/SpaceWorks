import { readdirSync, readFileSync } from "node:fs";
import { dirname, join, relative, resolve } from "node:path";
import ts from "typescript";

// The engine of `wireTypes.guard.test.ts`: which server answers still have a type somebody wrote by hand.

/** The functions that send a request. A function that passes its own type parameter to one of them is found, not listed. */
export const REQUESTS: readonly string[] = ["staffRequest", "memberRequest", "useStaffGet", "tenantPublicRequest", "usePaginatedQuery", "giverRequest",
  "stationRequest", "mfaRequest", "usePrivateRequest", "tenantMemberRequest", "publicAnonymousRequest", "publicV1Request",
  "operatorRequest", "apiGet", "payLinkRequest", "screenRequest", "fetchJson", "useStaffQuery", "useProgrammeQuery"];
/** Types without fields of their own that matter here: only what they hold is checked. */
const WRAPPERS = new Set(["Array", "ReadonlyArray", "Promise", "Awaited", "Partial", "Required", "Readonly", "Pick", "Omit", "Extract", "Exclude",
  "NonNullable", "Record", "Paginated", "Refine"]);
type Generic = ts.SignatureDeclaration & { typeParameters: ts.NodeArray<ts.TypeParameterDeclaration> };
/** Where the answer's type goes: the places of the type parameters, and the declaration when it is known. */
type Target = { places: ReadonlySet<number>; target?: ts.Node; path?: string; byName?: boolean };
const FIRST: ReadonlySet<number> = new Set([0]);
type Source = {
  file: ts.SourceFile; types: Map<string, ts.Node>; functions: Map<string, ts.Node>; calls: ts.CallExpression[];
  /** `const request = staff ? staffRequest : memberRequest` */
  aliases: Map<string, ts.Expression>;
  /** `from` is null for a package or a file that is not there: what comes from it is not proven. */
  imports: Map<string, { from: string | null; name: string }>; stars: (string | null)[];
};
export type Baseline = { calls: Record<string, number>; fields: Record<string, number> };

const nameOf = (node: ts.Node): string => {
  const holder = ts.isArrowFunction(node) || ts.isFunctionExpression(node) ? node.parent : node;
  const name = (holder as { name?: ts.Node }).name;
  return name && ts.isIdentifier(name) ? name.text : "";
};
const isGeneric = (node: ts.Node): node is Generic => ts.isFunctionLike(node) && Boolean(node.typeParameters?.length);

export class WireTypes {
  readonly requests: Set<string>;
  readonly generated: string;
  private readonly sources = new Map<string, Source | null>();
  /** `path:name` of every wrapper found and the names of those reached through an object (`commands.send<T>`), each with
   *  the places of the type parameters that hold the answer. */
  private readonly wrappers = new Map<string, Set<number>>();
  private readonly methods = new Map<string, Set<number>>();
  /** The members of hand-written types that a server answer is read with, per file. */
  readonly members = new Map<string, Set<ts.Node>>();

  constructor(readonly root: string, requests: readonly string[] = REQUESTS) {
    this.requests = new Set(requests);
    this.generated = join(root, "generated", "api.ts");
  }

  files(): string[] {
    return readdirSync(this.root, { recursive: true, encoding: "utf8" })
      .filter(name => /\.tsx?$/.test(name) && !/\.test\.|\.d\.ts$|^generated|^test[\\/]/.test(name)).map(name => join(this.root, name));
  }

  /** Read a file, or take its text as given (the guard's own cases). */
  load(path: string, text?: string): Source | null {
    const known = this.sources.get(path);
    if (known !== undefined) return known;
    const file = ts.createSourceFile(path, text ?? readFileSync(path, "utf8"), ts.ScriptTarget.Latest, true, path.endsWith("x") ? ts.ScriptKind.TSX : ts.ScriptKind.TS);
    const source: Source = { file, types: new Map(), functions: new Map(), calls: [], aliases: new Map(), imports: new Map(), stars: [] };
    this.sources.set(path, source);
    for (const node of file.statements) {
      if (ts.isTypeAliasDeclaration(node) || ts.isInterfaceDeclaration(node) || ts.isEnumDeclaration(node)) source.types.set(node.name.text, node);
      if (ts.isClassDeclaration(node) && node.name) source.types.set(node.name.text, node);
      if (!(ts.isImportDeclaration(node) || ts.isExportDeclaration(node)) || !node.moduleSpecifier || !ts.isStringLiteral(node.moduleSpecifier)) continue;
      const from = this.modulePath(path, node.moduleSpecifier.text);
      const names = ts.isImportDeclaration(node) ? node.importClause?.namedBindings : node.exportClause;
      if (ts.isImportDeclaration(node) && node.importClause?.name) source.imports.set(node.importClause.name.text, { from, name: "default" });
      if (ts.isExportDeclaration(node) && !names) source.stars.push(from);
      else if (names && (ts.isNamespaceImport(names) || ts.isNamespaceExport(names))) source.imports.set(names.name.text, { from, name: "*" });
      else if (names) for (const item of names.elements) source.imports.set(item.name.text, { from, name: (item.propertyName ?? item.name).text });
    }
    if (path === this.generated) return source;
    const visit = (node: ts.Node) => {
      if (ts.isCallExpression(node)) source.calls.push(node);
      if (ts.isFunctionLike(node) && nameOf(node)) source.functions.set(nameOf(node), node);
      if (ts.isVariableDeclaration(node) && ts.isIdentifier(node.name) && node.initializer
        && (ts.isIdentifier(node.initializer) || ts.isConditionalExpression(node.initializer))) source.aliases.set(node.name.text, node.initializer);
      ts.forEachChild(node, visit);
    };
    visit(file);
    return source;
  }

  private modulePath(from: string, specifier: string): string | null {
    if (!specifier.startsWith(".")) return null;
    const base = resolve(dirname(from), specifier);
    return [`${base}.ts`, `${base}.tsx`, join(base, "index.ts"), join(base, "index.tsx")].find(path => this.sources.has(path) || ts.sys.fileExists(path)) ?? null;
  }

  /** The file and name where something imported or re-exported is declared; null when it cannot be followed. */
  private declared(path: string, name: string, kind: "types" | "functions", seen = new Set<string>()): { path: string; name: string } | null {
    const key = `${path}:${name}`;
    if (seen.has(key)) return null;
    seen.add(key);
    if (path === this.generated) return { path, name };
    const source = this.load(path);
    if (!source) return null;
    if (source[kind].has(name)) return { path, name };
    const imported = source.imports.get(name);
    if (imported) return imported.from && imported.name !== "*" ? this.declared(imported.from, imported.name, kind, seen) : null;
    for (const star of source.stars) {
      const found = star && this.declared(star, name, kind, seen);
      if (found) return found;
    }
    return null;
  }

  /** True when the type names fields that nobody checked against the server's schema. Those fields are noted. */
  handWritten(node: ts.Node | undefined, path: string, seen = new Set<string>()): boolean {
    if (!node) return false;
    const any = (nodes: readonly (ts.Node | undefined)[]) => nodes.map(item => this.handWritten(item, path, seen)).some(Boolean);
    if (ts.isTypeLiteralNode(node) || ts.isInterfaceDeclaration(node) || ts.isClassDeclaration(node)) {
      const members = this.members.get(path) ?? new Set<ts.Node>();
      this.members.set(path, members);
      node.members.forEach(member => members.add(member));
      any(node.members.map(member => (member as ts.PropertySignature).type));
      const parents = ts.isTypeLiteralNode(node) ? [] : (node.heritageClauses ?? []).flatMap(clause => clause.types);
      return parents.map(type => this.named(type.expression.getText(), type.typeArguments, path, seen)).some(Boolean) || node.members.length > 0;
    }
    if (ts.isTypeAliasDeclaration(node) || ts.isParenthesizedTypeNode(node) || ts.isTypeOperatorNode(node)) return any([node.type]);
    if (ts.isTypeReferenceNode(node)) return this.named(node.typeName.getText(), node.typeArguments, path, seen);
    if (ts.isImportTypeNode(node)) return !(ts.isLiteralTypeNode(node.argument) && ts.isStringLiteral(node.argument.literal)
      && this.modulePath(path, node.argument.literal.text) === this.generated);
    if (node.kind === ts.SyntaxKind.AnyKeyword) return true;
    if (ts.isIndexedAccessTypeNode(node)) return any([node.objectType]);
    if (ts.isUnionTypeNode(node) || ts.isIntersectionTypeNode(node)) return any(node.types);
    if (ts.isTupleTypeNode(node)) return any(node.elements);
    if (ts.isArrayTypeNode(node)) return any([node.elementType]);
    return false;
  }

  private named(name: string, args: readonly ts.Node[] | undefined, path: string, seen: Set<string>): boolean {
    // `Refine` itself checks its second argument against the generated type.
    const held = (WRAPPERS.has(name) && name === "Refine" ? args?.slice(0, 1) : args) ?? [];
    const inside = held.map(arg => this.handWritten(arg, path, seen)).some(Boolean);
    if (WRAPPERS.has(name) || path === this.generated) return inside;
    const source = this.load(path);
    const [space, member] = name.split(".");
    const imported = source?.imports.get(space);
    // A type parameter or a platform type (Blob) is not an answer's shape.
    if (!imported && !source?.types.has(name)) return inside;
    const found = !imported || source?.types.has(name) ? { path, name }
      : imported.from ? this.declared(imported.from, imported.name === "*" ? member ?? "" : imported.name, "types") : null;
    if (!found) return true; // An import that cannot be followed is not proven.
    if (found.path === this.generated) return inside;
    const key = `${found.path}:${found.name}`;
    if (seen.has(key)) return inside;
    seen.add(key);
    return this.handWritten(this.load(found.path)?.types.get(found.name), found.path, seen) || inside;
  }

  /** What a call sends its request with, or null when it sends none. */
  private request(callee: ts.Expression, path: string, depth = 0): Target | null {
    if (depth > 8) return null;
    if (ts.isParenthesizedExpression(callee)) return this.request(callee.expression, path, depth + 1);
    if (ts.isConditionalExpression(callee)) return this.request(callee.whenTrue, path, depth + 1) ?? this.request(callee.whenFalse, path, depth + 1);
    if (ts.isPropertyAccessExpression(callee)) return this.method(callee.name.text);
    if (!ts.isIdentifier(callee)) return null;
    const name = callee.text;
    const source = this.load(path)!;
    const at = source.functions.has(name) || source.imports.has(name) ? this.declared(path, name, "functions") : null;
    const target = at ? this.load(at.path)?.functions.get(at.name) : undefined;
    if (this.requests.has(name) || at && this.requests.has(at.name)) return { target, path: at?.path, places: FIRST };
    const places = at && this.wrappers.get(`${at.path}:${at.name}`);
    if (places) return { target, path: at.path, places };
    const alias = source.functions.has(name) || source.imports.has(name) ? undefined : source.aliases.get(name);
    if (alias) return this.request(alias, path, depth + 1);
    // `const { send } = useCommands()` is known by its name only.
    return source.functions.has(name) || source.imports.has(name) ? null : this.method(name);
  }

  private method(name: string): Target | null {
    const places = this.methods.get(name);
    return places ? { places, byName: true } : null;
  }

  /** The types a call's answer is given: its type argument, a cast, and the annotation of the variable or function it ends in. */
  private answerTypes(call: ts.CallExpression, places: ReadonlySet<number>): { types: ts.Node[]; used: boolean } {
    const types: ts.Node[] = (call.typeArguments ?? []).filter((_, place) => places.has(place));
    for (let node: ts.Node = call; ; node = node.parent) {
      const parent = node.parent;
      if (ts.isAsExpression(parent) || ts.isTypeAssertionExpression(parent) || ts.isSatisfiesExpression(parent)) types.push(parent.type);
      else if (ts.isParenthesizedExpression(parent) || ts.isAwaitExpression(parent) || ts.isNonNullExpression(parent)) continue;
      else {
        if (ts.isExpressionStatement(parent) || ts.isVoidExpression(parent)) return { types, used: false };
        const owner = ts.isReturnStatement(parent) ? ts.findAncestor(parent, ts.isFunctionLike) : parent;
        if (owner && (ts.isVariableDeclaration(owner) || ts.isFunctionLike(owner)) && owner.type) types.push(owner.type);
        return { types, used: true };
      }
    }
  }

  /** A function whose own type parameter ends up as the type of a request's answer is a request function too. */
  private findWrappers(paths: readonly string[]) {
    const size = () => [...this.wrappers.values(), ...this.methods.values()].reduce((sum, places) => sum + places.size, 0);
    const note = (known: Map<string, Set<number>>, key: string, places: number[]) => known.set(key, new Set([...known.get(key) ?? [], ...places]));
    for (let before = -1; before !== size();) {
      before = size();
      for (const path of paths) for (const call of this.load(path)?.calls ?? []) {
        const request = this.request(call.expression, path);
        if (!request) continue;
        const words = new Set(this.answerTypes(call, request.places).types.flatMap(type => type.getText().match(/\w+/g) ?? []));
        for (let node: ts.Node = call; node; node = node.parent) {
          if (!isGeneric(node) || !nameOf(node)) continue;
          const places = node.typeParameters.flatMap((parameter, place) => words.has(parameter.name.text) ? [place] : []);
          if (!places.length) continue;
          const member = ts.isMethodDeclaration(node) || ts.isPropertyAssignment(node.parent) || ts.isPropertyDeclaration(node.parent);
          if (member) note(this.methods, nameOf(node), places);
          else note(this.wrappers, `${path}:${nameOf(node)}`, places);
        }
      }
    }
  }

  /** The hand-typed calls of each file, and the hand-written fields behind them where they are declared. */
  scan(paths: readonly string[] = this.files()): Baseline {
    this.findWrappers(paths);
    const key = (path: string) => relative(this.root, path).replaceAll("\\", "/");
    const sorted = (counts: [string, number][]) => Object.fromEntries(counts.filter(([, count]) => count > 0).sort(([a], [b]) => a < b ? -1 : 1));
    const calls = paths.map((path): [string, number] => [key(path), (this.load(path)?.calls ?? []).filter(call => {
      const request = this.request(call.expression, path);
      if (!request) return false;
      const { types, used } = this.answerTypes(call, request.places);
      if (types.length) return types.map(type => this.handWritten(type, path)).some(Boolean);
      if (!used || request.byName) return false;
      const { target } = request;
      if (!target) return true;
      if (!isGeneric(target)) return false;
      const answers = target.typeParameters.filter((_, place) => request.places.has(place));
      const defaults = answers.flatMap(parameter => parameter.default ? [parameter.default] : []);
      if (defaults.length === answers.length) return defaults.map(type => this.handWritten(type, request.path!)).some(Boolean);
      // Without any type the answer takes the shape its reader expects, unless an argument decides it.
      return !target.parameters.some(parameter => answers.some(type => new RegExp(`\\b${type.name.text}\\b`).test(parameter.type?.getText() ?? "")));
    }).length]);
    return { calls: sorted(calls), fields: sorted([...this.members].map(([path, members]) => [key(path), members.size])) };
  }
}

/** Every difference from the baseline, in words. Fewer is a difference too, so an improvement lowers the baseline and a
 *  request function that was renamed cannot count zero unseen. */
export function differences(found: Baseline, allowed: Baseline): string[] {
  return (["calls", "fields"] as const).flatMap(kind => [...new Set([...Object.keys(found[kind]), ...Object.keys(allowed[kind])])].sort().flatMap(name => {
    const [now, before] = [found[kind][name] ?? 0, allowed[kind][name] ?? 0];
    const what = kind === "calls" ? "hand-typed calls" : "hand-written fields of server answers";
    if (now > before) return [`${name}: ${now} ${what}, ${before} allowed. Use the type in src/generated/api.ts (Refine<> narrows it).`];
    return now < before ? [`${name}: ${now} ${what}, the baseline still says ${before}. Lower it to ${now}, unless a request function was renamed.`] : [];
  }));
}
