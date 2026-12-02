import { describe, expect, it } from "vitest";
import { countSms } from "./smsSegments";

// Same cases the backend (`segments.count_segments`) returns; a change on either side must change both.
describe("SMS segment counter parity with the backend", () => {
  it.each([
    ["", 0, "gsm7"], ["hello", 1, "gsm7"], ["x".repeat(160), 1, "gsm7"], ["x".repeat(161), 2, "gsm7"],
    ["x".repeat(304), 2, "gsm7"], ["x".repeat(305), 3, "gsm7"], ["€".repeat(80), 1, "gsm7"], ["€".repeat(81), 2, "gsm7"],
    ["café \u{1F600}", 1, "ucs2"], ["\u{1F600}".repeat(35), 1, "ucs2"], ["\u{1F600}".repeat(36), 2, "ucs2"],
    ["中".repeat(132), 2, "ucs2"],
  ] as const)("%j -> %i segment(s), %s", (text, segments, encoding) => {
    expect(countSms(text)).toMatchObject({ segments, encoding });
  });
});
