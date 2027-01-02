import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { clearAccessToken, setAccessToken, setRuntimePublishableKey } from "./client";
import { giverRequest } from "../../features/donations/donationsApi";
import { mfaRequest } from "../../features/auth/mfaApi";
import { payLinkRequest } from "../../features/finance/financeApi";
import { outcomeUnknown } from "./errors";
import { apiGet, memberRequest, publicV1Request, staffRequest } from "./requests";

// Real Response objects on purpose: a mocked request function can resolve `undefined`, which the real parser
// could not, and that is how a shop guest came to see an error after the code had been mailed.
const OURS = { "X-Request-ID": "ref-1234" };
const answer = (body: BodyInit | null, status: number, headers: HeadersInit = OURS) =>
  vi.stubGlobal("fetch", vi.fn(async () => new Response(body, { status, headers })));
const failure = (request: Promise<unknown>) => request.then(() => "resolved", (error: unknown) => outcomeUnknown(error));

const clients = [
  ["public", (path: string, init?: RequestInit) => publicV1Request(path, init)],
  ["member", (path: string, init?: RequestInit) => memberRequest(path, init)],
  ["staff", (path: string, init?: RequestInit) => staffRequest(path, init)],
] as const;

describe.each(clients)("%s request function", (_name, request) => {
  beforeEach(() => { clearAccessToken(); setRuntimePublishableKey("pk"); });
  afterEach(() => { vi.unstubAllGlobals(); clearAccessToken(); setRuntimePublishableKey(""); });

  it.each([[204, null], [200, ""], [201, ""], [202, ""], [202, " \n"]])("a write answered %s with an empty body succeeds", async (status, body) => {
    answer(body, status);
    await expect(request("/thing/", { method: "POST", body: "{}" })).resolves.toBeUndefined();
  });

  it.each([[204, null], [200, ""]])("a read answered %s with an empty body is null, which React Query accepts", async (status, body) => {
    answer(body, status);
    await expect(request("/thing/")).resolves.toBeNull();
  });

  it("a normal body is still parsed", async () => {
    answer('{"id":7}', 200);
    await expect(request("/thing/")).resolves.toEqual({ id: 7 });
  });

  it.each(["GET", "POST"])("a broken body on %s is a lost answer", async method => {
    answer('{"id":', 200);
    expect(await failure(request("/thing/", { method }))).toBe(true);
  });

  it.each([["GET", 200], ["POST", 200], ["POST", 201], ["POST", 202]])(
    "an empty body on %s %s that did not come from our server is a lost answer", async (method, status) => {
      answer("", status, { "content-type": "text/html" });
      expect(await failure(request("/thing/", { method }))).toBe(true);
    });

  it("a refusal with an empty body is still a refusal", async () => {
    answer("", 400);
    await expect(request("/thing/", { method: "POST" })).rejects.toMatchObject({ status: 400 });
  });
});

it("a signed-in public read that comes back empty is null and is not repeated anonymously", async () => {
  setAccessToken("access");
  answer("", 200);
  await expect(publicV1Request("/thing/")).resolves.toBeNull();
  expect(fetch).toHaveBeenCalledTimes(1);
  vi.unstubAllGlobals();
  clearAccessToken();
});

it("the plain read used by the old public API accepts an empty body too", async () => {
  answer("", 200);
  await expect(apiGet("/thing")).resolves.toBeNull();
  vi.unstubAllGlobals();
});

// These call fetch themselves. A sign-in page of a proxy once read as `{}`: a pay link, a gift or a sign-in with no fields.
describe.each([
  ["pay link", (method: string) => payLinkRequest("x/", { method })],
  ["giving", (method: string) => giverRequest("/x/", { method })],
  ["sign-in check", () => mfaRequest("/x/", {})],
] as const)("%s", (_name, call) => {
  beforeEach(() => clearAccessToken());
  afterEach(() => vi.unstubAllGlobals());

  it.each([["a web page", "<html>Sign in</html>"], ["nothing", ""]])("%s from a proxy is a lost answer", async (_what, body) => {
    answer(body, 200, { "content-type": "text/html" });
    expect(await failure(call("POST"))).toBe(true);
  });
  it("our own empty 202 is a success and our JSON is read", async () => {
    answer("", 202);
    await expect(call("POST")).resolves.toBeUndefined();
    answer('{"id":7}', 200);
    await expect(call("POST")).resolves.toEqual({ id: 7 });
  });
  it("a refusal without JSON is still a refusal", async () => {
    answer("<html>", 502);
    await expect(call("POST")).rejects.toMatchObject({ status: 502 });
  });
});

describe("the answer to a repeated Idempotency-Key (stock-once-r2 F1)", () => {
  beforeEach(() => { clearAccessToken(); setRuntimePublishableKey("pk"); });
  afterEach(() => { vi.unstubAllGlobals(); clearAccessToken(); setRuntimePublishableKey(""); });
  const again = { ...OURS, "Idempotency-Replayed": "2026-12-21T09:30:00+00:00" };

  it("is told apart from a booking only for a screen that asks for it", async () => {
    answer('{"id":7}', 200, again);
    await expect(staffRequest("/thing/", { method: "POST", repeatIsError: true })).rejects.toMatchObject({
      name: "AlreadySavedError", savedAt: "2026-12-21T09:30:00+00:00" });
    answer('{"id":7}', 200, again);
    await expect(staffRequest("/thing/", { method: "POST" })).resolves.toEqual({ id: 7 });
    answer('{"id":7}', 200);
    await expect(staffRequest("/thing/", { method: "POST", repeatIsError: true })).resolves.toEqual({ id: 7 });
  });
});
