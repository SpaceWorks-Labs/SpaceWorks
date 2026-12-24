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
 *
 * aud-a11y-r2 F4 widened the class to what still mounts a message with its role: (a) a `role` expression that may be
 * `status` (`role={error ? "alert" : "status"}`), and an `aria-live` that may be `polite` or `assertive`, count as one
 * site per element; (b) a site after an early `return null` (or a bare `return`) in its function counts, and so does a
 * site at a component's root when the same file renders that component conditionally.
 */
/** Every string literal in an attribute value, so `role={error ? "alert" : "status"}` is seen (aud-a11y-r2 F4 a). */
function literals(value: ts.Node): string[] {
  if (ts.isStringLiteral(value) || ts.isNoSubstitutionTemplateLiteral(value)) return [value.text];
  const found: string[] = [];
  value.forEachChild(child => { found.push(...literals(child)); });
  return found;
}

/** A live attribute: a `role` that may be `status`, or an `aria-live` that may be `polite` or `assertive` (r2 F4 c). */
function isLiveAttribute(node: ts.JsxAttributeLike): boolean {
  if (!ts.isJsxAttribute(node) || !node.initializer) return false;
  const value = ts.isJsxExpression(node.initializer) ? node.initializer.expression : node.initializer;
  if (!value) return false;
  const name = node.name.getText();
  if (name === "role") return literals(value).includes("status");
  return name === "aria-live" && literals(value).some(text => text === "polite" || text === "assertive");
}

/** `LiveStatus` is the fix (its text goes to the always-mounted announcer); an alert is read on insertion by itself. */
function isStatusElement(node: ts.Node): node is ts.JsxOpeningElement | ts.JsxSelfClosingElement {
  if (!ts.isJsxOpeningElement(node) && !ts.isJsxSelfClosingElement(node)) return false;
  if (node.tagName.getText() === "LiveStatus") return false;
  const role = node.attributes.properties.find(item => ts.isJsxAttribute(item) && item.name.getText() === "role");
  const roleValue = role && ts.isJsxAttribute(role) && role.initializer
    ? ts.isJsxExpression(role.initializer) ? role.initializer.expression : role.initializer : undefined;
  if (roleValue && !literals(roleValue).includes("status") && literals(roleValue).includes("alert")) return false;
  return node.attributes.properties.some(isLiveAttribute);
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

/** Walks up to the first boundary: whether it passed a conditional step on the way, and the boundary (null at the top). */
function walkUp(site: ts.Node): { conditional: boolean; boundary: ts.Node | null } {
  let child = site;
  for (let parent = site.parent; parent; child = parent, parent = parent.parent) {
    if (isBoundary(parent)) return { conditional: false, boundary: parent };
    if (isConditionalStep(child, parent)) return { conditional: true, boundary: null };
  }
  return { conditional: false, boundary: null };
}

const isFunction = (node: ts.Node): node is ts.FunctionLikeDeclaration => ts.isArrowFunction(node)
  || ts.isFunctionDeclaration(node) || ts.isFunctionExpression(node) || ts.isMethodDeclaration(node);

/** An empty `return` or `return null` somewhere in `node`, not inside a nested function. */
function returnsNothing(node: ts.Node): boolean {
  if (ts.isReturnStatement(node)) return !node.expression || node.expression.kind === ts.SyntaxKind.NullKeyword;
  if (isFunction(node)) return false;
  return Boolean(node.forEachChild(child => returnsNothing(child) || undefined));
}

/** r2 F4 b: `if (!preview) return null;` before the status means the status mounts with what made it render. */
function afterEarlyReturn(site: ts.Node, fn: ts.Node): boolean {
  if (!isFunction(fn) || !fn.body || !ts.isBlock(fn.body)) return false;
  const body = fn.body;
  const statement = body.statements.find(item => item.pos <= site.pos && site.end <= item.end);
  return Boolean(statement) && body.statements.slice(0, body.statements.indexOf(statement!)).some(returnsNothing);
}

/** The component name of a function boundary: `function Name` or `const Name = () =>`. */
function componentName(fn: ts.Node): string | null {
  if (ts.isFunctionDeclaration(fn) && fn.name) return fn.name.text;
  if ((ts.isArrowFunction(fn) || ts.isFunctionExpression(fn)) && ts.isVariableDeclaration(fn.parent) && ts.isIdentifier(fn.parent.name)) {
    return fn.parent.name.text;
  }
  return null;
}

function isConditionalSite(site: ts.Node, mountedConditionally: (name: string) => boolean): boolean {
  const { conditional, boundary } = walkUp(site);
  if (conditional) return true;
  if (!boundary) return false;
  if (afterEarlyReturn(site, boundary)) return true;
  // r2 F4 b: a status at a component's root counts when this file renders that component conditionally.
  const name = componentName(boundary);
  return name !== null && /^[A-Z]/.test(name) && mountedConditionally(name);
}

/** Every spelling the rule accepts (`role="status"`, `role={'status'}`, spaces). Only a cheap pre-filter: parsing
 * the ~2,600 files that cannot match would push the guard past its time budget. The parser still decides. */
const MAY_HAVE_STATUS_ROLE = /\brole\s*=\s*\{[^}]*["']status["']|\brole\s*=\s*["']status["']|\baria-live\s*=\s*\{?[^}>]*["'](polite|assertive)["']/;

/** Conditionally mounted status sites in one module's source (`tsx` picks the JSX grammar). */
export function countConditionalStatus(source: string, tsx = true): number {
  return conditionalStatusLines(source, tsx).length;
}

/** The 1-based line of each conditionally mounted status site, for messages and review. */
export function conditionalStatusLines(source: string, tsx = true): number[] {
  if (!MAY_HAVE_STATUS_ROLE.test(source)) return [];
  const file = ts.createSourceFile(tsx ? "sample.tsx" : "sample.ts", source, ts.ScriptTarget.Latest, true,
    tsx ? ts.ScriptKind.TSX : ts.ScriptKind.TS);
  const tags = new Map<string, boolean>();
  const mountedConditionally = (name: string) => {
    if (!tags.has(name)) {
      let found = false;
      const look = (node: ts.Node): void => {
        if (found) return;
        if ((ts.isJsxOpeningElement(node) || ts.isJsxSelfClosingElement(node)) && node.tagName.getText() === name) {
          const element = ts.isJsxOpeningElement(node) ? node.parent : node;
          found = walkUp(element).conditional;
        }
        ts.forEachChild(node, look);
      };
      look(file);
      tags.set(name, found);
    }
    return tags.get(name)!;
  };
  const lines: number[] = [];
  const visit = (node: ts.Node): void => {
    if (isStatusElement(node) && isConditionalSite(node, mountedConditionally)) {
      lines.push(file.getLineAndCharacterOfPosition(node.getStart()).line + 1);
    }
    ts.forEachChild(node, visit);
  };
  visit(file);
  return lines;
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
