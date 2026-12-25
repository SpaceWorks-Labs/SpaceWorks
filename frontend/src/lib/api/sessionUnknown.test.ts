import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { addAuthExpiredListener, getAccessToken, setAccessToken, clearAccessToken, staffFetch } from "./client";
import { isRetryable, SESSION_UNKNOWN } from "./errors";
import { withOptionalSession } from "./optionalSession";
import { refreshAccessToken, refreshUnreachable } from "./sessionTokens";

const token = `header.${btoa(JSON.stringify({ user_id: 1 }))}.signature`;
const answers = { refresh: () => new Response("{}", { status: 503 }) as Response | Promise<never> };
beforeEach(() => {
  clearAccessToken("person"); setAccessToken(token, "person");
  vi.stubGlobal("fetch", vi.fn(async (url: string) => String(url).endsWith("/auth/refresh") ? answers.refresh()
    : new Response(JSON.stringify({ detail: "expired", code: "token_not_valid" }), { status: 401 })));
});
afterEach(() => { vi.unstubAllGlobals(); });

// screens-08-r2 F1: "refused" and "could not reach the server" are told apart where the refresh happens.
describe("a refresh that nobody answered", () => {
  it.each([
    ["no response", () => Promise.reject(new TypeError("Failed to fetch")), true],
    ["429", () => new Response("{}", { status: 429 }), true],
    ["503", () => new Response("{}", { status: 503 }), true],
    ["200 from a captive portal", () => new Response("<html>", { status: 200 }), true],
    ["401", () => new Response("{}", { status: 401 }), false],
    ["403", () => new Response("{}", { status: 403 }), false],
  ])("%s", async (_name, refresh, unreachable) => {
    answers.refresh = refresh as typeof answers.refresh;
    expect(await refreshAccessToken("person")).toBe(false);
    expect(refreshUnreachable("person")).toBe(unreachable);
  });

  it("keeps the session and gives a retryable error instead of the 401", async () => {
    answers.refresh = () => new Response("{}", { status: 503 });
    const expired = vi.fn();
    const stop = addAuthExpiredListener(expired, "person");
    const error = await staffFetch("/auth/me", {}, false, "person").catch((reason: unknown) => reason);
    stop();
    expect(error).toMatchObject({ code: SESSION_UNKNOWN });
    expect(isRetryable(error)).toBe(true);
    expect(getAccessToken("person")).toBe(token);
    expect(expired).not.toHaveBeenCalled();
  });

  it("still ends the session when the server refuses it", async () => {
    answers.refresh = () => new Response("{}", { status: 401 });
    expect((await staffFetch("/auth/me", {}, false, "person")).status).toBe(401);
    expect(getAccessToken("person")).toBe("");
  });

  it("still shows a public page to everyone", async () => {
    answers.refresh = () => new Response("{}", { status: 503 });
    const anonymous = vi.fn(async () => "public");
    const authenticated = () => staffFetch("/public/lab", {}, false, "person").then(() => "personal");
    expect(await withOptionalSession(authenticated, anonymous)).toBe("public");
  });
});
