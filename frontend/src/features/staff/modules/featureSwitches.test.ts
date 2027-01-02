import { expect, it, vi } from "vitest";
import { StructuredApiError, staffRequest } from "../../../lib/api";
import { changeFeatures } from "./useModuleSwitches";

vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest: vi.fn() }));

it("sends only the delta and detects a stale feature version", async () => {
  const request = vi.mocked(staffRequest);
  request.mockResolvedValueOnce({ features_version: "v1", enabled_features: ["events.badge_desk_print"] })
    .mockRejectedValueOnce(new StructuredApiError(409, { code: "stale_version" }));
  await expect(changeFeatures(7, { add: ["membership.groupings"] })).rejects
    .toMatchObject({ status: 409, code: "stale_version" });
  expect(request).toHaveBeenNthCalledWith(1, "/admin/makerspaces/7", { cache: "no-store" });
  expect(request).toHaveBeenNthCalledWith(2, "/admin/makerspaces/7", { method: "PATCH", body: JSON.stringify({
    expected_features_version: "v1", enabled_features_add: ["membership.groupings"], enabled_features_remove: [],
  }) });
});
