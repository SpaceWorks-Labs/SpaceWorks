import { describe, expect, it } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { eventErrorCode, eventErrorText } from "../../eventUi";
import { columnLabel } from "../staffListLabels";

// Lane UX-C, decision 1103: F-14 (an event error line shows the translated message only; the server code is kept for
// a `data-error-code` attribute) and F-18 (staff-list column headers are translated words, never raw keys).
describe("event error copy (F-14)", () => {
  it.each([
    [new StructuredApiError(404, { detail: "Module disabled", code: "module_disabled" }), "Module disabled", "module_disabled"],
    [new StructuredApiError(409, { detail: "Revision conflict", code: "revision_conflict" }), "Revision conflict", "revision_conflict"],
    [new StructuredApiError(500, {}), "Request failed (500)", undefined],
    [new Error("Network down"), "Network down", undefined],
  ])("shows %s as its message and never the code", (error, text, code) => {
    expect(eventErrorText(error)).toBe(text);
    if (code) expect(eventErrorText(error)).not.toContain(code);
    expect(eventErrorCode(error)).toBe(code);
  });

  it("falls back to a sentence for something that is not an error", () => {
    expect(eventErrorText("boom")).toBe("Something went wrong.");
    expect(eventErrorText(new Error(""))).toBe("Something went wrong.");
  });
});

describe("staff list column headers (F-18)", () => {
  it.each([["registered_at", "Registered"], ["eligibility_issue", "Eligibility issue"], ["team_id", "Team"], ["submitted_at", "Submitted"]])("labels %s as %s", (key, label) => {
    expect(columnLabel(key)).toBe(label);
  });

  it("shows an event's own extra column (a check-in list name) as sent", () => {
    expect(columnLabel("Badge collected")).toBe("Badge collected");
  });
});
