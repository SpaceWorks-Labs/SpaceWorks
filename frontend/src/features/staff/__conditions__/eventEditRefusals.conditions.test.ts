import { describe, expect, it } from "vitest";
import { apiError } from "../../../lib/api/errors";
import { commandErrorText } from "../../events/programmeCommandErrors";
import { eventErrorText } from "../eventUi";

// UI-EDIT-B (decision 1121): FLOW-EVENTS refusals on event and prize edits read as plain copy with a next step.
describe("event edit refusals (FLOW-EVENTS)", () => {
  it("capacity below held seats names what holds them and what to do", () => {
    const text = eventErrorText(apiError(409, { code: "capacity_conflict", detail: "Capacity cannot be below confirmed occupancy and seats held by orders." }));
    expect(text).toMatch(/^Capacity can't go below the places already taken/);
    expect(text).toMatch(/paid seats not yet claimed and checkouts in progress/);
  });

  it("prize_locked keeps the server's sentence, which says whether a payout or a published result locks it", () => {
    expect(commandErrorText(apiError(409, { code: "prize_locked", detail: "A result already awards this prize, so its award slots and track are fixed." })))
      .toBe("A result already awards this prize, so its award slots and track are fixed.");
    expect(commandErrorText(apiError(409, { code: "prize_locked" }))).toBe("A payout exists for this prize, so its amount and kind are fixed.");
  });
});
