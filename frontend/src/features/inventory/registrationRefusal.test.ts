// persona-fx-public r3 F2: every code the registration endpoint sends reads as its own translated sentence.
import { expect, it } from "vitest";

import { StructuredApiError } from "../../lib/api";
import { registrationRefusal } from "./registrationRefusal";

it.each([
  [400, "email_verification_required", "Verify your email address to use your invitation. The code is in the email we sent you."],
  [400, "host_waiver_required", "The host's waiver has changed. Read it again and accept it to register."],
  [409, "invalid_transition", "This event is not open for registration."],
  [404, "promo_code_invalid", "That promo code can't be used. Check it, or register without it."],
  [404, "invitation_invalid", "That invitation code can't be used. Check it, or ask the organiser for a new one."],
  [423, "tenant_migration_quiesced", "This space is being moved and accepts no changes for a short while. Try again later."],
  [423, "space_suspended", "This space is paused by the platform operator. Nothing can be changed until it reopens."],
  [423, "space_read_only", "This space is read-only: you can view and export, but nothing new can be created."],
  [409, "something_new", "The registration could not be submitted."],
] as const)("a %s %s reads as its own sentence, never the server's detail", (status, code, sentence) => {
  const text = registrationRefusal(new StructuredApiError(status, { code, detail: "raw server detail" }));
  expect(text).toBe(sentence);
  expect(text).not.toContain("raw server detail");
});

it("persona-fx-public r4 F2: a blank invitation code is told the address isn't on the list, never that a code failed", () => {
  const refusal = new StructuredApiError(404, { code: "invitation_invalid", detail: "Invitation not found." });
  expect(registrationRefusal(refusal, { codeEntered: false })).toBe("Your account's email address isn't on the invitation list. Enter your invitation code, or ask the organiser.");
  expect(registrationRefusal(refusal, { codeEntered: true })).toBe("That invitation code can't be used. Check it, or ask the organiser for a new one.");
});
