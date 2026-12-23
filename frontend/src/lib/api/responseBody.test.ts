import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { clearAccessToken, setAccessToken, setRuntimePublishableKey } from "./client";
import { apiGet, memberRequest, publicV1Request, staffRequest } from "./requests";

// Real Response objects on purpose: a mocked request function can resolve `undefined`, which the real parser
// could not, and that is how a shop guest came to see an error after the code had been mailed.
const answer = (body: BodyInit | null, status: number) => vi.stubGlobal("fetch", vi.fn(async () => new Response(body, { status })));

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

  it.each(["GET", "POST"])("a broken body on %s is still an error", async method => {
    answer('{"id":', 200);
    await expect(request("/thing/", { method })).rejects.toBeInstanceOf(SyntaxError);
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
