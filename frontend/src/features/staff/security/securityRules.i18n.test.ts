import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { afterEach, beforeEach, expect, it } from "vitest";
import type { SecuritySetting } from "../../../lib/api/securitySettings";
import type { PricingDefault } from "../pricing/pricingApi";
import { validateDraft, type PricingDraft } from "../pricing/pricingDraft";
import { strictnessProblem } from "./securityRules";

const locale = i18n.locale;
beforeEach(() => i18n.loadAndActivate({ locale: "fr", messages: {
  [generateMessageId("Enter a whole number.")]: "Un nombre entier.",
  [generateMessageId("Choose {min}–{max} days.")]: ["Entre ", ["min"], " et ", ["max"], " jours."],
  [generateMessageId("The platform lock allows {allowed}.")]: ["Autorisé : ", ["allowed"]],
  [generateMessageId("Enter whole days from 0 to 365.")]: "De 0 à 365 jours.",
} }));
afterEach(() => i18n.activate(locale));

it("explains a refused security value and price in the reader's language (screens-04 F7)", () => {
  const setting = { key: "security.remembered_device_days", kind: "int", value: 30, choices: [], lock: { floor: 10 } } as unknown as SecuritySetting;
  expect(strictnessProblem(setting, 1.5)).toBe("Un nombre entier.");
  expect(strictnessProblem(setting, 500)).toBe("Entre 1 et 90 jours.");
  expect(strictnessProblem(setting, 20)).toMatch(/^Autorisé : /);
  const lending = { deposit_mode: "none", deposit_amount: "0", deposit_blocks_issue: false, late_per_day: "0", late_cap: "0", grace_days: "x" };
  expect(validateDraft({ lines: [] } as unknown as PricingDefault, { mode: "paid", lines: [], lending } as PricingDraft)).toEqual({ "lending.grace_days": "De 0 à 365 jours." });
});
