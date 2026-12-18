import { expect, it } from "vitest";
import { countSms } from "./smsSegments";
import vectors from "./smsSegmentVectors.test.json";

it.each(vectors)("matches the shared SMS vector for $text repeated $repeat times", ({ text, repeat, ...expected }) => {
  expect(countSms(text.repeat(repeat))).toEqual(expected);
});
