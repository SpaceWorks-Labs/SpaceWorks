import { describe, expect, it } from "vitest";
import { getStaffAccess } from "../staffAccess";
import { layerLabel, statusLabel } from "./scheduleApi";

// DEEP-UX-6: loans due back are a Schedule layer (operations/schedule_loans.py: return_request or view_inventory).
describe("DEEP-UX-6: the loans layer on the Schedule", () => {
  it("opens the Schedule to a custom role that only takes returns or only reads inventory", () => {
    expect(getStaffAccess(["return_request", "view_inventory", "accept_request"], false, false).allowedTabs).toContain("schedule");
    expect(getStaffAccess(["view_inventory", "manage_members"], false, false).allowedTabs).toContain("schedule");
  });

  it("keeps the counter desk on its fixed layout and the shop and fundraising roles off the Schedule", () => {
    expect(getStaffAccess(["view_inventory", "issue_request", "return_request", "upload_evidence"], false, false).allowedTabs).not.toContain("schedule");
    expect(getStaffAccess(["manage_shop", "sell_shop", "view_shop"], false, false).allowedTabs).not.toContain("schedule");
    expect(getStaffAccess(["manage_donations"], false, false).allowedTabs).not.toContain("schedule");
  });

  it("names the layer and the overdue state in words", () => {
    expect(layerLabel("loans")).toBe("Loans due back");
    expect(statusLabel("overdue")).toBe("Overdue");
  });
});
