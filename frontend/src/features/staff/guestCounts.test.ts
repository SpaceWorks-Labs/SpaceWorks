import { expect, test } from "vitest";
import { guestCounts } from "./guestCounts";

const registration_counts = { pending_approval: 0, registered: 2, waitlisted: 0, rejected: 0, cancelled: 0, attended: 2 };

test("crew places are not going guests", () => {
  expect(guestCounts({ registration_counts, crew_counts: { going: 2, attended: 1 } })).toEqual({ going: 2, checkedIn: 1 });
});
