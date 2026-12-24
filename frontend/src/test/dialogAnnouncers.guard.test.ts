// @vitest-environment node
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, sep } from "node:path";
import ts from "typescript";
import { expect, it } from "vitest";

/**
 * aud-a11y-r2 F2 (WCAG 4.1.3): React context crosses a portal, so a status inside a hand-built `aria-modal` dialog is sent
 * to the announcer of the page (or of the dialog below, whose layer is inert) and some screen readers never read it. Every
 * such dialog renders its own `<LiveAnnouncer independent>`, as `Modal` and `DetailDrawer` do, or is listed with a reason.
 */
const REVIEWED: Record<string, string> = {
  "features/profile/username/ChooseUsernameGate.tsx": "Only a role=\"alert\" inside, which is assertive on its own; no status.",
  "features/kiosk/SharedScreenWarning.tsx": "A fixed warning with two buttons; no status inside.",
  "features/docs/DocsLayout.tsx": "The navigation drawer: links only, no status inside.",
};

const attribute = (element: ts.JsxOpeningLikeElement, name: string) => element.attributes.properties
  .find((item): item is ts.JsxAttribute => ts.isJsxAttribute(item) && item.name.getText() === name);

function modalDialogs(source: string): number {
  const file = ts.createSourceFile("sample.tsx", source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  let dialogs = 0;
  const visit = (node: ts.Node): void => {
    if ((ts.isJsxOpeningElement(node) || ts.isJsxSelfClosingElement(node)) && attribute(node, "aria-modal")) {
      const role = attribute(node, "role")?.initializer?.getText() ?? "";
      if (/(alert)?dialog/.test(role)) dialogs += 1;
    }
    ts.forEachChild(node, visit);
  };
  visit(file);
  return dialogs;
}

const ownAnnouncer = (source: string) => /<LiveAnnouncer\s+independent\b/.test(source);

function walk(dir: string): string[] {
  return readdirSync(dir).flatMap(name => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return walk(path);
    return name.endsWith(".tsx") && !/\.test\.tsx$/.test(name) ? [path] : [];
  });
}

it("gives every hand-built aria-modal dialog its own announcer", () => {
  const root = join(process.cwd(), "src");
  const found = walk(root).flatMap(path => {
    const source = readFileSync(path, "utf8");
    if (!source.includes("aria-modal")) return [];
    const file = relative(root, path).split(sep).join("/");
    return modalDialogs(source) && !ownAnnouncer(source) && !REVIEWED[file] ? [file] : [];
  });
  expect(found, "wrap the panel content in <LiveAnnouncer independent> (components/ui/EmptyState)").toEqual([]);
});

it("still has a reason for every reviewed file", () => {
  const root = join(process.cwd(), "src");
  for (const file of Object.keys(REVIEWED)) expect(modalDialogs(readFileSync(join(root, file), "utf8")), file).toBeGreaterThan(0);
});

it.each([
  ["a dialog", `const a = <div role="dialog" aria-modal="true" />;`, 1],
  ["an alert dialog with a computed flag", `const a = <div role="alertdialog" aria-modal={top ? "true" : undefined}><p /></div>;`, 1],
  ["a query string", `document.querySelector('[aria-modal="true"]');`, 0],
])("counts %s", (_name, source, dialogs) => {
  expect(modalDialogs(source)).toBe(dialogs);
});
