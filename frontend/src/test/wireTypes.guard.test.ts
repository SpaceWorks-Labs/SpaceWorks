import { join, resolve } from "node:path";
import { describe, expect, it } from "vitest";
import baseline from "./wireTypes.baseline.json";
import { REQUESTS, WireTypes } from "./wireTypes";
import { differences } from "./wireTypesBaseline";

// Decision 2279 (api-contract, "A lasting check"): the type of a server answer comes from `src/generated/api.ts`
// (narrowed with `Refine<>`), so a field the server does not send fails to compile. The baseline holds, per file, the
// calls that still use a hand-written type, the hand-written fields behind them (their number and a hash of their names)
// and the calls that take the answer as `unknown` because a reader checks it. It is exact: never raise a number,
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
  // api-contract-r3 F3: the ways round it that counted nothing.
  ["a cast on a later line", `${WRONG}export async function load() { const a = await staffRequest<unknown>("/x"); return a as Wrong; }`],
  ["a cast in a reader function", `${WRONG}const read = (answer: unknown) => answer as Wrong;\nexport const load = async () => read(await staffRequest<unknown>("/x"));`],
  ["a cast in `then`", `${WRONG}export const load = () => staffRequest<unknown>("/x").then(a => a as Wrong);`],
  ["a mapped type with written keys", `export const load = () => staffRequest<{ [K in "never_sent"]: string }>("/x");`],
  ["a Record with written keys", `export const load = () => staffRequest<Record<"never_sent", string>>("/x");`],
  ["a Record whose keys have a name", `type Keys = "never_sent" | "other";\nexport const load = () => staffRequest<Record<Keys, string>>("/x");`],
  ["the type of a sample", `const sample = { never_sent: "" };\nexport const load = () => staffRequest<typeof sample>("/x");`],
  ["the type a function returns", `const make = () => ({ never_sent: "" });\nexport const load = () => staffRequest<ReturnType<typeof make>>("/x");`],
  ["a conditional type", `${WRONG}type Either<T> = T extends string ? Wrong : never;\nexport const load = () => staffRequest<Either<"a">>("/x");`],
  ["the cast of a plain body", `${WRONG}export const load = async () => (await (await fetch("/x")).json()) as Wrong;`],
  ["the annotation of a plain body", `${WRONG}export async function load() { const body: Wrong = await (await fetch("/x")).json(); return body; }`],
  ["a cache entry", `${WRONG}export const keep = (client: { setQueryData<T>(key: string[], value: unknown): T }) => { client.setQueryData<Wrong>(["x"], {}); };`],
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
      export async function four() { await staffRequest("/x", { method: "POST" }); }`)).toEqual({ calls: {}, fields: {}, unknown: { "features/newScreen.ts": 1 } });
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

  it("refuses a field that was only renamed", () => {
    const after = count(text, REQUESTS, "export type H = { also_never_sent: string };");
    expect(differences(after, before)).toEqual([expect.stringContaining("features/newScreenTypes.ts: a hand-written field was renamed")]);
  });

  it("refuses a new answer taken as `unknown`", () => {
    const after = count(`${text}\nexport const two = () => staffRequest<unknown>("/x");`);
    expect(differences(after, before)).toEqual([expect.stringContaining("features/newScreen.ts: 1 answers taken as `unknown`, 0 allowed")]);
  });

  it("refuses a request function that is no longer known, instead of counting nothing", () => {
    const blind = count(text, REQUESTS.filter(name => name !== "staffRequest"));
    expect(differences(blind, before)).toEqual(expect.arrayContaining([expect.stringContaining("features/newScreen.ts: 0 hand-typed calls, the baseline still says 1")]));
  });
});
