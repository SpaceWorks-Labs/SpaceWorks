import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { downloadStaffFile } from "./requests";
import { addAuthExpiredListener, clearAccessToken, setAccessToken } from "./sessionTokens";

vi.mock("./authFreeze", () => ({
  freezeBeforeAuthMutation: vi.fn(), queuePrivacyFreeze: vi.fn(),
  suspendPushForRefresh: vi.fn(), resumePushAfterRefresh: vi.fn(),
}));
vi.mock("../telemetry/sessionFence", () => ({
  beforeSessionTransition: () => false, markSessionUnknown: vi.fn(),
}));

const path = "/admin/inventory/export";
const first = `x.${btoa(JSON.stringify({ user_id: "7", jti: "first" }))}.x`;
const renewed = `x.${btoa(JSON.stringify({ user_id: "7", jti: "renewed" }))}.x`;
const fetcher = vi.fn();
const makeUrl = vi.fn(() => "blob:inventory");
const revokeUrl = vi.fn();
const expired = vi.fn();

beforeEach(() => {
  vi.clearAllMocks();
  fetcher.mockReset();
  vi.stubGlobal("fetch", fetcher);
  vi.stubGlobal("URL", class extends URL {
    static createObjectURL = makeUrl;
    static revokeObjectURL = revokeUrl;
  });
  setAccessToken(first, "person");
});

afterEach(() => {
  void clearAccessToken("person");
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it("ID-16 refreshes an expired staff access token and downloads only the retried response", async () => {
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
  const file = new Response("Tool,Quantity\nDrill,5", { status: 200, headers: { "Content-Type": "text/csv" } });
  const blob = vi.spyOn(file, "blob");
  fetcher.mockResolvedValueOnce(Response.json({ code: "token_not_valid" }, { status: 401 }))
    .mockResolvedValueOnce(Response.json({ access: renewed })).mockResolvedValueOnce(file);

  await downloadStaffFile(path, "inventory.csv");

  expect(fetcher.mock.calls.map(([url]) => new URL(url).pathname)).toEqual([
    `/api/v1${path}`, "/api/v1/auth/refresh", `/api/v1${path}`,
  ]);
  expect(fetcher.mock.calls[2][1].headers.Authorization).toBe(`Bearer ${renewed}`);
  expect(blob).toHaveBeenCalledTimes(1);
  expect(makeUrl).toHaveBeenCalledTimes(1);
  expect(click).toHaveBeenCalledTimes(1);
  expect(revokeUrl).toHaveBeenCalledWith("blob:inventory");
});

it("ID-16 expires the session after a failed refresh without downloading an error response", async () => {
  const unsubscribe = addAuthExpiredListener(expired, "person");
  fetcher.mockResolvedValueOnce(Response.json({ code: "token_not_valid" }, { status: 401 }))
    .mockResolvedValueOnce(Response.json({ code: "invalid_token" }, { status: 401 }));
  try {
    await expect(downloadStaffFile(path, "inventory.csv")).rejects.toThrow("Download failed (401)");
    expect(expired).toHaveBeenCalledTimes(1);
    expect(fetcher).toHaveBeenCalledTimes(2);
    expect(makeUrl).not.toHaveBeenCalled();
  } finally { unsubscribe(); }
});
