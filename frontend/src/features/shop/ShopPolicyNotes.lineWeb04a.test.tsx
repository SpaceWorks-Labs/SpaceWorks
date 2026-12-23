/** line-web-04a P3-F3 (exclusive tax is not "included") and P3-F4 (hold time never rounded up, whole sentences). */
import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import type { ShopQuote, ShopSummary } from "./shopApi";
import { ShopPolicyNotes } from "./ShopPolicyNotes";
import { ShopQuoteSummary } from "./ShopQuoteSummary";

const shop = (overrides: Partial<ShopSummary>) => ({ hold_minutes: 0, pickup_events: [], pay_online: false, pickup_note: "",
  returns_days: 0, policy_text: "", ...overrides }) as unknown as ShopSummary;

it("does not round a 150-minute hold up to 3 hours", () => {
  render(<ShopPolicyNotes shop={shop({ hold_minutes: 150 })} />);
  expect(screen.getByText(/We keep your items aside for 150 minutes while you pay\./)).toBeInTheDocument();
  expect(screen.queryByText(/3 hours/)).toBeNull();
});

it("names exact hours as hours", () => {
  render(<ShopPolicyNotes shop={shop({ hold_minutes: 180 })} />);
  expect(screen.getByText(/aside for 3 hours while/)).toBeInTheDocument();
});

it("writes the pickup sentence as one message", () => {
  render(<ShopPolicyNotes shop={shop({ pickup_events: [{}] as ShopSummary["pickup_events"], pay_online: true })} />);
  expect(screen.getByText("Orders are collected in person, at the space or at one of its events. You can pay online now or at the desk.")).toBeInTheDocument();
});

it("says tax is added, not included, when prices exclude tax", () => {
  const quote = { currency: "EUR", tax_inclusive: false, tax_total: "1.90", subtotal: "10.00", discount_total: "0", discount_name: "",
    total: "11.90", amount_due: "11.90",
    lines: [{ variant_id: 1, quantity: 1, label: "Filament", discount: "0", tax_rate_bps: 1900, tax: "1.90", net: "10.00" }] } as unknown as ShopQuote;
  render(<ShopQuoteSummary quote={quote} />);
  expect(screen.queryByText(/Includes/)).toBeNull();
  expect(screen.getByText(/Plus 19% tax/)).toBeInTheDocument();
});
