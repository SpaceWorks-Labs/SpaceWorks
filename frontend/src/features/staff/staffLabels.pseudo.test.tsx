import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";

import { activatePseudoLocale, pseudo } from "../../test/pseudoLocale";
import { validatePlanForm } from "./MembershipPlansSection";
import { emptyRenewal, validateRenewal } from "./MembershipRenewalFields";
import { opsStatusLabel } from "./opsPresentation";
import { packSectionLabel } from "./spacePacksApi";
import { dueOptions } from "./PaymentDueBadge";
import { WarrantyStatusBadge } from "./WarrantyStatusBadge";

// screens-01b F27: a label read at render time follows the language; English left in a table does not.
it("translates the due states and the warranty status", () => {
  const restore = activatePseudoLocale(["Upcoming", "Due today", "Overdue", "Expiring soon"]);
  try {
    expect(dueOptions().map(([, label]) => label)).toEqual(["Upcoming", "Due today", "Overdue"].map(pseudo));
    render(<WarrantyStatusBadge status="expiring_soon" />);
    expect(screen.getByText(pseudo("Expiring soon"))).toBeInTheDocument();
  } finally { restore(); }
});

// screens-01b-r2 F6: the plan form answered in English whatever the language.
it("translates the problems of the plan form", () => {
  const plan = { name: "", interval: "monthly" as const, custom_days: "", amount: "1", currency: "usd", is_active: true };
  const messages = ["Give the plan a name.", "Use a three-letter ISO 4217 currency code.", "A custom interval needs a whole number of days (1 or more).",
    "Use up to ten reminder day offsets between 1 and 365, separated by commas."];
  const restore = activatePseudoLocale(messages);
  try {
    expect([validatePlanForm(plan), validatePlanForm({ ...plan, name: "x", currency: "euro" }), validatePlanForm({ ...plan, name: "x", interval: "custom_days" }),
      validateRenewal({ ...emptyRenewal, reminder_days_before: "0" })]).toEqual(messages.map(pseudo));
  } finally { restore(); }
});

it("words every pack section it knows", () => { expect(packSectionLabel("settings")).not.toBe("settings"); });

// screens-01a-r2 F8: the status words of 28 screens came from the code itself, so they were always English.
it("translates the status words, and shows an unknown code as its own words", () => {
  const words = { pending_approval: "Pending approval", confirmed: "Confirmed", partially_returned: "Partially returned", in_progress: "In progress" };
  const restore = activatePseudoLocale(Object.values(words));
  try {
    for (const [code, word] of Object.entries(words)) expect(opsStatusLabel(code)).toBe(pseudo(word));
    expect(opsStatusLabel("brand_new_state")).toBe("Brand new state");
    expect(opsStatusLabel("")).toBe("");
  } finally { restore(); }
});
