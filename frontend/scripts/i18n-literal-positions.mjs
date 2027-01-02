// The user-facing positions the frontend literal guard checks (phase 8 i18n).
//
// A literal counts as user-facing copy when it is prose (see `isProse`) AND sits in one of
// these positions: JSX text; a display attribute (`aria-label`, `alt`, `title`,
// `placeholder`, `label`, ...); a string rendered as a JSX child; a display property of an
// object (`label: "..."`); a value of a copy map (`const STATUS_LABELS = {...}`, or any object
// literal typed `Record<string, string>` whatever its name); a toast,
// confirm, alert or `new Error(...)` message; a message setter (`setError("...")`); or a
// return value of a function named like a label (`statusLabel`, `emptyText`, ...); or the
// default of a display prop (`{ title = "..." }`); or a whole sentence any function returns, whatever its name.
// Copy inside `t`/`msg`/`plural`/`select` or a `<Trans>` element is marked. A reviewed
// technical exception carries `i18n-ignore: <reason>` on its line or the line above.
import ts from "typescript";

export const DISPLAY_ATTRIBUTE = /^(aria-(label|description|placeholder|roledescription|valuetext)|alt|title|placeholder|label|description|hint|helpText|helperText|heading|subheading|subtitle|caption|eyebrow|kicker|message|tooltip|summary|lede|lead|tagline|emptyText|emptyLabel|emptyMessage|emptyTitle|emptyDescription|confirmLabel|cancelLabel|submitLabel|actionLabel|loadingLabel|pendingLabel|searchLabel|successMessage|errorMessage|disabledReason|consequence|doneContent|helper|body|intro|footnote|legend|prompt)$/;
/** line-web-02-r6 F3: any other camel-case prop whose name ends like copy (`recentTitle`, `cameraLabel`, `inheritLabel`). */
export const DISPLAY_ATTRIBUTE_SUFFIX = /[a-z](Label|Title|Text|Message|Heading|Caption|Hint|Placeholder|Alt)$/;
export const isDisplayAttribute = (attr) => DISPLAY_ATTRIBUTE.test(attr) || DISPLAY_ATTRIBUTE_SUFFIX.test(attr);
export const DISPLAY_PROPERTY = /^(label|header|title|description|placeholder|hint|helpText|helperText|heading|subheading|subtitle|caption|eyebrow|message|tooltip|summary|lede|lead|tagline|emptyText|emptyLabel|emptyMessage|emptyTitle|emptyDescription|confirmLabel|cancelLabel|submitLabel|actionLabel|pendingLabel|searchLabel|ariaLabel|successMessage|errorMessage|disabledReason|consequence|doneContent|body|text|blurb|note|detail|reason|question|answer|cta|helper|error|intro|prompt)$/;
export const COPY_MAP = /(LABELS?|COPY|TEXTS?|MESSAGES?|TITLES?|DESCRIPTIONS?|HINTS?|NAMES|HEADINGS?|BLURBS?|CAPTIONS?|Labels|Copy|Messages|Titles|Descriptions|Hints|Names)$/;
export const LABEL_FUNCTION = /(Label|Text|Message|Title|Description|Copy|Hint|Caption|Summary|Heading|Error|Reason|Notice|Blurb|Sentence|Phrase|Explanation|Status|Wording|Problem|Note)$/;
export const MESSAGE_SETTER = /^set\w*(Error|Message|Notice|Status|Feedback|Hint|Toast|Copy|Warning|Info|Problem|Text)$/;
export const TOAST_CALL = /^(toast|showToast|pushToast|notify|confirm|alert)$/;
const MARKER_TAGS = new Set(["t", "msg", "defineMessage"]);
const MARKER_CALLS = new Set(["t", "msg", "plural", "select", "selectOrdinal", "defineMessage", "_"]);
const IGNORE = "i18n-ignore:";

/** Prose: a letter, plus a space, a capital start or closing punctuation. Codes, CSS, paths are not. */
export function isProse(text) {
  const value = text.trim();
  if (!/[A-Za-z]/.test(value)) return false;
  if (/^(https?:|mailto:|tel:|\/|#|\.|@)/.test(value)) return false;
  if (/^[a-z0-9_.:/#@-]+$/.test(value)) return false;
  if (/^[a-z][a-zA-Z0-9]*$/.test(value)) return false;
  if (/^[A-Z0-9_]{2,}$/.test(value) && value.length <= 4 && !/^(OK|NO|YES)$/.test(value)) return false;
  const tokens = value.split(/\s+/);
  if (tokens.every((token) => /^[a-z0-9:/[\]._%!-]+$/.test(token)) && tokens.some((token) => token.includes("-"))) return false;
  return /\s/.test(value) || /^[A-Z]/.test(value) || /[.?!:…]$/.test(value);
}

function name(node) {
  if (!node) return "";
  if (ts.isIdentifier(node) || ts.isPrivateIdentifier(node)) return node.text;
  if (ts.isStringLiteral(node)) return node.text;
  if (ts.isPropertyAccessExpression(node)) return node.name.text;
  return "";
}

export function isMarked(node) {
  for (let current = node.parent; current && !ts.isSourceFile(current); current = current.parent) {
    if (ts.isTaggedTemplateExpression(current) && MARKER_TAGS.has(name(current.tag))) return true;
    if (ts.isCallExpression(current) && MARKER_CALLS.has(name(current.expression))) return true;
    if (ts.isJsxElement(current) && name(current.openingElement.tagName) === "Trans") return true;
  }
  return false;
}

/** "Give the plan a name.": a capital, a space and an end mark. Nothing but copy looks like this when returned. */
const isSentence = (node) => /^[A-Z].*\s.*[.?!…]$/s.test((ts.isTemplateExpression(node)
  ? [node.head.text, ...node.templateSpans.map((span) => span.literal.text)].join("0") : node.text).trim());

const lineCache = new WeakMap();

export function isIgnored(sourceFile, node) {
  if (!lineCache.has(sourceFile)) lineCache.set(sourceFile, sourceFile.text.split(/\r?\n/));
  const lines = lineCache.get(sourceFile);
  const { line } = sourceFile.getLineAndCharacterOfPosition(node.getStart(sourceFile));
  return [line, line - 1].some((index) => index >= 0 && (lines[index] ?? "").includes(IGNORE));
}

/** The prose string/template literals a display expression renders. */
export function proseLiterals(expr) {
  if (!expr) return [];
  if (ts.isParenthesizedExpression(expr) || ts.isAsExpression(expr) || ts.isSatisfiesExpression?.(expr)) return proseLiterals(expr.expression);
  if (ts.isStringLiteral(expr) || ts.isNoSubstitutionTemplateLiteral(expr)) return isProse(expr.text) ? [expr] : [];
  if (ts.isTemplateExpression(expr)) {
    const text = [expr.head.text, ...expr.templateSpans.map((span) => span.literal.text)].join(" ");
    return isProse(text) ? [expr] : [];
  }
  if (ts.isConditionalExpression(expr)) return [...proseLiterals(expr.whenTrue), ...proseLiterals(expr.whenFalse)];
  // line-web-02-r6 F3: both sides of a `+` join, so a sentence glued around a value is seen.
  if (ts.isBinaryExpression(expr) && expr.operatorToken.kind === ts.SyntaxKind.PlusToken) return [...proseLiterals(expr.left), ...proseLiterals(expr.right)];
  if (ts.isBinaryExpression(expr) && [ts.SyntaxKind.BarBarToken, ts.SyntaxKind.QuestionQuestionToken, ts.SyntaxKind.AmpersandAmpersandToken].includes(expr.operatorToken.kind)) {
    return [...(expr.operatorToken.kind === ts.SyntaxKind.AmpersandAmpersandToken ? [] : proseLiterals(expr.left)), ...proseLiterals(expr.right)];
  }
  return [];
}

function enclosingFunctionName(node) {
  for (let current = node.parent; current; current = current.parent) {
    if (ts.isFunctionDeclaration(current) || ts.isMethodDeclaration(current)) return name(current.name);
    if (ts.isArrowFunction(current) || ts.isFunctionExpression(current)) {
      const parent = current.parent;
      if (parent && ts.isVariableDeclaration(parent)) return name(parent.name);
      if (parent && ts.isPropertyAssignment(parent)) return name(parent.name);
      return "";
    }
  }
  return "";
}

const isStringRecordType = (type) => Boolean(type) && ts.isTypeReferenceNode(type) && name(type.typeName) === "Record"
  && type.typeArguments?.length === 2 && type.typeArguments.every((arg) => arg.kind === ts.SyntaxKind.StringKeyword);

/** An object literal typed `Record<string, string>` (annotation, `as`, or a lazy `(): Record<...> => ({...})`) is a lookup map of display words. */
function isStringRecordMap(property) {
  const object = property.parent;
  if (!object || !ts.isObjectLiteralExpression(object)) return false;
  let holder = object.parent;
  while (holder && ts.isParenthesizedExpression(holder)) holder = holder.parent;
  if (holder && (ts.isAsExpression(holder) || ts.isSatisfiesExpression?.(holder))) return isStringRecordType(holder.type);
  if (holder && ts.isArrowFunction(holder)) return isStringRecordType(holder.type);
  return Boolean(holder && ts.isVariableDeclaration(holder) && isStringRecordType(holder.type));
}

function copyMapName(node) {
  for (let current = node.parent; current; current = current.parent) {
    if (ts.isVariableDeclaration(current)) return name(current.name);
    if (ts.isFunctionLike(current) || ts.isSourceFile(current)) return "";
  }
  return "";
}

/**
 * Visit every display position in a file: `onText(jsxText)` for JSX text and
 * `onLiteral(literal, category)` for string/template literals.
 */
export function visitPositions(sourceFile, { onText, onLiteral }) {
  /** screens-01b-r2 F6: `validatePlanForm` returned English and its name says nothing about copy. */
  const returned = (expr, node) => {
    const all = LABEL_FUNCTION.test(enclosingFunctionName(node));
    proseLiterals(expr).filter((item) => all || isSentence(item)).forEach((item) => onLiteral(item, "label-function"));
  };
  const literal = (expr, category) => proseLiterals(expr).forEach((node) => onLiteral(node, category));
  const visit = (node) => {
    if (ts.isJsxText(node)) {
      if (isProse(node.text)) onText(node);
    } else if (ts.isJsxAttribute(node) && node.initializer && isDisplayAttribute(name(node.name))) {
      literal(ts.isJsxExpression(node.initializer) ? node.initializer.expression : node.initializer, "attribute");
    } else if (ts.isJsxExpression(node) && node.expression && (ts.isJsxElement(node.parent) || ts.isJsxFragment(node.parent))) {
      // Literal template identifiers in a code sample are protocol syntax, never translatable prose.
      const identifiers = ts.isJsxElement(node.parent) && name(node.parent.openingElement.tagName) === "code"
        && (ts.isStringLiteral(node.expression) || ts.isNoSubstitutionTemplateLiteral(node.expression))
        && /^\{[a-z][a-z0-9_]*\}(?:,\s*\{[a-z][a-z0-9_]*\})*$/.test(node.expression.text);
      if (!identifiers) literal(node.expression, "jsx-child");
    } else if (ts.isBindingElement(node) && node.initializer && DISPLAY_PROPERTY.test(name(node.propertyName ?? node.name))) {
      literal(node.initializer, "default-prop");
    } else if (ts.isPropertyAssignment(node)) {
      if (DISPLAY_PROPERTY.test(name(node.name))) literal(node.initializer, "property");
      else if (COPY_MAP.test(copyMapName(node)) || isStringRecordMap(node)) literal(node.initializer, "copy-map");
    } else if (ts.isArrayLiteralExpression(node) && COPY_MAP.test(copyMapName(node)) && ts.isVariableDeclaration(node.parent)) {
      node.elements.forEach((element) => literal(element, "copy-map"));
    } else if (ts.isNewExpression(node) && name(node.expression) === "Error" && node.arguments?.length) {
      literal(node.arguments[0], "error");
    } else if (ts.isCallExpression(node) && node.arguments.length) {
      const callee = name(node.expression);
      const owner = ts.isPropertyAccessExpression(node.expression) ? name(node.expression.expression) : "";
      if (TOAST_CALL.test(callee) || owner === "toast" || MESSAGE_SETTER.test(callee)) literal(node.arguments[0], "message");
    } else if (ts.isReturnStatement(node) && node.expression) {
      returned(node.expression, node);
    } else if (ts.isArrowFunction(node) && !ts.isBlock(node.body)) {
      returned(node.body, node.body);
    }
    ts.forEachChild(node, visit);
  };
  visit(sourceFile);
}

/** A braced token (`{number}`, `{{ name }}`) shown as it is typed, which is why it goes in as a value. */
const isToken = (text) => /^\{[^}]*\}+$/.test(text.trim());

/**
 * line-web-placeholders-r2 F4: words written straight into a `ph()` value reach every language in English. The
 * enclosing `t` marks the sentence, not the value. Text in a nested message, a comparison or a lookup is not shown.
 * r3 F3: a value named first (a `const` holding "3 left", then a `t` that uses it) is followed one step to its `const`.
 */
export function placeholderWords(sourceFile) {
  const found = [];
  const words = (text) => !isToken(text) && (isProse(text) || /[A-Za-z]{2,}[^A-Za-z]*\s[^A-Za-z]*[A-Za-z]{2,}/.test(text) || /\s[A-Za-z]{2,}/.test(text));
  const value = (node) => {
    if (ts.isTaggedTemplateExpression(node) && MARKER_TAGS.has(name(node.tag))) return;
    if (ts.isCallExpression(node) && MARKER_CALLS.has(name(node.expression)) && node.arguments.some(ts.isObjectLiteralExpression)) return;
    if (ts.isBinaryExpression(node) && /^[!=]==?$/.test(node.operatorToken.getText(sourceFile))) return;
    if (ts.isElementAccessExpression(node)) { value(node.expression); return; }
    if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) { if (words(node.text)) found.push(node); return; }
    if (ts.isTemplateExpression(node) && words([node.head.text, ...node.templateSpans.map((span) => span.literal.text)].join("0"))) found.push(node);
    ts.forEachChild(node, value);
  };
  /** The strings an expression can turn into: both sides of a choice or a join, never what a call was given. */
  const shown = (node) => {
    if (ts.isParenthesizedExpression(node) || ts.isAsExpression(node) || ts.isNonNullExpression(node)) shown(node.expression);
    else if (ts.isConditionalExpression(node)) { shown(node.whenTrue); shown(node.whenFalse); }
    else if (ts.isBinaryExpression(node) && ["+", "||", "??", "&&"].includes(node.operatorToken.getText(sourceFile))) { shown(node.left); shown(node.right); }
    else if (ts.isStringLiteralLike(node) || ts.isTemplateExpression(node)) value(node);
  };
  const local = (expr) => {
    while (ts.isParenthesizedExpression(expr) || ts.isNonNullExpression(expr)) expr = expr.expression;
    if (!ts.isIdentifier(expr)) return;
    for (let scope = expr.parent; scope; scope = scope.parent) {
      if (ts.isFunctionLike(scope) && scope.parameters.some((parameter) => parameter.name.getText(sourceFile) === expr.text)) return;
      if (!ts.isBlock(scope) && !ts.isSourceFile(scope)) continue;
      const declared = scope.statements.filter(ts.isVariableStatement).flatMap((statement) => [...statement.declarationList.declarations])
        .find((declaration) => name(declaration.name) === expr.text);
      if (declared) { if (declared.initializer) shown(declared.initializer); return; }
    }
  };
  const visit = (node) => {
    if (ts.isCallExpression(node) && ts.isIdentifier(node.expression) && node.expression.text === "ph" && node.arguments[0]) {
      value(node.arguments[0]);
      if (ts.isObjectLiteralExpression(node.arguments[0])) node.arguments[0].properties.forEach((property) => {
        if (ts.isPropertyAssignment(property)) local(property.initializer);
        else if (ts.isShorthandPropertyAssignment(property)) local(property.name);
      });
    }
    if (ts.isTaggedTemplateExpression(node) && MARKER_TAGS.has(name(node.tag)) && ts.isTemplateExpression(node.template)) {
      node.template.templateSpans.forEach((span) => local(span.expression));
    }
    ts.forEachChild(node, visit);
  };
  visit(sourceFile);
  return [...new Set(found)];
}

/** Findings for one file: `[{ line, category }]` of unmarked, unignored copy. */
export function findUnmarked(sourceFile) {
  const findings = [];
  const add = (node, category) => {
    if (isMarked(node) || isIgnored(sourceFile, node)) return;
    findings.push({ line: sourceFile.getLineAndCharacterOfPosition(node.getStart(sourceFile)).line + 1, category });
  };
  visitPositions(sourceFile, { onText: (node) => add(node, "jsx-text"), onLiteral: add });
  for (const node of placeholderWords(sourceFile)) {
    if (!isIgnored(sourceFile, node)) findings.push({ line: sourceFile.getLineAndCharacterOfPosition(node.getStart(sourceFile)).line + 1, category: "placeholder" });
  }
  return findings;
}
