import { expect, it } from "vitest";

import { CHARGE_LABELS } from "./sessionFormat";

it("presents an unrecorded charge as a warning", () => {
  expect(CHARGE_LABELS().failed).toEqual({ text: "Charge could not be recorded", tone: "warn" });
});
