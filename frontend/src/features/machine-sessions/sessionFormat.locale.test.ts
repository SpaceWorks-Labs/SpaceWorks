import { afterEach, describe, expect, it } from "vitest";

import { formatDateTime } from "../../lib/format";
import { activatePseudoLocale, pseudo } from "../../test/pseudoLocale";
import { CHARGE_LABELS, STOP_REASONS, when } from "./sessionFormat";

let restore: (() => void) | null = null;
afterEach(() => { restore?.(); restore = null; });

describe("machine session wording (UX-B P2)", () => {
  it("reads stop reasons and charge labels in the locale active at the call", () => {
    expect(STOP_REASONS().max_length).toBe("Reached the maximum length");
    restore = activatePseudoLocale(["Reached the maximum length", "Waiting for staff check"]);
    expect(STOP_REASONS().max_length).toBe(pseudo("Reached the maximum length"));
    expect(CHARGE_LABELS().held).toEqual({ text: pseudo("Waiting for staff check"), tone: "warn" });
  });

  it("formats a session time through the shared formatter", () => {
    const options: Intl.DateTimeFormatOptions = { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" };
    expect(when("2026-12-01T09:05:00Z")).toBe(formatDateTime("2026-12-01T09:05:00Z", options));
    expect(when(null)).toBe("");
  });
});
