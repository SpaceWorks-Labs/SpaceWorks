import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { extractMessages, transform } from "@lingui/native-tools";
import ts from "typescript";
import { describe, expect, it } from "vitest";

/** line-web-placeholders (decision 2174, line-web-02-r4 F10): a translator sees `{0}` and cannot tell a name from
 *  a count. Lingui names a placeholder only when the message interpolates a plain identifier, so a member expression
 *  or a call must go in as `ph({ name: value })` (or a well-named local const). Zero is the target, not a baseline.
 *  JSX tag placeholders (`<0>…</0>`) and the plural `#` are not arguments and stay allowed. */
const LOCALES = join(__dirname, "..", "locales");
/** An ICU argument whose name is only digits: `{0}` or the value of `{0, plural, …}`. */
const POSITIONAL = /\{\s*\d+\s*[,}]/;

/** line-web-placeholders-r2 F2, F3: the catalogue is refreshed by hand, so the source is checked too, with the native
 *  extractor and transform that `vite.config.ts` uses. Both together take well under a minute for all of `src/`. */
const SRC = join(__dirname, "..");
const MACRO_MODULE = /@lingui\/(?:core|react)\/macro/;
/** Names of the call that made the value; they tell a translator nothing about it. */
const EMPTY_NAMES = new Set(["ceil", "data", "finite", "floor", "minorMoney", "now", "num", "round", "show", "stringify", "sum"]);
/** A trailing digit means "the second one of these" unless the digit belongs to the word. */
const DIGIT_NAMES = new Set(["sha256"]);

function sources(directory: string, out: string[] = []): string[] {
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const full = join(directory, entry.name);
    if (entry.isDirectory()) { if (!/^(generated|locales|test|__tests__|__conditions__|node_modules)$/.test(entry.name)) sources(full, out); }
    else if (/\.tsx?$/.test(entry.name) && !/\.(test|spec)\.tsx?$|\.d\.ts$/.test(entry.name)) out.push(full);
  }
  return out;
}

/** What is wrong with one message as the translator will see it. `values` maps each placeholder to its source text. */
function messageProblems(message: string, values: Record<string, string>): string[] {
  const problems: string[] = [];
  if (POSITIONAL.test(message)) problems.push("positional");
  for (const name of new Set([...message.matchAll(/\{\s*([A-Za-z_]\w*)\s*[,}]/g)].map(match => match[1]))) {
    if (EMPTY_NAMES.has(name) || (/[A-Za-z]\d+$/.test(name) && !DIGIT_NAMES.has(name))) problems.push(`name says nothing: ${name}`);
    // Basis points and bytes are never shown; the value was converted, so the name states the wrong unit.
    if (/Bps$/.test(name) || (/(?:^bytes|Bytes)$/.test(name) && new RegExp(`\\{${name}\\}\\s*(?:[KMGT]i?B|%)`).test(message))) problems.push(`wrong unit: ${name}`);
  }
  for (const [name, value] of Object.entries(values)) if (/^(["'`])\s*\1$/.test(value)) problems.push(`white space as a value: ${name}`);
  return problems;
}

/** Names a scope declares itself (a parameter or a local), which hide an imported macro of the same name. */
function declares(scope: ts.Node, name: string): boolean {
  const binds = (binding: ts.BindingName): boolean => ts.isIdentifier(binding) ? binding.text === name
    : binding.elements.some(element => !ts.isOmittedExpression(element) && binds(element.name));
  const listed = (list: ts.VariableDeclarationList) => list.declarations.some(declaration => binds(declaration.name));
  if (ts.isFunctionLike(scope)) return scope.parameters.some(parameter => binds(parameter.name));
  if (ts.isBlock(scope)) return scope.statements.some(statement => ts.isVariableStatement(statement) ? listed(statement.declarationList)
    : ts.isFunctionDeclaration(statement) && statement.name?.text === name);
  if (ts.isForStatement(scope) || ts.isForOfStatement(scope) || ts.isForInStatement(scope)) {
    return Boolean(scope.initializer && ts.isVariableDeclarationList(scope.initializer) && listed(scope.initializer));
  }
  return ts.isCatchClause(scope) && Boolean(scope.variableDeclaration && binds(scope.variableDeclaration.name));
}

const parse = (file: string, code: string) =>
  ts.createSourceFile(file, code, ts.ScriptTarget.Latest, true, file.endsWith(".tsx") ? ts.ScriptKind.TSX : ts.ScriptKind.TS);

/** True where an identifier reads the imported macro: not a key or property of that name, nor a local that hides it. */
function readsImport(node: ts.Identifier): boolean {
  const { parent } = node;
  if ((ts.isPropertyAccessExpression(parent) && parent.name === node) || (ts.isPropertyAssignment(parent) && parent.name === node)
    || ts.isJsxAttribute(parent) || ts.isPropertySignature(parent) || (ts.isBindingElement(parent) && parent.propertyName === node)) return false;
  let scope: ts.Node | undefined = parent;
  while (scope && !declares(scope, node.text)) scope = scope.parent;
  return !scope;
}

/** line-web-placeholders-r3 F1: the transform compiles only a macro that a file imports by its own name and uses on
 *  the spot. Every other form loses the import and crashes on screen, so only that form is allowed. */
function macroForms(file: string, code: string): { problems: string[]; macros: Set<string> } {
  const source = parse(file, code);
  const problems: string[] = [];
  const add = (node: ts.Node, problem: string) =>
    problems.push(`${file}:${source.getLineAndCharacterOfPosition(node.getStart(source)).line + 1}: ${problem}`);
  const macros = new Set<string>();
  const visit = (node: ts.Node) => {
    if (ts.isStringLiteralLike(node) && /^@lingui\/(?:core|react)\/macro$/.test(node.text)) {
      const bindings = ts.isImportDeclaration(node.parent) ? node.parent.importClause?.namedBindings : undefined;
      if (!bindings || !ts.isNamedImports(bindings)) add(node, "macros must be imported by name");
      else for (const element of bindings.elements) {
        if (element.propertyName) add(element, `macro renamed: ${element.propertyName.text}`);
        macros.add(element.name.text);
      }
    }
    if (ts.isImportDeclaration(node)) { visit(node.moduleSpecifier); return; }
    if (ts.isIdentifier(node) && macros.has(node.text)) {
      const { parent } = node;
      const used = (ts.isTaggedTemplateExpression(parent) && parent.tag === node) || (ts.isCallExpression(parent) && parent.expression === node)
        || ((ts.isJsxOpeningLikeElement(parent) || ts.isJsxClosingElement(parent)) && parent.tagName === node);
      if (!used && readsImport(node)) add(node, `macro used as a value: ${node.text}`);
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
  return { problems, macros };
}

/** line-web-placeholders-r4 F1: a macro the transform did not compile (its forms in a variable, an optional call, a
 *  `ph()` in brackets or behind a condition) stays in the output without its import and crashes on screen. */
function uncompiledMacros(file: string, compiled: string, macros: Set<string>): string[] {
  // Most compiled files no longer hold any of the names, so they are not parsed.
  if (![...macros].some(name => new RegExp(`(?<![\\w$.])${name}(?![\\w$])`).test(compiled))) return [];
  const left = new Set<string>();
  const bound = new Set<string>();
  const visit = (node: ts.Node) => {
    // The transform imports the runtime component or hook itself, sometimes under the macro's name.
    if (ts.isImportDeclaration(node)) {
      const bindings = node.importClause?.namedBindings;
      if (bindings && ts.isNamedImports(bindings)) for (const element of bindings.elements) bound.add(element.name.text);
      return;
    }
    if (ts.isIdentifier(node) && macros.has(node.text) && readsImport(node)) left.add(node.text);
    ts.forEachChild(node, visit);
  };
  visit(parse(file, compiled));
  return [...left].filter(name => !bound.has(name)).map(name => `${file}: macro left in the compiled file: ${name}`);
}

async function sourceProblems(file: string, code: string): Promise<string[]> {
  const [{ messages }, output] = await Promise.all([
    // The generated binding types `options` as a Buffer; the wrapper takes the same plain object as `transform`.
    (extractMessages as (code: string, file: string, options: object) => Promise<{ messages: { message?: string; placeholders: Record<string, string>; origin?: { line: number } }[] }>)(code, file, {}),
    transform(code, file, { macro: { descriptorFields: "message" }, sourceMaps: false }),
  ]);
  const problems = messages.flatMap(({ message = "", placeholders, origin }) =>
    messageProblems(message, placeholders).map(problem => `${file}:${origin?.line}: ${problem}`));
  const forms = macroForms(file, code);
  problems.push(...forms.problems, ...uncompiledMacros(file, output.code, forms.macros));
  return problems;
}

/** Each entry's msgid and msgstr, with wrapped continuation lines joined. */
function poEntries(po: string): { msgid: string; msgstr: string }[] {
  const lines = po.split(/\r?\n/);
  const entries: { msgid: string; msgstr: string }[] = [];
  const read = (index: number, prefix: string): [string, number] => {
    let value = lines[index].slice(prefix.length + 2, -1);
    let last = index;
    while (lines[last + 1]?.startsWith("\"")) { last += 1; value += lines[last].slice(1, -1); }
    return [value, last];
  };
  for (let index = 0; index < lines.length; index += 1) {
    if (!lines[index].startsWith("msgid \"")) continue;
    const [msgid, idEnd] = read(index, "msgid");
    const [msgstr, strEnd] = lines[idEnd + 1]?.startsWith("msgstr \"") ? read(idEnd + 1, "msgstr") : ["", idEnd];
    if (msgid) entries.push({ msgid, msgstr });
    index = strEnd;
  }
  return entries;
}

const positionalMsgids = (po: string) => poEntries(po).filter(({ msgid }) => POSITIONAL.test(msgid)).map(({ msgid }) => msgid);
const positionalMsgstrs = (po: string) => poEntries(po).filter(({ msgstr }) => POSITIONAL.test(msgstr)).map(({ msgid }) => msgid);

describe("Lingui catalogue carries no positional placeholders (line-web-placeholders)", () => {
  it("flags {0} and {0, plural, …} and passes names, # and tag placeholders", () => {
    const po = [
      "msgid \"Loading {0}…\"", "msgstr \"Loading {0}…\"", "",
      "msgid \"{0, plural, one {# hour} other {# hours}}\"", "msgstr \"\"", "",
      "msgid \"Loading {reportTitle}…\"", "msgstr \"Loading {reportTitle}…\"", "",
      "msgid \"{hours, plural, one {# hour} other {# hours}}\"", "msgstr \"\"", "",
      "msgid \"Read the <0>guide</0> for {name}\"", "msgstr \"\"", "",
      "msgid \"\"", "\"Wrapped {1}\\n\"", "\"line\"", "msgstr \"\"",
    ].join("\n");
    expect(positionalMsgids(po)).toEqual(["Loading {0}…", "{0, plural, one {# hour} other {# hours}}", "Wrapped {1}\\nline"]);
  });

  it("locales/en/messages.po has no msgid with a positional placeholder", () => {
    expect(positionalMsgids(readFileSync(join(LOCALES, "en", "messages.po"), "utf8"))).toEqual([]);
  });

  it.each(readdirSync(LOCALES, { withFileTypes: true }).filter(entry => entry.isDirectory()).map(entry => entry.name))(
    "locales/%s/messages.po has no message text (msgstr, which carries an explicit-id source) with a positional placeholder", locale => {
      expect(positionalMsgstrs(readFileSync(join(LOCALES, locale, "messages.po"), "utf8"))).toEqual([]);
    },
  );
});

describe("message sources carry named, truthful placeholders (line-web-placeholders-r2 F2, F3, F5)", () => {
  it("catches each way a placeholder goes wrong, in every macro", async () => {
    const sample = [
      "import { msg, ph, plural, t } from \"@lingui/core/macro\";",
      "import { Plural, Trans } from \"@lingui/react/macro\";",
      "export const all = () => [",
      "  t`a ${row.x}`,",
      "  msg`b ${row.x}`,",
      "  plural(row.x, { one: \"# c\", other: \"# cs\" }),",
      "  t({ id: \"d\", message: `d ${row.x}` }),",
      "  <Trans>e <b>{row.x}</b></Trans>,",
      "  <Plural value={row.x} one=\"# f\" other=\"# fs\" />,",
      "  t`g ${ph({ floor: row.x })}`,",
      "  t`h ${ph({ money2: row.x })}`,",
      "  t`i ${ph({ maxBytes: row.x })} MB`,",
      "  t`j ${ph({ taxBps: row.x })}`,",
      "  t`k${ph({ space: \" \" })}`,",
      "  t`fine ${ph({ megabytes: row.x })} MB ${name} ${ph({ sha256: row.x })}`,",
      "];",
    ].join("\n");
    expect(await sourceProblems("sample.tsx", sample)).toEqual([
      "sample.tsx:4: positional", "sample.tsx:5: positional", "sample.tsx:6: positional", "sample.tsx:7: positional",
      "sample.tsx:8: positional", "sample.tsx:9: positional", "sample.tsx:10: name says nothing: floor",
      "sample.tsx:11: name says nothing: money2", "sample.tsx:12: wrong unit: maxBytes", "sample.tsx:13: wrong unit: taxBps",
      "sample.tsx:14: white space as a value: space",
    ]);
  });

  it.each(["(ph({ count: row.x }))", "row.y ? ph({ count: row.x }) : 0"])("catches a ph() the transform cannot see: %s", async value => {
    expect(await sourceProblems("sample.ts", `import { ph, t } from "@lingui/core/macro";\nexport const a = () => t\`a \${${value}}\`;`))
      .toEqual(["sample.ts:2: positional", "sample.ts: macro left in the compiled file: ph"]);
  });

  it.each([
    ["plural with its forms in a variable", "plural", "(x: number, forms: Forms) => plural(x, forms)"],
    ["select with its forms in a variable", "select", "(x: string, forms: Forms) => select(x, forms)"],
    ["an optional plural call", "plural", "(x: number) => plural?.(x, { one: \"#\", other: \"#\" })"],
    ["an optional ph call", "ph", "(x: number) => { const v = ph?.({ n: x }); return v; }"],
  ])("catches %s", async (_form, name, body) => {
    expect(await sourceProblems("sample.ts", `import { ${name} } from "@lingui/core/macro";\nexport const a = ${body};`))
      .toEqual([`sample.ts: macro left in the compiled file: ${name}`]);
  });

  it.each([
    ["a renamed macro", "import { ph as named, t } from \"@lingui/core/macro\";\nconst count = named({ n: x });\nexport const a = t`a ${count}`;", ["1: macro renamed: ph"]],
    ["a namespace import", "import * as m from \"@lingui/core/macro\";\nexport const a = m.t`a ${x.y}`;", ["1: macros must be imported by name"]],
    ["a re-export", "export { ph, t } from \"@lingui/core/macro\";", ["1: macros must be imported by name"]],
    ["a re-export of everything", "export * from \"@lingui/react/macro\";", ["1: macros must be imported by name"]],
    ["an import that is exported again", "import { t } from \"@lingui/core/macro\";\nexport { t };", ["2: macro used as a value: t"]],
    ["a dynamic import", "export const load = () => import(\"@lingui/core/macro\");", ["1: macros must be imported by name"]],
    ["a macro handed to a function", "import { plural } from \"@lingui/core/macro\";\nexport const a = xs.map(plural);", ["2: macro used as a value: plural"]],
    ["a macro under another name", "import { plural } from \"@lingui/core/macro\";\nexport const p = plural;", ["2: macro used as a value: plural"]],
  ])("refuses %s", (_form, code, expected) => {
    expect(macroForms("sample.ts", code).problems).toEqual(expected.map(problem => `sample.ts:${problem}`));
  });

  it("allows a local that hides a macro's name, and a property of that name", () => {
    expect(macroForms("sample.ts", [
      "import { select, t } from \"@lingui/core/macro\";",
      "export const a = (rows: Row[]) => rows.map(t => [t, t.id]);",
      "export const b = (row: Row) => { const select = row.select; return { t: t`Hello`, select }; };",
    ].join("\n")).problems).toEqual([]);
  });

  it("every message in src passes", async () => {
    const problems: string[] = [];
    for (const file of sources(SRC)) {
      const code = readFileSync(file, "utf8");
      if (MACRO_MODULE.test(code)) problems.push(...await sourceProblems(relative(SRC, file).split("\\").join("/"), code));
    }
    expect(problems).toEqual([]);
  }, 60_000);
});
