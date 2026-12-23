import { describe, expect, it } from "vitest";

import { StructuredApiError } from "../../lib/api";
import { DonationClientError, giveError } from "./donationsApi";

// Decision 2084: raw server or runtime text never reaches the giver. Decision 2158: the giving pages' own
// translated messages (thrown as DonationClientError) do.
describe("giveError", () => {
  it("passes the page's own translated message through", () => {
    expect(giveError(new DonationClientError("The checkout address is invalid."))).toBe("The checkout address is invalid.");
  });

  it("hides a plain Error's message and anything that is not an error", () => {
    expect(giveError(new Error("TypeError: failed to fetch https://internal"))).toBe("Something went wrong. Try again.");
    expect(giveError("boom")).toBe("Something went wrong. Try again.");
  });

  it("maps a known server code to its own sentence and hides an unknown server detail", () => {
    expect(giveError(new StructuredApiError(400, { code: "campaign_closed", detail: "Campaign 12 is closed." })))
      .toBe("That campaign isn't taking gifts right now.");
    const unknown = giveError(new StructuredApiError(500, { code: "boom", detail: "Traceback (most recent call last)" }));
    expect(unknown).toBe("Something went wrong. Try again.");
    expect(unknown).not.toContain("Traceback");
  });

  it("explains a rate limit", () => {
    expect(giveError(new StructuredApiError(429, { detail: "Request was throttled." }))).toBe("Too many tries. Wait a minute and try again.");
  });
});
