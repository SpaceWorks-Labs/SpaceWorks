/** Line-web-02-r4 F7: release rows are not holds, and a released hold is marked released. */
import { expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { PayoutHolds } from "./PayoutHolds";
import { payout, scope } from "./testData";
import type { Hold } from "./types";

vi.mock("./api", () => ({ usePayoutCommand: () => ({ mutate: vi.fn(), isPending: false, isSuccess: false, error: null }) }));

it("lists active and released holds once each and no release row", () => {
  const holds: Hold[] = [
    { id: "active", kind: "eligibility", action: "hold", reason_code: "dispute_open", note: "", hold_until: null, releases_id: null },
    { id: "old", kind: "retention", action: "hold", reason_code: "legal_retention", note: "", hold_until: null, releases_id: null },
    { id: "release", kind: "retention", action: "release", reason_code: "retention_ended", note: "", hold_until: null, releases_id: "old" },
  ];
  render(<PayoutHolds scope={scope} payout={{ ...payout, allowed_actions: ["release_hold"], holds }} />);
  expect(screen.getByText("Eligibility hold · Dispute open")).toBeVisible();
  expect(screen.getByText(/· Legal retention · released: Retention period ended$/)).toBeVisible();
  // The release row itself is not a third line.
  expect(screen.getAllByText(/^(Eligibility|Retention) hold · /)).toHaveLength(2);
  // Only the active hold keeps its release form.
  expect(screen.getAllByRole("form", { name: /^Release hold / })).toHaveLength(1);
});
