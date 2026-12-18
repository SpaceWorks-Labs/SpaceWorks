import { describe, expect, it } from "vitest";
import { apiError } from "../../../../lib/api/errors";
import { groupingErrorText } from "../groupingsApi";

describe("archiving a smart group a plan renews by (decision 1133, smart_group_in_use)", () => {
  it("says how many plans block it and what to do", () => {
    const text = groupingErrorText(apiError(409, { code: "smart_group_in_use", detail: "A membership plan limits renewal to this group; clear it on those plans first.", plan_ids: [4, 9] }));
    expect(text).toMatch(/2 membership plans renew by this group/);
    expect(text).toMatch(/Clear the group on those plans/);
  });
  it("uses the singular for one plan, and the server sentence for any other refusal", () => {
    expect(groupingErrorText(apiError(409, { code: "smart_group_in_use", plan_ids: [4] }))).toMatch(/^1 membership plan renews/);
    expect(groupingErrorText(apiError(403, { detail: "Only a Space Manager can change this." }))).toBe("Only a Space Manager can change this.");
  });
  it("shows the archive blocker the server names when no renewal plan uses the group", () => {
    const error = apiError(409, { code: "smart_group_in_use", detail: "Remove this group from the eligibility rule before archiving it." });
    expect(groupingErrorText(error)).toBe("Remove this group from the eligibility rule before archiving it.");
  });
});
