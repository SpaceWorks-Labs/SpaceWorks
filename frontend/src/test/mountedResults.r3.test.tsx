import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { StrictMode, useState, type ReactNode } from "react";
import { expect, it, vi } from "vitest";

import { LiveAnnouncer } from "../components/ui/EmptyState";
import { AccountDeletionReceipt } from "../features/members/MemberAccountDeletion";
import { ShopOrderPlaced } from "../features/shop/ShopOrderPlaced";
import type { ShopBuyerOrder } from "../features/shop/shopApi";
import { BulkIssueSummary } from "../features/staff/panels/staffCards/BulkIssueSummary";
import type { BulkIssueResult } from "../features/staff/panels/staffCards/types";
import { StaffPriceConfirmation } from "../features/staff/StaffPriceConfirmation";
import type { StaffBookingQuote } from "../features/staff/staffBookingApi";
import { listenToAnnouncer } from "./announcer";

/**
 * aud-a11y-r3 F1: each of these is mounted by ANOTHER file only once its result exists (BookingReschedule,
 * StaffCardsList, ShopCheckout, MemberAccountPage). A region created with its text is not read, so each now speaks
 * through the page announcer. The caller is stood in for by a button that mounts the component, as theirs do.
 */
function Caller({ children }: { children: ReactNode }) {
  const [shown, setShown] = useState(false);
  return <><button type="button" onClick={() => setShown(true)}>Show</button>{shown ? children : null}</>;
}

async function spoken(node: ReactNode, text: RegExp) {
  render(<StrictMode><LiveAnnouncer><Caller>{node}</Caller></LiveAnnouncer></StrictMode>);
  const log = listenToAnnouncer();
  fireEvent.click(screen.getByRole("button", { name: "Show" }));
  await waitFor(() => expect(log.said.filter(said => text.test(said))).toHaveLength(1));
  return log;
}

it("speaks the new price staff must confirm", async () => {
  const confirmation = { charges: "tracked", price_confirmation: "d", included_hours: null,
    quote: { total: "40.00", currency: "usd", discount_total: "0.00" } } as unknown as StaffBookingQuote;
  await spoken(<StaffPriceConfirmation confirmation={confirmation} approval={false} />, /Room price: .*40\.00/);
});

it("speaks the bulk issue count, not the list of skipped people", async () => {
  const result = { issued: [{}, {}, {}, {}], skipped: [{ membership_id: 7, reason: "quota" }, { membership_id: 8, reason: "quota" }] } as unknown as BulkIssueResult;
  const log = await spoken(<BulkIssueSummary result={result} names={[]} onDismiss={vi.fn()} />, /4 cards issued, 2 skipped/);
  expect(log.said.join(" ")).not.toMatch(/Staff member 7/);
});

it("speaks that the order was placed, with its pickup code", async () => {
  const order = { id: 9, status: "pending", pickup_code: "K7Q2", amount_due: "0.00", currency: "usd", expires_at: null } as unknown as ShopBuyerOrder;
  await spoken(<ShopOrderPlaced placed={{ order, status_token: "tok", signedIn: false }} path={(part = "") => `/m/lab/${part}`} />, /Order placed.*K7Q2/);
});

it("speaks that the account is inactive and signed out", async () => {
  await spoken(<AccountDeletionReceipt result={{ deleted_at: "2026-12-01T00:00:00Z", purge_after: "2027-01-01T00:00:00Z" }} />,
    /Your account is inactive and you have been signed out/);
});
