import { expect, it } from "vitest";
import { firstFreeKey } from "./firstFreeKey";

it("fills the first gap instead of repeating a key that is still in use", () => {
  expect(firstFreeKey("tier", [])).toBe("tier_1");
  expect(firstFreeKey("tier", ["tier_2"])).toBe("tier_1");
  expect(firstFreeKey("tier", ["tier_1", "tier_2", "tier_4"])).toBe("tier_3");
});
