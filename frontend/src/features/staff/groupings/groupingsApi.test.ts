import { afterEach, expect, it, vi } from "vitest";
import { staffRequest } from "../../../lib/api";
import { groupingsApi } from "./groupingsApi";

vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest: vi.fn() }));
afterEach(() => vi.unstubAllEnvs());

it("uses local midnight for both activity filter bounds and includes the last day chosen (screens-04 F16)", async () => {
  vi.stubEnv("TZ", "Asia/Kolkata");
  vi.mocked(staffRequest).mockResolvedValue({ results: [] });
  await groupingsApi.activity(7, 1, { actor: "", area: "", member: "", start: "2026-03-01", end: "2026-03-02" });
  const params = new URLSearchParams(vi.mocked(staffRequest).mock.calls[0][0].split("?")[1]);
  expect(params.get("start")).toBe("2026-02-28T18:30:00.000Z");
  expect(params.get("end")).toBe("2026-03-02T18:30:00.000Z");
});
