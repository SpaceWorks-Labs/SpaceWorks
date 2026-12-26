/** line-web-04a-r7 F3: a case opens only for money still owed (`add_due_share`), so cancel and return say "if", never
 *  that one surely opens; a waived order still promises none. */
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { CancelDialog } from "./ShopOrderDialogs";
import { ShopReturnDialog } from "./ShopReturnDialog";
import type { ShopStaffOrder } from "./staffShopOrdersApi";

const order = (extra: object) => ({ id: 5, lines: [{ id: 8, label: "Pen", quantity: 3 }], returns: [], paid_at: "2026-11-04T09:05:00Z",
  amount_due: "30.00", payment_status: "paid_online", ...extra }) as unknown as ShopStaffOrder;

it("cancelling a paid order says a case opens only if money is still owed", () => {
  render(<CancelDialog open paid pending={false} error={null} onClose={vi.fn()} onSubmit={vi.fn()} />);
  expect(screen.getByText(/If money is still owed to the buyer, a refund case opens/)).toBeVisible();
  expect(screen.queryByText(/This order was paid, so a refund case opens/)).toBeNull();
});

it("returning from a paid order says the same, and a waived order promises nothing", () => {
  const { unmount } = render(<ShopReturnDialog open order={order({})} pending={false} error={null} onClose={vi.fn()} onSubmit={vi.fn()} />);
  expect(screen.getByText(/if money is still owed to the buyer, a refund case opens/)).toBeVisible();
  unmount();
  render(<ShopReturnDialog open order={order({ payment_status: "waived" })} pending={false} error={null} onClose={vi.fn()} onSubmit={vi.fn()} />);
  expect(screen.queryByText(/refund case/)).toBeNull();
});
