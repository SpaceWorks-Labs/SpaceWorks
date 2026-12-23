import { expect, it, vi } from "vitest";

vi.mock("../../lib/api/client", () => ({ API_V1_URL: "https://api.example.org/api/v1" }));
import { firstUnusedSlug, websiteAssetUrl } from "./websiteTypes";

it("P6-F9: a website image URL is built from the configured API origin", () => {
  expect(websiteAssetUrl({ kind: "events", id: 4 }, 9)).toBe("https://api.example.org/api/v1/admin/events/4/website/assets/9");
});

it("P6-F8: after removing session-1 from [session-1, session-2], Add picks session-1, never a duplicate session-2", () => {
  expect(firstUnusedSlug("session", ["session-2"])).toBe("session-1");
  expect(firstUnusedSlug("section", ["section-1", "section-2"])).toBe("section-3");
});
