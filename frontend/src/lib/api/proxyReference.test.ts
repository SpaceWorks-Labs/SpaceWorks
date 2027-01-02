import { afterEach, describe, expect, it, vi } from "vitest";
import { giverRequest } from "../../features/donations/donationsApi";
import { payLinkRequest } from "../../features/finance/financeApi";
import { prepareReplay } from "../../features/kiosk/kioskReplayApi";
import { resumeStationSession } from "../../features/staff/eventCheckInOfflineApi";

afterEach(() => vi.unstubAllGlobals());

// Clients that call fetch themselves must still hand the headers over, or a 500 shows no reference.
describe("a failed request names its reference", () => {
  it.each([
    ["giving", () => giverRequest("/x/")],
    ["pay link", () => payLinkRequest("x/")],
    ["kiosk replay", () => prepareReplay("t", "l", {} as never, "/api/v1")],
    ["event check-in station", () => resumeStationSession("t")],
  ])("%s", async (_name, call) => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 502, headers: { "X-Request-ID": "ref-1234" } })));
    await expect(call()).rejects.toThrow(/ref-1234/);
  });
});
