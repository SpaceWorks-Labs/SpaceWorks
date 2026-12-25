import { join, relative, sep } from "node:path";
import ts from "typescript";

/**
 * Lists every call the web client makes to the API with the kind of answer its type promises, by reading the
 * source with the TypeScript checker. `apiCallShapes.guard.test.ts` compares the list with the API description.
 */
/** `page` has a count and results; `results` is a bare `{results: [...]}` with no count to page by. */
export type Kind = "array" | "page" | "results" | "object" | "scalar" | "empty" | "any";
export type ApiCall = { file: string; line: number; method: string; path: string; kinds: Kind[]; nullable: boolean };

/** Request functions that reach the network, with the position of their path and options arguments. */
type Transport = { path: number; options?: number; method?: string; prefix?: string };
// A Map, because `name in {}` is also true for `toString`, which listed every date label as an API call.
const TRANSPORTS = new Map<string, Transport>(Object.entries<Transport>({
  staffRequest: { path: 0, options: 1 }, memberRequest: { path: 0, options: 1 }, publicV1Request: { path: 0, options: 1 },
  publicAnonymousRequest: { path: 0 }, tenantPublicRequest: { path: 1, options: 2 }, tenantMemberRequest: { path: 1, options: 2 },
  apiGet: { path: 0 }, giverRequest: { path: 0, options: 1 }, payLinkRequest: { path: 0, options: 1, prefix: "/public/pay/" },
  mfaRequest: { path: 0, method: "POST" }, stationRequest: { path: 0, options: 1 }, operatorRequest: { path: 0, options: 1 },
  screenRequest: { path: 0, options: 1 },
  staffFetch: { path: 0, options: 1 }, // the raw response: only the address can be checked
}));
const ANY = "*";
type FunctionNode = ts.FunctionDeclaration | ts.ArrowFunction | ts.FunctionExpression | ts.MethodDeclaration;
type Env = { fn: FunctionNode; call: ts.CallExpression; outer?: Env } | undefined;

const isFunction = (node: ts.Node | undefined): node is FunctionNode => Boolean(node && (ts.isFunctionDeclaration(node)
  || ts.isArrowFunction(node) || ts.isFunctionExpression(node) || ts.isMethodDeclaration(node)));
const cap = (values: string[]) => [...new Set(values)].slice(0, 24);

export function listApiCalls(root: string): ApiCall[] {
  const config = ts.getParsedCommandLineOfConfigFile(join(root, "tsconfig.json"), {}, { ...ts.sys, onUnRecoverableConfigFileDiagnostic: () => undefined })!;
  const names = config.fileNames.filter(name => !/\.(test|conditions)\.tsx?$/.test(name) && !/\/src\/test\//.test(name.replace(/\\/g, "/")));
  const program = ts.createProgram(names, { ...config.options, noEmit: true });
  const checker = program.getTypeChecker();
  const callsByName = new Map<string, ts.CallExpression[]>();
  const sources = program.getSourceFiles().filter(file => !file.isDeclarationFile && !file.fileName.includes("node_modules"));
  const nameOf = (callee: ts.Expression) => ts.isIdentifier(callee) ? callee.text : ts.isPropertyAccessExpression(callee) ? callee.name.text : "";
  for (const file of sources) {
    const visit = (node: ts.Node): void => {
      if (ts.isCallExpression(node)) {
        const name = nameOf(node.expression);
        if (name) callsByName.set(name, [...(callsByName.get(name) ?? []), node]);
      }
      ts.forEachChild(node, visit);
    };
    visit(file);
  }

  const declarationOf = (node: ts.Node): ts.Declaration | undefined => {
    let symbol = ts.isShorthandPropertyAssignment(node.parent) ? checker.getShorthandAssignmentValueSymbol(node.parent) : checker.getSymbolAtLocation(node);
    if (symbol && symbol.flags & ts.SymbolFlags.Alias) symbol = checker.getAliasedSymbol(symbol);
    return symbol?.valueDeclaration ?? symbol?.declarations?.[0];
  };
  const functionOf = (declaration: ts.Node | undefined): FunctionNode | undefined => {
    if (isFunction(declaration)) return declaration;
    const value = declaration && (ts.isVariableDeclaration(declaration) || ts.isPropertyAssignment(declaration)) ? declaration.initializer : undefined;
    if (isFunction(value)) return value;
    // `const load = useCallback((..) => .., [])`
    return value && ts.isCallExpression(value) && isFunction(value.arguments[0]) ? value.arguments[0] as FunctionNode : undefined;
  };
  const returned = (fn: FunctionNode): ts.Expression[] => {
    if (!fn.body) return [];
    if (!ts.isBlock(fn.body)) return [fn.body];
    const found: ts.Expression[] = [];
    const visit = (node: ts.Node): void => {
      if (isFunction(node)) return;
      if (ts.isReturnStatement(node) && node.expression) found.push(node.expression);
      ts.forEachChild(node, visit);
    };
    visit(fn.body);
    return found;
  };
  const literals = (node: ts.Expression): string[] => {
    const type = checker.getTypeAtLocation(node);
    const parts = type.isUnion() ? type.types : [type];
    // More than `cap` keeps is a type such as "any route of the API": that says nothing about this call.
    return parts.length <= 24 && parts.every(part => part.isStringLiteral()) ? parts.map(part => (part as ts.StringLiteralType).value) : [ANY];
  };

  /** `options.path`, or `path` taken out of `options`, where the caller passed an object literal. */
  const member = (owner: ts.Expression, name: string, env: Env, depth = 0): { value: ts.Expression; env: Env } | undefined => {
    if (depth > 4) return undefined;
    if (ts.isObjectLiteralExpression(owner)) {
      const property = owner.properties.find(item => item.name?.getText() === name);
      return property && ts.isPropertyAssignment(property) ? { value: property.initializer, env }
        : property && ts.isShorthandPropertyAssignment(property) ? { value: property.name, env } : undefined;
    }
    const declaration = ts.isIdentifier(owner) ? declarationOf(owner) : undefined;
    if (declaration && ts.isParameter(declaration)) {
      for (let scope = env; scope; scope = scope.outer) {
        const at = scope.fn.parameters.indexOf(declaration);
        if (at >= 0) return scope.call.arguments[at] ? member(scope.call.arguments[at], name, scope.outer, depth + 1) : undefined;
      }
    }
    return declaration && ts.isVariableDeclaration(declaration) && declaration.initializer ? member(declaration.initializer, name, env, depth + 1) : undefined;
  };
  const picked = (declaration: ts.BindingElement, env: Env) => {
    const name = (declaration.propertyName ?? declaration.name).getText(), holder = declaration.parent.parent;
    if (ts.isVariableDeclaration(holder)) return holder.initializer ? member(holder.initializer, name, env) : undefined;
    for (let scope = env; scope; scope = scope.outer) {
      const at = scope.fn.parameters.indexOf(holder as ts.ParameterDeclaration);
      if (at >= 0) return scope.call.arguments[at] ? member(scope.call.arguments[at], name, scope.outer) : undefined;
    }
    return undefined;
  };

  /** Every string an expression can be; an unknown part is `*`. */
  const text = (node: ts.Expression | undefined, env: Env, depth = 0): string[] => {
    if (!node || depth > 14) return [ANY];
    if (ts.isStringLiteralLike(node)) return [node.text];
    if (ts.isParenthesizedExpression(node) || ts.isAsExpression(node) || ts.isNonNullExpression(node) || ts.isSatisfiesExpression(node)) return text(node.expression, env, depth + 1);
    if (ts.isTemplateExpression(node)) {
      return node.templateSpans.reduce((heads, span) => {
        const parts = text(span.expression, env, depth + 1);
        return cap(heads.flatMap(head => parts.map(part => head + part + span.literal.text)));
      }, [node.head.text]);
    }
    if (ts.isConditionalExpression(node)) return cap([...text(node.whenTrue, env, depth + 1), ...text(node.whenFalse, env, depth + 1)]);
    if (ts.isBinaryExpression(node)) {
      const left = text(node.left, env, depth + 1), right = text(node.right, env, depth + 1);
      if (node.operatorToken.kind === ts.SyntaxKind.PlusToken) return cap(left.flatMap(a => right.map(b => a + b)));
      if ([ts.SyntaxKind.QuestionQuestionToken, ts.SyntaxKind.BarBarToken].includes(node.operatorToken.kind)) return cap([...left, ...right]);
      return [ANY];
    }
    if (ts.isCallExpression(node)) {
      // `ROUTE.replace("{id}", ..)`, and `Object.entries(ids).reduce((path, ..) => path.replace(..), ROUTE)`.
      const action = ts.isPropertyAccessExpression(node.expression) ? node.expression : undefined;
      if (action?.name.text === "replace" && node.arguments.length === 2) {
        const from = ts.isStringLiteralLike(node.arguments[0]) ? node.arguments[0].text : undefined;
        const to = text(node.arguments[1], env, depth + 1);
        const heads = text(action.expression, env, depth + 1);
        return cap(heads.flatMap(head => from !== undefined ? to.map(part => head.replace(from, () => part)) : head.includes("{") ? [head] : [ANY]));
      }
      if (action?.name.text === "reduce" && isFunction(node.arguments[0]) && node.arguments[1]
        && returned(node.arguments[0]).every(value => ts.isCallExpression(value) && nameOf(value.expression) === "replace")) {
        return text(node.arguments[1], env, depth + 1);
      }
      const fn = functionOf(declarationOf(ts.isPropertyAccessExpression(node.expression) ? node.expression.name : node.expression));
      if (!fn || /node_modules/.test(fn.getSourceFile().fileName) || fn.getSourceFile().isDeclarationFile) return [ANY];
      const values = returned(fn).flatMap(value => text(value, { fn, call: node, outer: env }, depth + 1));
      return values.length ? cap(values) : [ANY];
    }
    if (ts.isIdentifier(node) || ts.isPropertyAccessExpression(node)) {
      const declaration = declarationOf(ts.isIdentifier(node) ? node : node.name);
      const part = declaration && ts.isBindingElement(declaration) ? picked(declaration, env)
        : ts.isPropertyAccessExpression(node) ? member(node.expression, node.name.text, env) : undefined;
      if (part) return text(part.value, part.env, depth + 1);
      if (declaration && ts.isParameter(declaration)) {
        for (let scope = env; scope; scope = scope.outer) {
          const at = scope.fn.parameters.indexOf(declaration);
          if (at >= 0) return scope.call.arguments[at] ? text(scope.call.arguments[at], scope.outer, depth + 1) : text(declaration.initializer, scope, depth + 1);
        }
        return literals(node);
      }
      if (declaration && ts.isVariableDeclaration(declaration) && declaration.initializer) {
        const known = text(declaration.initializer, env, depth + 1);
        return known.includes(ANY) && known.length === 1 ? literals(node) : known;
      }
      if (declaration && ts.isPropertyAssignment(declaration)) return text(declaration.initializer, env, depth + 1);
      return literals(node);
    }
    return literals(node);
  };

  const methods = (node: ts.Expression | undefined, env: Env, depth = 0): string[] => {
    if (!node) return ["GET"];
    if (depth > 10) return [ANY];
    if (ts.isStringLiteralLike(node)) return [node.text];
    if (ts.isParenthesizedExpression(node) || ts.isAsExpression(node)) return methods(node.expression, env, depth + 1);
    if (ts.isConditionalExpression(node)) return cap([...methods(node.whenTrue, env, depth + 1), ...methods(node.whenFalse, env, depth + 1)]);
    if (ts.isBinaryExpression(node)) return methods(node.right, env, depth + 1);
    if (ts.isObjectLiteralExpression(node)) {
      let known = ["GET"];
      for (const property of node.properties) {
        if (ts.isSpreadAssignment(property)) {
          const spread = methods(property.expression, env, depth + 1);
          if (spread.join() !== "GET") known = spread;
        } else if (property.name?.getText() === "method") {
          known = ts.isPropertyAssignment(property) ? text(property.initializer, env, depth + 1)
            : ts.isShorthandPropertyAssignment(property) ? text(property.name, env, depth + 1) : [ANY];
        }
      }
      return known.map(value => value.toUpperCase());
    }
    if (ts.isCallExpression(node)) {
      const fn = functionOf(declarationOf(ts.isPropertyAccessExpression(node.expression) ? node.expression.name : node.expression));
      return fn ? cap(returned(fn).flatMap(value => methods(value, { fn, call: node, outer: env }, depth + 1))) : [ANY];
    }
    if (ts.isIdentifier(node)) {
      if (node.text === "undefined") return ["GET"];
      const declaration = declarationOf(node);
      if (declaration && ts.isParameter(declaration)) {
        for (let scope = env; scope; scope = scope.outer) {
          const at = scope.fn.parameters.indexOf(declaration);
          if (at >= 0) return methods(scope.call.arguments[at] ?? declaration.initializer, scope.outer, depth + 1);
        }
      }
      if (declaration && ts.isVariableDeclaration(declaration) && declaration.initializer) return methods(declaration.initializer, env, depth + 1);
    }
    return [ANY];
  };

  const transportsOf = (callee: ts.Expression, depth = 0): string[] => {
    if (depth > 4) return [];
    if (ts.isParenthesizedExpression(callee)) return transportsOf(callee.expression, depth + 1);
    if (ts.isConditionalExpression(callee)) return [...transportsOf(callee.whenTrue, depth + 1), ...transportsOf(callee.whenFalse, depth + 1)];
    const name = nameOf(callee);
    if (TRANSPORTS.has(name)) return [name];
    if (!ts.isIdentifier(callee)) return [];
    const declaration = declarationOf(callee);
    // `import { publicV1Request as profileRequest }`
    if (isFunction(declaration)) return declaration.name && TRANSPORTS.has(declaration.name.getText()) ? [declaration.name.getText()] : [];
    return declaration && ts.isVariableDeclaration(declaration) && declaration.initializer && !isFunction(declaration.initializer)
      && !ts.isCallExpression(declaration.initializer) ? transportsOf(declaration.initializer, depth + 1) : [];
  };

  const kindsOf = (type: ts.Type): { kinds: Kind[]; nullable: boolean } => {
    const kinds = new Set<Kind>();
    let nullable = false;
    for (const part of type.isUnion() ? type.types : [type]) {
      if (part.flags & ts.TypeFlags.Null) nullable = true;
      else if (part.flags & (ts.TypeFlags.Void | ts.TypeFlags.Undefined | ts.TypeFlags.Never)) kinds.add("empty");
      else if (part.flags & (ts.TypeFlags.Any | ts.TypeFlags.Unknown | ts.TypeFlags.TypeParameter)) kinds.add("any");
      else if (checker.isArrayType(part) || checker.isTupleType(part)) kinds.add("array");
      else if (part.flags & (ts.TypeFlags.StringLike | ts.TypeFlags.NumberLike | ts.TypeFlags.BooleanLike)) kinds.add("scalar");
      else {
        const results = part.getProperty("results"), count = part.getProperty("count");
        kinds.add(!results || !checker.isArrayType(checker.getTypeOfSymbol(results)) ? "object"
          : count && !(count.flags & ts.SymbolFlags.Optional) ? "page" : "results");
      }
    }
    return { kinds: [...kinds], nullable };
  };
  const answerOf = (call: ts.CallExpression): ts.Type | undefined => {
    const explicit = call.typeArguments?.[0];
    if (explicit) return checker.getTypeFromTypeNode(explicit);
    const type = checker.getTypeAtLocation(call);
    return checker.getAwaitedType(type) ?? type;
  };

  const found: ApiCall[] = [];
  const record = (call: ts.CallExpression, name: string, env: Env, type: ts.Type | undefined, site: ts.Node, depth: number): void => {
    const spec = TRANSPORTS.get(name)!;
    const written = text(call.arguments[spec.path], env).map(value => (spec.prefix ?? "") + value);
    // `path.includes("?") ? "&" : "?"` reads as both; only the one that starts a query is a path.
    const paths = written.filter(path => (!/^[^?]*&/.test(path) || !written.some(other => other.includes("?")))
      // `slug ?? ""` and `id ? path : ""` belong to a query that is switched off.
      && ((path && !path.includes("//")) || !written.some(other => other && !other.includes("//"))));
    const verbs = spec.method ? [spec.method] : spec.options === undefined ? ["GET"]
      : name === "screenRequest" ? text(call.arguments[spec.options], env) : methods(call.arguments[spec.options], env);
    const generic = !type || Boolean(type.flags & ts.TypeFlags.TypeParameter);
    const vague = paths.some(path => path.startsWith(ANY)) || verbs.includes(ANY) || paths.every(path => /^\/?\*?$/.test(path));
    if ((generic || vague) && depth < 4) {
      // A helper such as `post<T>(path, body)`: read its callers, where the path and the type are known.
      const start: ts.Node = env && depth ? env.fn : call;
      for (let node: ts.Node | undefined = depth ? start.parent : call.parent; node; node = node.parent) {
        if (!isFunction(node)) continue;
        const fn = node, owner = fn.name ?? (ts.isVariableDeclaration(fn.parent) || ts.isPropertyAssignment(fn.parent) ? fn.parent.name
          : ts.isCallExpression(fn.parent) && ts.isVariableDeclaration(fn.parent.parent) ? fn.parent.parent.name : undefined);
        if (!owner || !ts.isIdentifier(owner) || !fn.parameters.length) continue;
        const callers = (callsByName.get(owner.text) ?? []).filter(item => functionOf(declarationOf(
          ts.isPropertyAccessExpression(item.expression) ? item.expression.name : item.expression)) === fn);
        if (!callers.length) continue;
        for (const caller of callers) {
          record(call, name, { fn, call: caller, outer: env }, generic ? answerOf(caller) : type, caller, depth + 1);
        }
        return;
      }
    }
    const file = site.getSourceFile();
    const { kinds, nullable } = type && name !== "staffFetch" ? kindsOf(type) : { kinds: ["any" as Kind], nullable: false };
    for (const method of verbs) for (const path of paths) {
      found.push({ file: relative(join(root, "src"), file.fileName).split(sep).join("/"), line: file.getLineAndCharacterOfPosition(site.getStart()).line + 1,
        method, path: path.replace(/\?.*$/, "").replace(/\{[^}]*\}/g, ANY), kinds, nullable });
    }
  };
  for (const calls of callsByName.values()) for (const call of calls) {
    const file = call.getSourceFile().fileName.replace(/\\/g, "/");
    if (/\/src\/lib\/api\//.test(file) && !/\/(tenant|requests)\.ts$/.test(file) || /\/src\/lib\/api\/requests\.ts$/.test(file)) continue;
    for (const name of transportsOf(call.expression)) {
      if (name === "staffFetch" && /\/src\/lib\/api\//.test(file)) continue; // the request functions themselves
      record(call, name, undefined, answerOf(call), call, 0);
    }
  }
  return found;
}
