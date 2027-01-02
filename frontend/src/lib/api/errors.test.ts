import { describe, expect, it } from "vitest";

import { NOT_FOUND_MESSAGE, StructuredApiError } from "./errors";

describe("StructuredApiError", () => {
  it("replaces Django's model-naming 404 with plain words", () => {
    const error = new StructuredApiError(404, { detail: "No MakerspaceMembership matches the given query." });
    expect(error.message).toBe(NOT_FOUND_MESSAGE);
    expect(error.message).not.toMatch(/MakerspaceMembership/);
  });

  it("keeps a deliberate 404 message and other statuses untouched", () => {
    expect(new StructuredApiError(404, { detail: "This event was cancelled." }).message).toBe("This event was cancelled.");
    expect(new StructuredApiError(403, { detail: "No MakerspaceMembership matches the given query." }).message)
      .toBe("No MakerspaceMembership matches the given query.");
  });

  it.each([400, 409])("shows the daily allowance for a notification quota refusal (%s)", (status) => {
    const error = new StructuredApiError(status, { code: "notification_quota_exceeded" });
    expect(error).toMatchObject({ status, code: "notification_quota_exceeded",
      message: "The daily notification limit has been reached. Try again after the allowance resets." });
  });

  it.each([
    [400, "notification_channel_configuration_disabled", "Room notifications are switched off for this channel."],
    [409, "organization_not_approved", "This organization cannot currently grant access. Contact the organization for help."],
  ] as const)("explains the %s %s refusal without exposing the code", (status, code, message) => {
    expect(new StructuredApiError(status, { code })).toMatchObject({ status, code, message });
  });
});
