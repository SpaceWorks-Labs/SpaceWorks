/** Line-web-02-r3 F15: a hold's reason shows the translated label, not the code with its underscores replaced. */
import { afterEach, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { PayoutHolds } from "./PayoutHolds";
import { payout, scope } from "./testData";

vi.mock("./api", () => ({ usePayoutCommand: () => ({ mutate: vi.fn(), isPending: false, isSuccess: false, error: null }) }));
const locale = i18n.locale;
afterEach(() => i18n.activate(locale));

it("labels the hold reason in the active language", () => {
  i18n.loadAndActivate({ locale: "fr", messages: { [generateMessageId("Dispute open")]: "Litige ouvert" } });
  render(<PayoutHolds scope={scope} payout={{ ...payout, allowed_actions: ["release_hold"], holds: [
    { id: "h1", kind: "eligibility", action: "hold", releases_id: null, reason_code: "dispute_open", hold_until: null, note: "Waiting on venue" }] }} />);
  expect(screen.getByText("Reason: Litige ouvert · Waiting on venue")).toBeVisible();
  expect(screen.queryByText(/dispute open/)).toBeNull();
});
