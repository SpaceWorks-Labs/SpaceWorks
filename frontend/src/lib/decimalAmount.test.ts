import { expect, it } from "vitest";
import { amountProblem, enteredAmount, minorToTyped, normalizeDecimalAmount, typedAmount, typedToMinor } from "./decimalAmount";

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
    for (const stored of ["1.500", "0.500", "25.00", "12"]) expect(normalizeDecimalAmount(typedAmount(stored, 3, locale), 3, locale)).toBe(stored);
  }
});

it("shows the expected form", () => {
  expect(amountProblem("eur", "en-US")).toContain("1500.00");
  expect(amountProblem("eur", "de-DE")).toContain("1500,00");
  expect(amountProblem("jpy", "en-US")).toBe("Enter a whole amount like 1500, without a thousands separator.");
});

// screens-01b-r3 F1: the server sent "0.00" yen, and the box that showed it refused its own text.
it("accepts every stored amount again in the currency it is in, and shows no spare zeros", () => {
  for (const locale of ["en-US", "de-DE", "fr-FR", "ja-JP"]) {
    for (const [stored, precision, shown] of [["0.00", 0, "0"], ["1500.00", 0, "1500"], ["0.00", 2, "0.00"], ["1500.00", 2, "1500.00"],
      ["1.50", 3, "1.50"], ["1500.500", 3, "1500.500"]] as const) {
      expect(typedAmount(stored, precision, locale)).toBe(shown);
      expect(normalizeDecimalAmount(shown, precision, locale)).toBe(shown);
      expect(normalizeDecimalAmount(stored, precision, locale)).toBe(shown);
    }
  }
  expect(normalizeDecimalAmount("1,500.00", 0, "en-US")).toBe("1500");
  expect(normalizeDecimalAmount("1500.50", 0, "en-US")).toBeNull();
  expect(normalizeDecimalAmount("12.500", 2, "en-US")).toBeNull();
  expect(normalizeDecimalAmount("1.000", 0, "en-US")).toBeNull();
  expect(normalizeDecimalAmount("1,000", 0, "de-DE")).toBeNull();
});

it("takes text nobody changed as the stored amount, even one finer than the currency", () => {
  expect(enteredAmount("1.505", "1.505", 2, "en-US")).toBe("1.505");
  expect(enteredAmount("1,505", "1.505", 2, "de-DE")).toBe("1.505");
  expect(enteredAmount("1.506", "1.505", 2, "en-US")).toBeNull();
  expect(enteredAmount("", "", 2, "en-US")).toBeNull();
});

// screens-01b-r3 F6: the boxes that keep minor units read "1.500" dinars as 1.5 in every language.
it("reads minor units only from a clear amount, and shows them so that they read back the same", () => {
  expect(typedToMinor("1.500", "KWD", "de-DE")).toBeNull();
  expect(typedToMinor("1,500", "KWD", "de-DE")).toBe(1500);
  expect(typedToMinor("1,500", "KWD", "en-US")).toBeNull();
  expect(typedToMinor("12,50", "EUR", "de-DE")).toBe(1250);
  expect(typedToMinor("-2.5", "EUR", "en-US")).toBe(-250);
  expect(typedToMinor("7.", "EUR", "en-US")).toBe(700);
  for (const text of ["", "-", ".", "1.234", "abc"]) expect(typedToMinor(text, "EUR", "en-US")).toBeNull();
  for (const locale of ["en-US", "de-DE", "fr-FR", "ja-JP"]) for (const currency of ["JPY", "EUR", "KWD"]) for (const minor of [0, 1500, -1500, 1500000, 1000]) {
    expect(typedToMinor(minorToTyped(minor, currency, locale), currency, locale)).toBe(minor);
  }
  expect(minorToTyped(null, "EUR", "en-US")).toBe("");
});
