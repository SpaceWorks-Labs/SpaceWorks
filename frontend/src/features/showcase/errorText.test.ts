import { describe, expect, it } from "vitest";

import { StructuredApiError } from "../../lib/api/errors";
import { errorText } from "./errorText";

// UIUX-AUDIT-1.0.0 (UX-A): the showcase printed every string in a refusal, so a member read
// "This project is locked. project_locked". Codes are for code; people get the words.
describe("showcase errorText", () => {
  it("drops the refusal code and keeps the message and field errors", () => {
    const error = new StructuredApiError(409, { detail: "This project is locked.", code: "project_locked", title: ["Title is too long."] });
    expect(errorText(error)).toBe("This project is locked. Title is too long.");
  });

  it("falls back to the error's own message for a network failure", () => {
    expect(errorText(new TypeError("Failed to fetch"))).toBe("Failed to fetch");
  });
});
