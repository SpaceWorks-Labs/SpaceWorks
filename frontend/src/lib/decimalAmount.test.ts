import { expect, it } from "vitest";
import { normalizeDecimalAmount } from "./decimalAmount";

it("retains the decimal separator's meaning and the exact fractional digits", () => {
  expect(normalizeDecimalAmount("1,50", 2, "de-DE")).toBe("1.50");
  expect(normalizeDecimalAmount("1,500.00", 2, "en-US")).toBe("1500.00");
  expect(normalizeDecimalAmount("1.500,00", 2, "de-DE")).toBe("1500.00");
});

it("rejects malformed separators and extra fractions", () => {
  expect(normalizeDecimalAmount("1.2.3", 2, "en-US")).toBeNull();
  expect(normalizeDecimalAmount("1,500", 2, "en-US")).toBeNull();
  expect(normalizeDecimalAmount("1,50", 0, "ja-JP")).toBeNull();
});
