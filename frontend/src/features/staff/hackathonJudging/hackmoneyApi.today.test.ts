import { afterEach, expect, it, vi } from "vitest";
import { today } from "./hackmoneyApi";

afterEach(() => { vi.useRealTimers(); vi.unstubAllEnvs(); });

it("defaults payout records to the operator's day at month end", () => {
  vi.stubEnv("TZ", "America/Chicago");
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-03-31T23:30:00-05:00"));
  expect(today()).toBe("2026-03-31");
});
