import { join, resolve } from "node:path";
import { describe, expect, it } from "vitest";
import baseline from "./wireTypes.baseline.json";
import { differences, REQUESTS, WireTypes } from "./wireTypes";

// Decision 2279 (api-contract, "A lasting check"): the type of a server answer comes from `src/generated/api.ts`
// (narrowed with `Refine<>`), so a field the server does not send fails to compile. The baseline holds, per file, the
// calls that still use a hand-written type and the hand-written fields behind them. It is exact: never raise a number,
// and lower it with the change that removes a call or a field. `WIRE_TYPES_REPORT=1` prints the present counts; count
// them on a clean checkout, because another person's unfinished edit is not part of your commit.
const SRC = resolve(__dirname, "..");

it("types every new server answer from the generated API, and only ever shrinks the list of old ones", () => {
  const types = new WireTypes(SRC);
  const found = types.scan();
  if (process.env.WIRE_TYPES_REPORT) process.stdout.write(`WIRE_TYPES ${JSON.stringify(found)}\n`);
  // A request function that was renamed would count nothing: name it here before anything else.
  const defined = new Set(types.files().flatMap(path => [...types.load(path)?.functions.keys() ?? []]));
  expect(REQUESTS.filter(name => !defined.has(name))).toEqual([]);
  expect(differences(found, baseline)).toEqual([]);
}, 120_000);

const NEW = join(SRC, "features", "newScreen.ts");
const HAND = join(SRC, "features", "newScreenTypes.ts");
const BARREL = join(SRC, "features", "newScreenBarrel.ts");
const HEAD = `import { staffRequest } from "../lib/api";\nimport { usePrivateQuery } from "./events/stagedForms/privateQueries";\n`;
/** What the guard counts for a new file, beside a file of hand-written types and one that only passes them on. */
function count(text: string, requests = REQUESTS, hand = "export type H = { never_sent: string };") {
  const types = new WireTypes(SRC, requests);
  types.load(HAND, hand);
  types.load(BARREL, `export * from "./newScreenTypes";`);
  types.load(NEW, HEAD + text);
  return types.scan([join(SRC, "features", "events", "stagedForms", "privateQueries.ts"), HAND, BARREL, NEW]);
}
const WRONG = "type Wrong = { never_sent: string };\n";
const CASES: [string, string][] = [
  ["a request function", `${WRONG}export const load = () => staffRequest<Wrong>("/x");`],
  ["a wrapper of another file", `${WRONG}export const useIt = () => usePrivateQuery<Wrong>(["x"], "/x");`],
  ["the file's own wrapper", `${WRONG}const post = <T,>(path: string) => staffRequest<T>(path, { method: "POST" });\nexport const load = () => post<Wrong>("/x");`],
  ["a namespace import", `import * as Hand from "./newScreenTypes";\nexport const load = () => staffRequest<Hand.H>("/x");`],
  ["a type passed on with export *", `import type { H } from "./newScreenBarrel";\nexport const load = () => staffRequest<H>("/x");`],
  ["an annotated function", `${WRONG}export const load = (): Promise<Wrong> => staffRequest("/x");`],
  ["a cast", `${WRONG}export const load = () => staffRequest("/x") as Promise<Wrong>;`],
  ["an import that cannot be followed", `import type { Gone } from "./not-there";\nexport const load = () => staffRequest<Gone>("/x");`],
  ["an answer without any type", `export const load = () => staffRequest("/x");`],
  ["a method that sends a request", `${WRONG}class Session { send<T>(path: string) { return staffRequest<T>(path); } }\nexport const load = (session: Session) => session.send<Wrong>("/x");`],
];

describe("a hand-written type is counted", () => {
  it.each(CASES)("through %s", (_name, text) => {
    expect(count(text).calls).toEqual({ "features/newScreen.ts": 1 });
  });

  it("but not a generated type, a checked `unknown`, or a command whose answer nobody reads", () => {
    expect(count(`import type { ProgrammeTicket } from "../generated/api";\nimport * as Api from "../generated/api";
      export const one = () => staffRequest<ProgrammeTicket[]>("/x");
      export const two = () => staffRequest<Api.ProgrammeTicket>("/x");
      export const three = () => staffRequest<unknown>("/x");
      export async function four() { await staffRequest("/x", { method: "POST" }); }`)).toEqual({ calls: {}, fields: {} });
  });
});

describe("the baseline is exact", () => {
  const text = `import type { H } from "./newScreenTypes";\nexport const load = () => staffRequest<H>("/x");`;
  const before = count(text);

  it("refuses a field added to a type that is already hand-written", () => {
    const after = count(text, REQUESTS, "export type H = { never_sent: string; another: { deep: string } };");
    expect(after.calls).toEqual(before.calls);
    expect(differences(after, before)).toEqual([expect.stringContaining("features/newScreenTypes.ts: 3 hand-written fields of server answers, 1 allowed")]);
  });

  it("refuses a request function that is no longer known, instead of counting nothing", () => {
    const blind = count(text, REQUESTS.filter(name => name !== "staffRequest"));
    expect(differences(blind, before)).toEqual(expect.arrayContaining([expect.stringContaining("features/newScreen.ts: 0 hand-typed calls, the baseline still says 1")]));
  });
});
