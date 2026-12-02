import { describe, expect, it } from "vitest";

import { applicationKeys, applicationLinkQuery, applicationStateLabel, applicationStates, applicationsPath } from "./membershipApplications";

describe("membership application queue (DEEP-UX-3)", () => {
  it("builds the scoped list path with only the filters that are set", () => {
    expect(applicationsPath(4)).toBe("/admin/membership-requests?makerspace_id=4&page=1");
    expect(applicationsPath(4, { state: "awaiting_payment", q: "ada", page: 2, ordering: "-created_at", id: "9" }))
      .toBe("/admin/membership-requests?makerspace_id=4&page=2&state=awaiting_payment&q=ada&ordering=-created_at&id=9");
  });

  it("names every server state in words and keys under the members invalidation prefix", () => {
    expect(applicationStates().map(option => option.value)).toEqual(
      ["requested", "awaiting_vouches", "awaiting_payment", "changes_requested", "invited", "active", "revoked", "expired", "canceled", ""]);
    expect(applicationStateLabel("awaiting_payment")).toBe("Waiting for payment");
    expect(applicationKeys.list(4, { state: "requested" }).slice(0, 3)).toEqual(["members", 4, "requests"]);
    expect(applicationLinkQuery(9)).toEqual({ section: "requests", requestId: 9 });
  });
});
