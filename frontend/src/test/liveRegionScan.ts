import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, sep } from "node:path";
import ts from "typescript";

/**
 * WCAG 2.2 SC 4.1.3 (line-web-02-r4 F3, r6 F1): assistive technology announces a live region only when its content
 * changes after the region exists. A status node created together with its message is usually never heard. Render
 * the node always and switch its text (hide it with `sr-only` while empty), or drop the role when the text is static
 * page content.
 *
 * line-web-02-r8 F1: the sites are found with the TypeScript parser, not a pattern over the text, so comments and
 * object-literal properties never count and nested braces or props cannot hide a site. A site is a JSX attribute
 * `role` whose value is the string `status`. Walking up from it, the walk stops at the first function (arrow,
 * declaration, expression, method) or variable declaration. The site counts if, before stopping, the walk passes
 * through a ternary's branch, the right operand of `&&`, `||` or `??`, an `if`'s then or else statement, or a
 * `case`/`default` clause. A component's root (`return` straight from the function) is not conditional.
 */
function isStatusRole(node: ts.Node): boolean {
  if (!ts.isJsxAttribute(node) || node.name.getText() !== "role" || !node.initializer) return false;
  const value = ts.isJsxExpression(node.initializer) ? node.initializer.expression : node.initializer;
  return Boolean(value && ts.isStringLiteral(value) && value.text === "status");
}

function isBoundary(node: ts.Node): boolean {
  return ts.isArrowFunction(node) || ts.isFunctionDeclaration(node) || ts.isFunctionExpression(node)
    || ts.isMethodDeclaration(node) || ts.isVariableDeclaration(node);
}

const CONDITIONAL_OPERATORS = new Set([ts.SyntaxKind.AmpersandAmpersandToken, ts.SyntaxKind.BarBarToken,
  ts.SyntaxKind.QuestionQuestionToken]);

function isConditionalStep(child: ts.Node, parent: ts.Node): boolean {
  if (ts.isConditionalExpression(parent)) return child === parent.whenTrue || child === parent.whenFalse;
  if (ts.isBinaryExpression(parent)) return child === parent.right && CONDITIONAL_OPERATORS.has(parent.operatorToken.kind);
  if (ts.isIfStatement(parent)) return child === parent.thenStatement || child === parent.elseStatement;
  return ts.isCaseClause(parent) || ts.isDefaultClause(parent);
}

function isConditional(site: ts.Node): boolean {
  for (let child = site, parent = site.parent; parent && !isBoundary(parent); child = parent, parent = parent.parent) {
    if (isConditionalStep(child, parent)) return true;
  }
  return false;
}

/** Every spelling the rule accepts (`role="status"`, `role={'status'}`, spaces). Only a cheap pre-filter: parsing
 * the ~2,600 files that cannot match would push the guard past its time budget. The parser still decides. */
const MAY_HAVE_STATUS_ROLE = /\brole\s*=\s*\{?\s*["']status["']/;

/** Conditionally mounted status sites in one module's source (`tsx` picks the JSX grammar). */
export function countConditionalStatus(source: string, tsx = true): number {
  if (!MAY_HAVE_STATUS_ROLE.test(source)) return 0;
  const file = ts.createSourceFile(tsx ? "sample.tsx" : "sample.ts", source, ts.ScriptTarget.Latest, true,
    tsx ? ts.ScriptKind.TSX : ts.ScriptKind.TS);
  let sites = 0;
  const visit = (node: ts.Node): void => {
    if (isStatusRole(node) && isConditional(node)) sites += 1;
    ts.forEachChild(node, visit);
  };
  visit(file);
  return sites;
}

function walk(dir: string): string[] {
  return readdirSync(dir).flatMap(name => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return walk(path);
    return /\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name) ? [path] : [];
  });
}

/** Conditionally mounted status sites per file under `root`, keyed by the `/`-separated path relative to it. */
export function conditionalStatusSites(root: string, skip: (path: string) => boolean = () => false) {
  const found: Record<string, number> = {};
  for (const path of walk(root)) {
    const file = relative(root, path).split(sep).join("/");
    if (skip(file)) continue;
    const sites = countConditionalStatus(readFileSync(path, "utf8"), path.endsWith(".tsx"));
    if (sites) found[file] = sites;
  }
  return found;
}
