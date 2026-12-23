import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import ts from "typescript";
import { describe, expect, it } from "vitest";

/** line-web-01-r2 F4 (P3-F2 class, decision 2083): Lingui reads a message as ICU, so a bare `{{ name }}` or
 *  `{% if %}` in a message's own text is parsed as an argument and breaks or mangles in translation. Template
 *  syntax shown to staff goes in as a named placeholder value (`${ph({ nameToken: "{{ name }}" })}`, as
 *  `RichTextInspector.tsx` does), where the catalogue carries `{nameToken}`. This scans the message sources rather than `locales/en/messages.po`, which stays
 *  stale until the next extraction. */
const SRC = join(__dirname, "..");
const MACROS = new Set(["t", "msg", "defineMessage"]);
const BARE = /\{\{|\{%/;

type Finding = { file: string; line: number };

function sources(directory: string, out: string[] = []): string[] {
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const full = join(directory, entry.name);
    if (entry.isDirectory()) { if (!/^(generated|locales|test|__tests__|node_modules)$/.test(entry.name)) sources(full, out); }
    else if (/\.tsx?$/.test(entry.name) && !/\.(test|spec)\.tsx?$|\.d\.ts$|\.stories\./.test(entry.name)) out.push(full);
  }
  return out;
}

/** The literal text of each message: a macro's template parts (never its placeholders) or its `message` string. */
function bareBraceFindings(file: string, text: string): Finding[] {
  if (!BARE.test(text)) return [];
  const kind = file.endsWith(".tsx") ? ts.ScriptKind.TSX : ts.ScriptKind.TS;
  const source = ts.createSourceFile(file, text, ts.ScriptTarget.Latest, true, kind);
  const findings: Finding[] = [];
  const check = (node: ts.Node, parts: string[]) => {
    if (parts.some(part => BARE.test(part))) findings.push({ file, line: source.getLineAndCharacterOfPosition(node.getStart()).line + 1 });
  };
  const visit = (node: ts.Node) => {
    if (ts.isTaggedTemplateExpression(node) && ts.isIdentifier(node.tag) && MACROS.has(node.tag.text)) {
      const template = node.template;
      check(node, ts.isTemplateExpression(template)
        ? [template.head.text, ...template.templateSpans.map(span => span.literal.text)] : [template.text]);
    }
    if (ts.isCallExpression(node) && ts.isIdentifier(node.expression) && MACROS.has(node.expression.text)) {
      const [descriptor] = node.arguments;
      if (descriptor && ts.isObjectLiteralExpression(descriptor)) {
        descriptor.properties.forEach(property => {
          if (ts.isPropertyAssignment(property) && ts.isIdentifier(property.name) && property.name.text === "message"
            && ts.isStringLiteralLike(property.initializer)) check(property, [property.initializer.text]);
        });
      }
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
  return findings;
}

describe("Lingui messages carry no bare template braces (line-web-01-r2 F4)", () => {
  it("catches a bare brace and passes a placeholder value", () => {
    const sample = [
      "const a = t`Use {{ name }} here.`;",
      "const b = t`Use ${\"{{ name }}\"} here.`;",
      "const c = msg({ message: \"Tags: {% if %}\" });",
      "const d = t`Plain ${count} words.`;",
    ].join("\n");
    expect(bareBraceFindings("sample.ts", sample).map(({ line }) => line)).toEqual([1, 3]);
  });

  it("no message source in src has a bare {{ or {%", () => {
    const findings = sources(SRC).flatMap(file =>
      bareBraceFindings(relative(SRC, file).split("\\").join("/"), readFileSync(file, "utf8")));
    expect(findings.map(({ file, line }) => `${file}:${line}`)).toEqual([]);
  }, 60_000);
});
