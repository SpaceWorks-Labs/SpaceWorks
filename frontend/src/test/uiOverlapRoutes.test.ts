import { readFileSync, readdirSync } from "node:fs";
import { join, relative } from "node:path";
import ts from "typescript";
import { describe, expect, it } from "vitest";

import { programmeExclusions } from "../../e2e/ui-overlap/memberRoutes";
import { exclusions, groups } from "../../e2e/ui-overlap/routes";
import { eventAddonPaths, eventPayoutPaths, prizePaths } from "../features/events/eventAddons/routeNames";
import { programmeAccountPaths, programmeRoutePaths } from "../features/events/programme/routeNames";
import { MEMBER_TABS } from "../features/members/MemberPortalTabs";
import { STAFF_TAB_KEYS } from "../features/staff/staffAccess";
import { staffPathState } from "../features/staff/staffTabs";
import { SRC } from "./census/source.census-D12";

const src = SRC;
const mappedPaths: Readonly<Record<string, readonly string[]>> = {
  programmeRoutePaths, programmeAccountPaths, eventAddonPaths, eventPayoutPaths, prizePaths,
};
const manualRouteFiles = new Set(["App.tsx", "AppRoutes.tsx"]);
const programmePage = "features/events/programme/EventProgrammePage.tsx";

function* candidates(dir: string): Generator<string> {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory() && !/^(test|__tests__|__conditions__|generated)$/.test(entry.name)) yield* candidates(path);
    if (entry.isFile() && entry.name.endsWith(".tsx") && !/\.(test|spec|dev)\.tsx$/.test(entry.name)) yield path;
  }
}

function routeSource(path: string, text = readFileSync(path, "utf8")) {
  return ts.createSourceFile(path, text, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
}

function stringArray(node: ts.Expression): readonly string[] | undefined {
  if (ts.isIdentifier(node)) return mappedPaths[node.text];
  if (ts.isArrayLiteralExpression(node) && node.elements.every(ts.isStringLiteral)) {
    return node.elements.filter(ts.isStringLiteral).map(element => element.text);
  }
  return undefined;
}

function findMappedPaths(node: ts.Node, variable: string): readonly string[] {
  for (let parent = node.parent; parent; parent = parent.parent) {
    if (!ts.isArrowFunction(parent) || !parent.parameters.some(parameter => parameter.name.getText() === variable)) continue;
    const call = parent.parent;
    if (ts.isCallExpression(call) && ts.isPropertyAccessExpression(call.expression)
      && ["map", "flatMap"].includes(call.expression.name.text)) {
      const paths = stringArray(call.expression.expression);
      if (paths) return paths;
    }
  }
  throw new Error(`Unresolved route map for ${node.getText()} in ${node.getSourceFile().fileName}`);
}

function expandPath(value: ts.JsxAttributeValue | undefined): readonly string[] {
  if (value && ts.isStringLiteral(value)) return [value.text];
  const expr = value && ts.isJsxExpression(value) ? value.expression : undefined;
  if (expr && (ts.isStringLiteral(expr) || ts.isNoSubstitutionTemplateLiteral(expr))) return [expr.text];
  if (expr && ts.isIdentifier(expr)) return findMappedPaths(expr, expr.text);
  if (expr && ts.isTemplateExpression(expr)) {
    return expr.templateSpans.reduce<string[]>((prefixes, span) =>
      prefixes.flatMap(prefix => findMappedPaths(span, span.expression.getText()).map(part => prefix + part + span.literal.text)),
    [expr.head.text]);
  }
  throw new Error(`Unresolved Route path ${value?.getText() ?? "(empty)"} in ${value?.getSourceFile().fileName}`);
}

function githubCallbackPath(): string {
  const source = routeSource(join(src, "features/auth/GithubAppCallbackPage.tsx"));
  for (const statement of source.statements) {
    if (!ts.isVariableStatement(statement)) continue;
    for (const declaration of statement.declarationList.declarations) {
      if (declaration.name.getText() === "GITHUB_APP_CALLBACK_PATH"
        && declaration.initializer && ts.isStringLiteral(declaration.initializer)) return declaration.initializer.text;
    }
  }
  throw new Error("GitHub callback path could not be read from GithubAppCallbackPage.tsx");
}

function routerInventory() {
  const root = new Set<string>();
  const programme = new Set<string>();
  for (const file of candidates(src)) {
    const path = relative(src, file).replace(/\\/g, "/");
    const source = readFileSync(file, "utf8");
    if (!source.includes("<Route") && !manualRouteFiles.has(path)) continue;
    const routes = path === programmePage ? programme : root;
    function walk(node: ts.Node) {
      if ((ts.isJsxSelfClosingElement(node) || ts.isJsxOpeningElement(node)) && node.tagName.getText() === "Route") {
        for (const prop of node.attributes.properties) {
          if (!ts.isJsxAttribute(prop)) continue;
          if (prop.name.getText() === "path") expandPath(prop.initializer).forEach(pattern => routes.add(pattern));
          if (prop.name.getText() === "index") routes.add("(index)");
        }
      }
      // App also dispatches some screens before it renders AppRoutes.
      if (manualRouteFiles.has(path) && ts.isBinaryExpression(node)
        && node.operatorToken.kind === ts.SyntaxKind.EqualsEqualsEqualsToken
        && /^(location\.)?pathname$/.test(node.left.getText())) {
        if (ts.isStringLiteral(node.right)) root.add(node.right.text);
        else if (node.right.getText() === "GITHUB_APP_CALLBACK_PATH") root.add(githubCallbackPath());
        else throw new Error(`Unresolved pathname branch in ${path}: ${node.getText()}`);
      }
      ts.forEachChild(node, walk);
    }
    walk(routeSource(file, source));
  }
  return { root, programme };
}

const screens = groups.flatMap(group => [...group.screens]);
const cataloguedPaths = new Set(screens.flatMap(screen => screen.patterns ?? [screen.path.split(/[?#]/)[0]]));
const excludedPaths = new Set(exclusions.flatMap(exclusion => exclusion.paths ?? []));

describe("UI overlap inventory", () => {
  it("runs the hosted and standalone routes in their required Playwright projects", () => {
    const pathsFor = (project: "managed" | "utility") => screens
      .filter(screen => screen.project === project).map(screen => screen.path).sort();
    expect(pathsFor("utility")).toEqual(["/__test/charts", "/control/"]);
    expect(pathsFor("managed")).toEqual([
      "/admin/platform?section=stripe", "/hosting", "/hosting/invite#token=:hostingInviteToken",
      "/hosting/request#token=:hostingRequestToken", "/m/:slug/admin/settings/hosting",
    ]);
    expect(exclusions).toEqual([]);
    expect(programmeExclusions).toEqual([]);
  });

  it("lists every root or programme router path, or gives an explicit reason", () => {
    const { root, programme } = routerInventory();
    const coveredProgramme = new Set(screens.flatMap(screen => screen.programmePath ? [screen.programmePath] : []));
    const excludedProgramme = new Set(programmeExclusions.flatMap(exclusion => exclusion.paths ?? []));
    const knownProgramme = new Set([...coveredProgramme, ...excludedProgramme]);
    expect([...root].filter(path => !cataloguedPaths.has(path) && !excludedPaths.has(path)).sort()).toEqual([]);
    expect([...programme].filter(path => !knownProgramme.has(path)).sort()).toEqual([]);
    expect([...knownProgramme].filter(path => !programme.has(path)).sort()).toEqual([]);
    expect([...excludedPaths].filter(path => cataloguedPaths.has(path)).sort()).toEqual([]);
    expect([...excludedProgramme].filter(path => coveredProgramme.has(path)).sort()).toEqual([]);
    for (const exclusion of [...exclusions, ...programmeExclusions]) expect(exclusion.reason.trim()).not.toBe("");
  });

  it("covers the sponsor drawer, the hosted status page, the station and machine bookings", () => {
    expect(screens.find(screen => screen.name === "Manage event sponsors")?.path)
      .toBe("/m/:slug/admin/events?event=:sponsorEventId&eventTab=settings");
    expect(cataloguedPaths.has("/hosting/request")).toBe(true);
    expect(screens.find(screen => screen.name === "Staff notifications")?.overlay?.open).toBe("Send announcement");
    expect(screens.find(screen => screen.name === "Preview space module data")?.auth).toBe("platform");
    expect(cataloguedPaths.has("/m/:slug/event-check-in/:stationToken")).toBe(true);
    expect(screens.find(screen => screen.name === "Machine-time bookings")?.path)
      .toBe("/m/:slug/admin/machines?view=machine-bookings");
  });

  it("lists all staff access keys and uses their canonical destinations", () => {
    const listed = new Set(screens.flatMap(screen => screen.staffTab ? [screen.staffTab] : []));
    const excluded = new Set(exclusions.flatMap(exclusion => exclusion.staffTabs ?? []));
    expect(STAFF_TAB_KEYS.filter(key => !listed.has(key) && !excluded.has(key))).toEqual([]);
    expect([...listed, ...excluded].filter(key => !STAFF_TAB_KEYS.includes(key))).toEqual([]);
    for (const screen of screens) {
      if (screen.staffTab) expect(staffPathState(screen.path.split("?")[0], screen.auth === "handover").tab, screen.path).toBe(screen.staffTab);
    }
  });

  it("lists every member portal tab", () => {
    expect(groups.find(group => group.name === "member")?.screens.flatMap(screen => screen.memberTab ? [screen.memberTab] : [])
      .filter((key, index, keys) => keys.indexOf(key) === index).sort()).toEqual([...MEMBER_TABS].sort());
  });
});
