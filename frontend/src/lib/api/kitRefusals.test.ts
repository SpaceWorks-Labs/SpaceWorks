import { describe, expect, it } from "vitest";

import { StructuredApiError, kitCountMessage } from "./errors";

// DEFECTS-UXA B6: a kit-count refusal is a 400 with one English detail for every case; its `code` says which.
const ENGLISH = "Record every required kit component exactly once.";

describe("kit-count refusals (B6)", () => {
  it.each([
    ["kit_checklist_required", "Count each kit component before you continue."],
    ["kit_count_mismatch", "The counts don't match this kit's component list. Count each listed component once and try again."],
    ["kit_count_out_of_range", "A count is more than this kit holds. Check each count against the kit list."],
    ["kit_component_keys_conflict", "This kit's component list changed. Scan the tool again to load the current list."],
  ])("%s reads as member copy in both message and detail", (code, copy) => {
    const error = new StructuredApiError(400, { detail: ENGLISH, code });
    expect(kitCountMessage(code)).toBe(copy);
    expect(error.message).toBe(copy);
    expect(error.detail).toBe(copy);
    expect(error.code).toBe(code);
  });

  it("leaves any other validation refusal with the server's own sentence", () => {
    const error = new StructuredApiError(400, { detail: "Upload a return photo.", code: "validation_error" });
    expect(error.message).toBe("Upload a return photo.");
    expect(error.detail).toBe("Upload a return photo.");
    expect(kitCountMessage("validation_error")).toBe("");
    expect(kitCountMessage(undefined)).toBe("");
  });

  it("maps only the 400 the kit paths raise, never another status carrying the same code", () => {
    expect(new StructuredApiError(409, { detail: ENGLISH, code: "kit_count_mismatch" }).message).toBe(ENGLISH);
  });
});
