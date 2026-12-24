import { expect, it } from "vitest";
import { amountProblem, normalizeDecimalAmount, typedAmount } from "./decimalAmount";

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

// Decision 2272: a mark that could be the language's thousands sign is refused, never read as 1.5.
it("refuses an amount that could be fifteen hundred or one and a half", () => {
  expect(normalizeDecimalAmount("1,500", 3, "en-US")).toBeNull();
  expect(normalizeDecimalAmount("1.500", 3, "de-DE")).toBeNull();
  expect(normalizeDecimalAmount("1.500", 3, "en-US")).toBe("1.500");
  expect(normalizeDecimalAmount("1,500", 3, "de-DE")).toBe("1.500");
  expect(normalizeDecimalAmount("0,500", 3, "en-US")).toBe("0.500");
  expect(normalizeDecimalAmount("1500", 3, "en-US")).toBe("1500");
});

it("prefills a stored amount in a form it accepts again", () => {
  for (const locale of ["en-US", "de-DE", "fr-FR", "ar-EG"]) {
    for (const stored of ["1.500", "0.500", "25.00", "12"]) expect(normalizeDecimalAmount(typedAmount(stored, locale), 3, locale)).toBe(stored);
  }
});

it("shows the expected form", () => {
  expect(amountProblem("eur", "en-US")).toContain("1500.00");
  expect(amountProblem("eur", "de-DE")).toContain("1500,00");
  expect(amountProblem("jpy", "en-US")).toBe("Enter a whole amount like 1500, without a thousands separator.");
});
