// @vitest-environment node
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { beforeAll, describe, expect, it } from "vitest";

import { describeAnswers, mismatch, type ApiDescription } from "./apiAnswerShapes";
import { listApiCalls, type ApiCall } from "./apiCallShapes";

/**
 * Decision 2215: every client call expects the kind of answer (list, page, one object, nothing) that the API
 * description promises. Component tests mock the request functions, so a wrong expectation is invisible there.
 * `backend/tests/api_r2/test_answer_shapes.py` holds the description to what the views really return.
 *
 * Calls the description does not list (a stale snapshot, a path built at run time) are skipped, not failed.
 */
const REVIEWED: Record<string, string> = {
  "features/staff/panels/AuditLog.tsx GET /admin/makerspace/*/audit-verifications": "asks only whether it is allowed; the answer is not read",
  "features/staff/panels/machine/adapters/adaptersApi.ts GET /admin/makerspace/*/adapter-credentials": "always sends `page`, which answers a page",
  "features/machine-jobs/api.ts GET /member/machine-jobs": "always sends `page`, which answers a page",
};

/**
 * Paths whose answer, or its description, changed after the committed snapshot was made; each was compared with a
 * freshly generated description on 2026-12-24. Empty this list when `openapi-schema.json` is regenerated.
 */
const AWAITING_SNAPSHOT = new Set([
  "/admin/card-designs/*/asset-library", "/admin/card-designs/*/holders", "/admin/events/*/judge-assignments/",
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
  expect(calls.filter(call => answersFor(call).length).length / calls.length).toBeGreaterThan(0.9);
});

it("expects from every endpoint the kind of answer it gives", () => {
  const wrong = calls.flatMap(call => {
    const found = answersFor(call).map(operation => mismatch(call, operation.kinds));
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
