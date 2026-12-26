import { expect, it } from "vitest";
import { accessEndIso } from "./accessEnd";

it("ends access at the end of the chosen local day, never at UTC midnight before it (UX-B 1.0.0)", () => {
  expect(accessEndIso("2026-12-01", "America/Los_Angeles")).toBe("2026-12-02T07:59:00.000Z");
  expect(accessEndIso("2026-12-01", "Asia/Kolkata")).toBe("2026-12-01T18:29:00.000Z");
  // Never null: to the server that is access with no end (space-clock-r6 F1).
  expect(accessEndIso("20266-12-20", "Asia/Kolkata")).toBe("20266-12-20");
});
