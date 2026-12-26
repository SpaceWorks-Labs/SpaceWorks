// @vitest-environment node
import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import ts from "typescript";
import { describe, expect, it } from "vitest";

/**
 * screens-02b-r6 F1: by default TanStack Query keeps a change that was made offline and sends it by itself when the
 * connection returns, also after the screen was left. For a machine that means it starts after somebody stopped it.
 * So every call that starts, moves, unlocks or opens something needs `networkMode: "always"`: offline it fails at once.
 *
 * `STARTS` are those routes, `OTHER` the machine and device routes that start nothing. A new route must be put in one.
 */
const STARTS = [
  /\/adapter-bindings\/\{\}\/(?:commands|jobs|aim|jog|indicate|watch)$/, // control, unlock, job, pointer, camera
  /\/adapter-watches\/\{\}\/snapshot$/, /\/member\/adapter-watch\/requests\/\{\}$/, /\/adapter-watch\/\{\}\/talk$/,
  /\/shelf-pointer\/show$/,
  /\/printer-jobs$/, /\/label-commands$/,
  /\/device-printer-bindings(?:\/\{\})?$/, /\/machine-types\/\{\}\/integrations$/, /\/machine-type-integrations\/\{\}$/, // a connected printer fetches its work
  /\/machine-service\/requests\/\{\}\/\{\}$/, /\/machine-service\/batches$/, // "start" is one of the actions
  /\/member\/machines\/\{\}\/(?:sessions\/start|supervised-sessions)$/, /\/makerspaces\/\{\}\/machine-sessions$/, /\/supervised-sessions\/\{\}\/uses$/,
  /\/machines\/\{\}\/(?:set-status|unretire|tagout\{\})$/, // back in use
];
const OTHER = [
  /\/adapter-bindings\/\{\}\/(?:config|poses|log-bundle)$/, /\/adapters\/\{\}\/(?:bindings|webhook|webhook\/rotate|config-versions)$/, // settings and logs
  /\/adapter-credentials$/, /\/adapter-profile$/, /\/adapter-watch\/\{\}\/signal$/, // the picture of a watch that is already open
  /\/shelf-pointer\/(?:clear|coverage)$/, /\/printer-jobs\/\{\}\/apply$/, // a stop, a question, a result
  /\/machine-service\/(?:batches\/\{\}\/complete|requests\/\{\}\/(?:uncollected|reprint|cancel|collect|consumables|files\/\w+))$/, /\/machine-service\/(?:requests|manual)[^/]*$/, // results and the queue
  /\/machine-sessions\/\{\}\/(?:stop|\{\})$/, /\/supervised-sessions\/\{\}\/(?:supervisees|close)$/, /\/supervised-uses\/\{\}\/end$/, // ends
  /\/machines\/\{\}\/retire$/,
];
const MACHINE = /adapter-|\/adapters\/|shelf-pointer|printer-jobs|printer-bindings|\/integrations$|type-integrations|label-commands|machine-sessions|supervised-|\/sessions\/start|machine-service\/(?:batches|requests|manual)|\/machines\/\{\}\/(?:set-status|unretire|retire|tagout)/;

const SRC = join(__dirname, "..");
function sources(directory: string, out: string[] = []): string[] {
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const full = join(directory, entry.name);
    if (entry.isDirectory()) { if (!["node_modules", "generated", "test", "__conditions__", "help-content", "locales"].includes(entry.name)) sources(full, out); }
    else if (/\.tsx?$/.test(entry.name) && !/\.(test|spec|dev)\.tsx?$|\.d\.ts$/.test(entry.name)) out.push(full);
  }
  return out;
}
type Source = { name: string; text: string };
const read = (): Source[] => sources(SRC).map(full => ({ name: relative(SRC, full).split("\\").join("/"), text: readFileSync(full, "utf8") }));

const each = (node: ts.Node, visit: (node: ts.Node) => void) => { visit(node); node.forEachChild(child => each(child, visit)); };
const isFunction = (node: ts.Node | undefined) => node !== undefined && (ts.isArrowFunction(node) || ts.isFunctionExpression(node));
const isMutation = (node: ts.Node): node is ts.CallExpression => ts.isCallExpression(node) && node.expression.getText() === "useMutation";

/** The name of the function a node stands in: `adaptersApi.command`, `startSession`. */
function owner(node: ts.Node): string | undefined {
  for (let at: ts.Node | undefined = node; at; at = at.parent) {
    if (ts.isFunctionDeclaration(at) && at.name) return at.name.text;
    if (ts.isVariableDeclaration(at) && isFunction(at.initializer) && ts.isIdentifier(at.name)) return at.name.text;
    if (ts.isPropertyAssignment(at) && isFunction(at.initializer)) {
      const holder = at.parent.parent;
      if (ts.isVariableDeclaration(holder)) return `${holder.name.getText()}.${at.name.getText()}`;
    }
  }
  return undefined;
}

/** Everything the guard says about a set of files. */
export function inspect(files: Source[]) {
  const trees = files.filter(file => /useMutation|adapter|machine|printer|shelf|supervis|label-commands/i.test(file.text))
    .map(file => ({ name: file.name, tree: ts.createSourceFile(file.name, file.text, ts.ScriptTarget.Latest, true, file.name.endsWith("x") ? ts.ScriptKind.TSX : ts.ScriptKind.TS) }));
  const writes: { file: string; route: string; node: ts.Node }[] = [];
  for (const { name, tree } of trees) {
    const constants = new Map<string, ts.Expression>();
    each(tree, node => { if (ts.isVariableDeclaration(node) && ts.isIdentifier(node.name) && node.initializer) {
      const value = ts.isArrowFunction(node.initializer) ? node.initializer.body : node.initializer;
      if (ts.isStringLiteralLike(value) || ts.isTemplateExpression(value)) constants.set(node.name.text, value);
    } });
    const written = (value: ts.Node, depth = 0): string => {
      if (ts.isStringLiteralLike(value)) return value.text;
      if (ts.isTemplateExpression(value)) return value.head.text + value.templateSpans.map(span => written(span.expression, depth) + span.literal.text).join("");
      const known = constants.get(ts.isCallExpression(value) ? value.expression.getText() : value.getText());
      return known && depth < 3 ? written(known, depth + 1) : "{}";
    };
    each(tree, node => {
      if (!ts.isCallExpression(node) || !node.arguments.length) return;
      const rest = node.arguments.slice(1).map(row => row.getText()).join(" ");
      if (!/["'](?:POST|PUT|PATCH)["']|\bpost\(/.test(rest) && node.expression.getText() !== "post") return;
      const route = written(node.arguments[0]);
      if (route.includes("/") && MACHINE.test(route)) writes.push({ file: name, route, node });
    });
  }
  const starts = (route: string) => STARTS.some(row => row.test(route)) && !OTHER.some(row => row.test(route));
  // A function that sends a start, and every function that calls one: that is how a mutation reaches the route.
  const senders = new Set<string>();
  const add = (file: string, node: ts.Node) => { const name = owner(node); if (!name) return false; const key = name.includes(".") ? name : `${file}#${name}`; if (senders.has(key)) return false; senders.add(key); return true; };
  writes.filter(row => starts(row.route)).forEach(row => add(row.file, row.node));
  const imported = new Map(trees.map(({ name, tree }) => { const names = new Set<string>(); each(tree, node => { if (ts.isImportSpecifier(node)) names.add(node.name.text); }); return [name, names] as const; }));
  const sends = (file: string, node: ts.Node): boolean => {
    if (ts.isPropertyAccessExpression(node)) return senders.has(node.getText());
    if (!ts.isIdentifier(node) || (ts.isPropertyAccessExpression(node.parent) && node.parent.name === node)) return false;
    return senders.has(`${file}#${node.text}`) || (imported.get(file)!.has(node.text) && [...senders].some(key => key.endsWith(`#${node.text}`)));
  };
  for (let more = true; more;) {
    more = false;
    for (const { name, tree } of trees) each(tree, node => { if (ts.isCallExpression(node) && sends(name, node.expression) && add(name, node.parent)) more = true; });
  }
  const mutations: { file: string; line: number; safe: boolean }[] = [];
  for (const { name, tree } of trees) each(tree, node => {
    if (!isMutation(node)) return;
    let starting = writes.some(row => row.file === name && starts(row.route) && row.node.pos >= node.pos && row.node.end <= node.end);
    each(node, part => { if (sends(name, part)) starting = true; });
    if (!starting) return;
    const options = node.arguments[0];
    const mode = options && ts.isObjectLiteralExpression(options) ? options.properties.find(row => row.name?.getText() === "networkMode") : undefined;
    mutations.push({ file: name, line: tree.getLineAndCharacterOfPosition(node.getStart()).line + 1, safe: /["']always["']/.test(mode?.getText() ?? "") });
  });
  return {
    held: mutations.filter(row => !row.safe).map(row => `${row.file}:${row.line}`),
    checked: [...new Set(mutations.map(row => row.file))].sort(),
    unsorted: [...new Set(writes.filter(row => !STARTS.concat(OTHER).some(known => known.test(row.route))).map(row => `${row.file} ${row.route}`))],
  };
}

describe("machine starts", () => {
  it("none is kept while offline and sent later, and every machine route is sorted", () => {
    const found = inspect(read());
    expect(found.unsorted).toEqual([]);
    expect(found.held).toEqual([]);
    // The guard still sees the calls it was written for.
    expect(found.checked).toEqual(expect.arrayContaining([
      "features/machine-jobs/MemberJobWatch.tsx", "features/machine-sessions/UseMachinePage.tsx", "features/safety/api.ts", "features/staff/panels/QrLabelPrinterSend.tsx",
      "features/staff/panels/machine/OverviewTab.tsx", "features/staff/panels/machine/adapters/AdapterControls.tsx", "features/staff/panels/machine/adapters/AdapterJobs.tsx",
      "features/staff/panels/machine/adapters/AdapterWatch.tsx", "features/staff/panels/machine/adapters/AudioControls.tsx", "features/staff/panels/machine/adapters/ShelfCalibrate.tsx",
      "features/staff/panels/machine/adapters/ShelfWalk.tsx", "features/staff/panels/machine/integrations/printerApi.ts", "features/staff/panels/machine/machineJobsApi.ts",
      "features/staff/panels/machine/sessions/SessionsScreen.tsx", "features/staff/panels/machine/useMachineStatus.ts", "features/staff/shelf/ShowOnShelf.tsx",
      "features/staff/shelf/StocktakeShelfGuide.tsx", "features/supervised-sessions/api.ts",
    ]));
  }, 120_000);

  it("finds a start without the option, directly, through a function and through an import, and a new route", () => {
    const api = { name: "api.ts", text: 'const base = (id: string) => `/admin/adapter-bindings/${id}`;\nexport const api = { go: (id: string) => staffRequest(`${base(id)}/commands`, send("POST", {})) };\nexport const heat = (id: string) => staffRequest(`${base(id)}/heat`, { method: "POST" });' };
    const screen = (options: string) => ({ name: "Screen.tsx", text: `import { api } from "./api";\nconst go = () => api.go("b");\nexport function Screen() { useMutation({ ${options}mutationFn: () => go() }); }` });
    expect(inspect([api, screen("")]).held).toEqual(["Screen.tsx:3"]);
    expect(inspect([api, screen('networkMode: "online", ')]).held).toEqual(["Screen.tsx:3"]);
    expect(inspect([api, screen('networkMode: "always", ')]).held).toEqual([]);
    expect(inspect([api]).unsorted).toEqual(["api.ts /admin/adapter-bindings/{}/heat"]);
    expect(inspect([{ name: "Direct.tsx", text: 'useMutation({ mutationFn: () => post(`/member/machines/${id}/sessions/start`, {}) });' }]).held).toEqual(["Direct.tsx:1"]);
  });
});
