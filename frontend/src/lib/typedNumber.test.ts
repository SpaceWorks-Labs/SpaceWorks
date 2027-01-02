import { describe, expect, it } from "vitest";

import { readTypedAmount, readTypedNumber } from "./typedNumber";

describe("readTypedNumber (decision 2326)", () => {
  it("r5 F5: a leading decimal sign has one meaning, 0 before it", () => {
    expect(readTypedNumber(".5", 2, "en-US")).toEqual({ state: "number", value: 0.5, exact: "0.5" });
    expect(readTypedNumber(",5", 2, "de-DE")).toEqual({ state: "number", value: 0.5, exact: "0.5" });
    expect(readTypedNumber("-.5", 2, "en-US")).toEqual({ state: "number", value: -0.5, exact: "-0.5" });
    expect(readTypedNumber(".5", 0, "en-US")).toEqual({ state: "unreadable" });
    expect(readTypedNumber(".", 2, "en-US")).toEqual({ state: "unreadable" });
  });

  it("keeps empty, unreadable and 0 apart", () => {
    expect(readTypedNumber("  ")).toEqual({ state: "empty" });
    expect(readTypedNumber("1e3", 2, "en-US")).toEqual({ state: "unreadable" });
    expect(readTypedNumber("0", 0)).toEqual({ state: "number", value: 0, exact: "0" });
  });
});

describe("readTypedAmount: an amount in its currency's decimals (line-web-04b r5 F2-F4)", () => {
  it("refuses more decimals than the currency has, never rounding them away", () => {
    expect(readTypedAmount("1.000", "usd", null, "en-US").state).toBe("unreadable");
    expect(readTypedAmount("12.50", "jpy", null, "en-US").state).toBe("unreadable");
    expect(readTypedAmount("1.250", "kwd", null, "en-US")).toEqual({ state: "number", value: 1.25, exact: "1.250" });
    expect(readTypedAmount("10,50", "usd", null, "de-DE")).toEqual({ state: "number", value: 10.5, exact: "10.50" });
  });

  it("F2 and F3 agree: 1.000 is a stored dinar in German and refused in a dollar space", () => {
    expect(readTypedAmount("1,000", "kwd", "1.000", "de-DE")).toEqual({ state: "number", value: 1, exact: "1.000" });
    expect(readTypedAmount("1.255", "kwd", null, "de-DE").state).toBe("unreadable");
    expect(readTypedAmount("1,255", "kwd", "1.255", "de-DE")).toEqual({ state: "number", value: 1.255, exact: "1.255" });
    expect(readTypedAmount("1.000", "usd", "1.00", "en-US").state).toBe("unreadable");
  });

  it("an empty box is empty, and a negative amount is read as negative for the caller to refuse", () => {
    expect(readTypedAmount("", "usd")).toEqual({ state: "empty" });
    expect(readTypedAmount("-5", "usd", null, "en-US")).toEqual({ state: "number", value: -5, exact: "-5" });
    expect(readTypedAmount(".5", "usd", null, "en-US")).toEqual({ state: "number", value: 0.5, exact: "0.5" });
  });
});
