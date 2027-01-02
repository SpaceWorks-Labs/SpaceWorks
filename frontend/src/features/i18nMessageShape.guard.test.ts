import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import ts from "typescript";
import { describe, expect, it } from "vitest";

/** line-web-02-r2 F7 (P1-F12, P2-F21, P6-F10): the shape of each Lingui message, beside the unmarked-literal guard
 *  (`scripts/check-i18n-literals.mjs`), which only proves copy is marked. A translator gets one whole sentence per
 *  message: no `t` built from another `t`, no case change or list join done in English inside a placeholder, no
 *  fragment that starts or ends with a space to be glued to a neighbour. Module-level `t` is not a defect (2092). */
const FEATURES = __dirname;
const DIRECTORIES = ["bookings", "cards", "cardEraser", "community", "deployment", "discover", "docs", "donations", "events", "finance"];
/** Every placeholder is a plain name or a `ph({ name: value })`, so the catalogue carries `{name}`, never `{0}`
 *  (line-web-02-r3 F19: the rule covers every file in DIRECTORIES, not a list of eight). */
const MACROS = new Set(["plural", "select", "selectOrdinal", "ph"]);

type Finding = { file: string; line: number; rule: string };

function sources(directory: string, out: string[] = []): string[] {
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const full = join(directory, entry.name);
    if (entry.isDirectory()) { if (!/^(__tests__|__conditions__)$/.test(entry.name)) sources(full, out); }
    else if (/\.tsx?$/.test(entry.name) && !/\.(test|spec)\.tsx?$|\.d\.ts$/.test(entry.name)) out.push(full);
  }
  return out;
}

const isT = (node: ts.Node) => (ts.isTaggedTemplateExpression(node) && ts.isIdentifier(node.tag) && node.tag.text === "t")
  || (ts.isCallExpression(node) && ts.isIdentifier(node.expression) && node.expression.text === "t");

/** The placeholder's own text operations; arguments handed to a formatter (a currency code) are not message text. */
function placeholderRules(expression: ts.Expression): string[] {
  const rules = new Set<string>();
  const visit = (node: ts.Node, top: boolean) => {
    if (isT(node)) rules.add("nested-t");
    if (ts.isCallExpression(node) && ts.isPropertyAccessExpression(node.expression)) {
      const name = node.expression.name.text;
      if (top && /^to(Lower|Upper|LocaleLower|LocaleUpper)Case$/.test(name)) rules.add("case-change");
      if (top && name === "join") rules.add("list-join");
      visit(node.expression, top);
      node.arguments.forEach(argument => visit(argument, false));
      return;
    }
    if (ts.isCallExpression(node)) { visit(node.expression, top); node.arguments.forEach(argument => visit(argument, false)); return; }
    ts.forEachChild(node, child => visit(child, top));
  };
  visit(expression, true);
  return [...rules];
}

function messageShapeFindings(file: string, text: string, namedOnly = true): Finding[] {
  const kind = file.endsWith(".tsx") ? ts.ScriptKind.TSX : ts.ScriptKind.TS;
  const source = ts.createSourceFile(file, text, ts.ScriptTarget.Latest, true, kind);
  const findings: Finding[] = [];
  const add = (node: ts.Node, rule: string) =>
    findings.push({ file, line: source.getLineAndCharacterOfPosition(node.getStart()).line + 1, rule });
  const visit = (node: ts.Node) => {
    if (ts.isTaggedTemplateExpression(node) && ts.isIdentifier(node.tag) && node.tag.text === "t") {
      const template = node.template;
      const spans = ts.isTemplateExpression(template) ? template.templateSpans : [];
      const head = ts.isTemplateExpression(template) ? template.head.text : template.text;
      const tail = spans.length ? spans[spans.length - 1].literal.text : head;
      if (/^\s/.test(head) || /\s$/.test(tail)) add(node, "edge-space");
      for (const span of spans) {
        placeholderRules(span.expression).forEach(rule => add(node, rule));
        const call = span.expression;
        const macro = ts.isCallExpression(call) && ts.isIdentifier(call.expression) && MACROS.has(call.expression.text);
        if (namedOnly && !ts.isIdentifier(call) && !macro) add(node, "positional");
      }
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
  return findings;
}

describe("Lingui message shape (line-web-02-r2 F7)", () => {
  it("catches each of the patterns it exists for", () => {
    const sample = [
      "const a = t`Posted by ${name || t`someone`}`;",
      "const b = t`Join ${label.toLowerCase()} today`;",
      "const c = t` · review ${until}`;",
      "const d = t`Thanks to ${names.join(\", \")}`;",
      "const e = t`Batch ${batch.id}`;",
      "const ok = t`Total ${formatMoney(amount, code.toLowerCase())}`;",
      "const named = t`Total ${ph({ total: formatMoney(amount, code) })}`;",
    ].join("\n");
    expect(messageShapeFindings("sample.tsx", sample, true).map(({ line, rule }) => `${line}:${rule}`)).toEqual([
      "1:nested-t", "1:positional", "2:case-change", "2:positional", "3:edge-space", "4:list-join", "4:positional", "5:positional", "6:positional",
    ]);
  });

  it.each(DIRECTORIES)("features/%s builds no message from fragments", directory => {
    const findings = sources(join(FEATURES, directory)).flatMap(file => {
      const name = relative(FEATURES, file).split("\\").join("/");
      return messageShapeFindings(name, readFileSync(file, "utf8"));
    });
    expect(findings.map(({ file, line, rule }) => `${file}:${line}: ${rule}`)).toEqual([]);
  });
});
