// @vitest-environment node
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, sep } from "node:path";
import ts from "typescript";
import { expect, it } from "vitest";

/**
 * aud-a11y F6 (WCAG 2.1.1, axe `scrollable-region-focusable`): a `<div>` that scrolls a `<table>` (its first child)
 * must be reachable by keyboard, through `components/ui/ScrollRegion` or a `tabIndex` on the box or the table. The
 * desktop e2e never overflows these boxes, so axe alone does not catch a new one.
 */
const REVIEWED: Record<string, string> = {
  "features/forms/ExtraQuestionInput.tsx": "A choice grid: every cell is a radio or checkbox, so focus reaches each column.",
};

const hasTabIndex = (element: ts.JsxOpeningElement | ts.JsxSelfClosingElement) => element.attributes.properties
  .some(attribute => ts.isJsxAttribute(attribute) && attribute.name.getText() === "tabIndex");

function unreachable(source: string): number {
  const file = ts.createSourceFile("sample.tsx", source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  let sites = 0;
  const visit = (node: ts.Node): void => {
    if (ts.isJsxElement(node) && node.openingElement.tagName.getText() === "div") {
      const className = node.openingElement.attributes.properties.find(attribute => ts.isJsxAttribute(attribute)
        && attribute.name.getText() === "className");
      const first = node.children.find(child => !(ts.isJsxText(child) && !child.getText().trim()));
      const table = first && ts.isJsxElement(first) ? first.openingElement : first && ts.isJsxSelfClosingElement(first) ? first : null;
      if (className && /\boverflow-(x-)?auto\b/.test(className.getText()) && table && table.tagName.getText() === "table"
        && !hasTabIndex(node.openingElement) && !hasTabIndex(table)) sites += 1;
    }
    ts.forEachChild(node, visit);
  };
  visit(file);
  return sites;
}

function walk(dir: string): string[] {
  return readdirSync(dir).flatMap(name => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return walk(path);
    return name.endsWith(".tsx") && !/\.test\.tsx$/.test(name) ? [path] : [];
  });
}

it("makes every box that scrolls a table reachable by keyboard", () => {
  const root = join(process.cwd(), "src");
  const found = walk(root).flatMap(path => {
    const source = readFileSync(path, "utf8");
    if (!/overflow-(x-)?auto/.test(source) || !source.includes("<table")) return [];
    const file = relative(root, path).split(sep).join("/");
    return unreachable(source) && !REVIEWED[file] ? [file] : [];
  });
  expect(found, "wrap the table in <ScrollRegion label=...> (components/ui/ScrollRegion)").toEqual([]);
});

it.each([
  ["a plain scroll box", `const a = <div className="overflow-x-auto"><table /></div>;`, 1],
  ["a two-way scroll box", `const a = <div className="max-h-96 overflow-auto">\n  <table />\n</div>;`, 1],
  ["a focusable box", `const a = <div className="overflow-x-auto" tabIndex={0}><table /></div>;`, 0],
  ["a focusable table", `const a = <div className="overflow-x-auto"><table tabIndex={0} /></div>;`, 0],
  ["a ScrollRegion", `const a = <ScrollRegion label="x"><table /></ScrollRegion>;`, 0],
])("counts %s", (_name, source, sites) => {
  expect(unreachable(source)).toBe(sites);
});
