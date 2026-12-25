// @vitest-environment node
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterAll, beforeAll, describe, expect, it } from "vitest";

import baseline from "./apiCallShapes.baseline.json";
import { describeAnswers, mismatch, unreadable, withoutRoute, type ApiDescription } from "./apiAnswerShapes";
import { listApiCalls, type ApiCall } from "./apiCallShapes";

/**
 * Decision 2215: every client call expects the kind of answer (list, page, one object, nothing) that the API
 * description promises. Component tests mock the request functions, so a wrong expectation is invisible there.
 * `backend/tests/api_r2/test_answer_shapes.py` holds the description to what the views really return.
 *
 * A call to an address or method no route has fails too: that is a typing error, a doubled `/api/v1` or a removed
 * route. `apiCallShapes.baseline.json` holds what cannot be compared yet, and may only shrink:
 * - `noRoute`: "METHOD path" and why (mostly routes newer than the committed snapshot; empty those when it is regenerated);
 * - `unreadable`: calls whose address, or the part that picks the route, is only known at run time;
 * - `untyped`: how many calls promise no type (`any`, `unknown`, a raw response).
 */
const REVIEWED: Record<string, string> = {
  "features/staff/panels/AuditLog.tsx GET /admin/makerspace/*/audit-verifications": "asks only whether it is allowed; the answer is not read",
  "features/staff/panels/machine/adapters/adaptersApi.ts GET /admin/makerspace/*/adapter-credentials": "always sends `page`, which answers a page",
  "features/machine-jobs/api.ts GET /member/machine-jobs": "always sends `page`, which answers a page",
  "features/staff/handover/lostAnswer.ts GET /admin/makerspace/*/active-loans": "a page; reads only `results`, which it lets be missing",
};

/**
 * Paths whose answer, or its description, changed after the committed snapshot was made; each was compared with a
 * freshly generated description on 2026-12-24. Empty this list when `openapi-schema.json` is regenerated.
 */
const AWAITING_SNAPSHOT = new Set([
  "/admin/card-designs/*/asset-library", "/admin/card-designs/*/holders", "/admin/events/*/judge-assignments/",
  "/admin/events/*/eligible-members/",
  "/admin/id-programmes/*/cards", "/admin/makerspace/*/consumables", "/admin/makerspace/*/hosting-invoices",
  "/admin/makerspace/*/kiosk-stations/", "/admin/makerspace/*/payments/area-queue",
  "/admin/makerspaces/*/card-templates", "/admin/makerspaces/*/erasure-requests",
  "/admin/makerspaces/*/invitation-requests", "/admin/makerspaces/*/machine-service/requests",
  "/admin/makerspaces/*/machine-service/typed-manual-usage", "/admin/makerspaces/*/machine-sessions",
  "/admin/makerspaces/*/member-import-reviews",
  "/admin/makerspaces/*/member-cards", "/admin/makerspaces/*/memberships", "/admin/makerspaces/*/my-jobs",
  "/admin/makerspaces/*/shop/cash-sessions/", "/admin/makerspaces/*/shop/movements/",
  "/admin/makerspaces/*/shop/products/", "/admin/makerspaces/*/staff-cards", "/admin/shop/orders/*/receipt/",
  "/auth/devices", "/member/makerspaces/*/guest-passes", "/public/m/*/shop/products/",
]);

let calls: ApiCall[] = [];
let answersFor: ReturnType<typeof describeAnswers>;
beforeAll(() => {
  calls = listApiCalls(process.cwd());
  answersFor = describeAnswers(JSON.parse(readFileSync(join(process.cwd(), "openapi-schema.json"), "utf8")) as ApiDescription);
}, 300_000);

it("finds the calls, so an empty list can never pass for a clean one", () => {
  expect(calls.length).toBeGreaterThan(1500);
  const readable = calls.filter(call => !unreadable(call, answersFor));
  expect(readable.length / calls.length).toBeGreaterThan(0.85);
  expect(readable.filter(call => answersFor(call).length).length / readable.length).toBeGreaterThan(0.9);
});

const sorted = (values: string[]) => [...new Set(values)].sort();
it("calls only addresses and methods the API has", () => {
  const found = sorted(withoutRoute(calls, answersFor).map(call => `${call.method} ${call.path}`));
  const reviewed = Object.keys(baseline.noRoute);
  const where = (key: string) => calls.filter(call => `${call.method} ${call.path}` === key).map(call => `${call.file}:${call.line}`)[0];
  expect(found.filter(key => !reviewed.includes(key)).map(key => `${key} (${where(key)})`), "no such route: correct the address, or list it with a reason when the snapshot is older").toEqual([]);
  expect(reviewed.filter(key => !found.includes(key)), "now fine: remove from noRoute").toEqual([]);
});

it("lists the calls it cannot check, and the list only shrinks", () => {
  const found = sorted(calls.filter(call => unreadable(call, answersFor)).map(call => `${call.file} ${call.method} ${call.path}`));
  expect(found.filter(key => !baseline.unreadable.includes(key)), "write the address so that it can be read, e.g. a template in the call").toEqual([]);
  expect(baseline.unreadable.filter(key => !found.includes(key)), "readable now: remove from unreadable").toEqual([]);
  expect(calls.filter(call => call.kinds.includes("any")).length, "give the new call the type of its answer").toBeLessThanOrEqual(baseline.untyped);
});

it("expects from every endpoint the kind of answer it gives", () => {
  const wrong = calls.flatMap(call => {
    const found = (unreadable(call, answersFor) ? [] : answersFor(call)).map(operation => mismatch(call, operation.kinds));
    return found.length && found.every(Boolean) ? [{ call, key: `${call.file} ${call.method} ${call.path}`, why: found[0] }] : [];
  });
  const open = wrong.filter(({ call, key }) => !REVIEWED[key] && !AWAITING_SNAPSHOT.has(call.path));
  expect([...new Set(open.map(({ call, key, why }) => `${key} (line ${call.line}): ${why}`))]).toEqual([]);
  // An exception that is no longer needed would hide the next mistake on that path.
  const needed = new Set(wrong.flatMap(({ call, key }) => [key, call.path]));
  expect([...Object.keys(REVIEWED), ...AWAITING_SNAPSHOT].filter(entry => !needed.has(entry)), "remove these exceptions").toEqual([]);
});

describe("the comparison", () => {
  const call = (kinds: ApiCall["kinds"], nullable = false): ApiCall => ({ file: "", line: 1, method: "GET", path: "/", kinds, nullable });
  it.each([
    ["a list read from a page", call(["array"]), ["page"]],
    ["a page read from a list", call(["page"]), ["array"]],
    ["a page read from results without a count", call(["page"]), ["results"]],
    ["one object read from a list", call(["object"]), ["array"]],
    ["an object that may be missing", call(["object"]), ["object", "empty"]],
  ] as const)("refuses %s", (_name, item, server) => { expect(mismatch(item, [...server])).toContain("the server answers"); });
  it.each([
    ["the same kind", call(["page"]), ["page"]],
    ["results read from a page", call(["results"]), ["page"]],
    ["a type that allows the empty answer", call(["object"], true), ["object", "empty"]],
    ["a call that ignores the answer", call(["empty"]), ["object"]],
  ] as const)("accepts %s", (_name, item, server) => { expect(mismatch(item, [...server])).toBeNull(); });
});

describe("the reader, on a small project with one call per case", () => {
  let root = "";
  let found: ApiCall[] = [];
  const answers = describeAnswers({ components: { schemas: {} }, paths: Object.fromEntries([
    ["/api/v1/loans", ["get"]], ["/api/v1/assets/{id}", ["patch"]], ["/api/v1/rooms/{id}/book/", ["post"]], ["/api/v1/lists/{kind}", ["get"]],
  ].map(([path, methods]) => [path, Object.fromEntries((methods as string[]).map(method => [method, { responses: { 200: { content: { "application/json": { schema: { type: "object" } } } } } }]))])) } as ApiDescription);
  const lines = (list: ApiCall[]) => [...list].sort((a, b) => a.line - b.line).map(call => `${call.line} ${call.method} ${call.path}`);
  beforeAll(() => {
    root = mkdtempSync(join(tmpdir(), "api-calls-"));
    mkdirSync(join(root, "src"));
    writeFileSync(join(root, "tsconfig.json"), JSON.stringify({ compilerOptions: { target: "es2022", module: "esnext", moduleResolution: "bundler", strict: true, types: [] }, include: ["src"] }));
    writeFileSync(join(root, "src", "client.ts"), `export async function staffRequest<T>(path: string, init?: { method?: string }): Promise<T> { return [path, init] as T; }
export async function staffFetch(path: string): Promise<{ json(): Promise<unknown> }> { return { json: async () => path }; }`);
    writeFileSync(join(root, "src", "screen.ts"), `import { staffFetch, staffRequest, staffRequest as renamed } from "./client";
type Loan = { id: number };
const BOOK = "/api/v1/rooms/{id}/book/";
const fill = (path: string, ids: Record<string, number>) => Object.entries(ids).reduce((value, [key, id]) => value.replace("{" + key + "}", String(id)), path.replace("/api/v1", ""));
export const good = () => staffRequest<Loan>("/loans");
export const typo = () => staffRequest<Loan>("/loanz");
export const doubled = () => staffRequest<Loan>("/api/v1/loans");
export const wrongMethod = (id: number) => staffRequest<Loan>(\`/assets/\${id}\`);
export const alias = () => renamed<Loan>("/renamed-typo");
export const template = (id: number) => staffRequest<Loan>(fill(BOOK, { id }), { method: "POST" });
export const unknownPath = (path: string) => staffRequest<Loan>(path);
export const untyped = () => staffRequest("/loans");
export const raw = async () => (await staffFetch("/loans")).json();
export const label = (id: number) => id.toString() + id.toLocaleString();
export const wordForId = () => staffRequest<Loan>("/assets/typo", { method: "PATCH" });
export const noSlash = (id: number) => staffRequest<Loan>(\`/rooms/\${id}/book\`, { method: "POST" });
export const extraSlash = () => staffRequest<Loan>("/loans/");
export const anyAction = (id: number, action: string) => staffRequest<Loan>(\`/rooms/\${id}/\${action}/\`, { method: "POST" });
export const anyEnd = (id: number, end: string) => staffRequest<Loan>(\`/rooms/\${id}/\${end}\`, { method: "POST" });
export const wordForKind = () => staffRequest<Loan>("/lists/open");`);
    found = listApiCalls(root);
  }, 60_000);
  afterAll(() => rmSync(root, { recursive: true, force: true }));

  it("refuses a missing route, a doubled prefix, a wrong method, a renamed import, a word for an id and a wrong slash at the end", () => {
    expect(lines(withoutRoute(found, answers))).toEqual(["6 GET /loanz", "7 GET /api/v1/loans", "8 GET /assets/*", "9 GET /renamed-typo",
      "15 PATCH /assets/typo", "16 POST /rooms/*/book", "17 GET /loans/"]);
  });
  it("reads a route template that is filled in", () => {
    expect(lines(found)).toContain("10 POST /rooms/*/book/");
  });
  it("lists the address it cannot know and the answers without a type", () => {
    expect(lines(found.filter(call => unreadable(call, answers)))).toEqual(["11 GET *", "18 POST /rooms/*/*/", "19 POST /rooms/*/*"]);
    expect(found.filter(call => call.kinds.includes("any")).map(call => call.line)).toEqual([12, 13]);
  });
  it("does not take toString for a call", () => {
    expect(found.map(call => call.line)).not.toContain(14);
    expect(found).toHaveLength(15);
  });
});
