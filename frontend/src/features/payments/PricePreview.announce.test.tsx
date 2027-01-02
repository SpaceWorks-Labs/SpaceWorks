import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, waitFor } from "@testing-library/react";
import { StrictMode } from "react";
import { expect, it, vi } from "vitest";

import { LiveAnnouncer } from "../../components/ui/EmptyState";
import { tenantPublicRequest } from "../../lib/api";
import { listenToAnnouncer } from "../../test/announcer";
import { PricePreview } from "./PricePreview";
import type { PricingPublicQuote } from "./usePriceQuote";

vi.mock("../../lib/api", () => ({ tenantPublicRequest: vi.fn() }));
vi.mock("../../lib/tenant", async (importOriginal) => ({ ...await importOriginal<typeof import("../../lib/tenant")>(),
  useTenant: () => ({ mode: "single", bootstrap: { charges_tracked: { events: true, bookings: true, loans: true } } }) }));

const line = { component: "rental_per_day", label: "Rental per day", subject_type: "loan", quantity: "3.0000", unit_amount: "50.00",
  gross: "150.00", discount: "15.00", net: "135.00", source: "default", cap_applied: false, target: null, detail: {} };

const quote = (overrides: Partial<PricingPublicQuote> = {}): PricingPublicQuote => ({
  quote: { domain: "loans", currency: "usd", mode: "paid", lines: [line], subtotal: "150.00", discount_total: "15.00", total: "135.00",
    discount: { id: 1, name: "Members", audience: "all_members", saving: "15.00" }, waiver: null, notes: [], digest: "abc" },
  digest: "abc",
  tax: { net: "135.00", tax: "0.00", gross: "135.00", inclusive: false, mode: "none" },
  members_total: null, member_price_applied: true,
  deposit: { amount: "500.00", refundable: true },
  policy: { late_per_day: "20.00", late_cap: "100.00", grace_days: 1, damage_default: "0.00", lost_default: "0.00",
    damage_lost_text: "Staff set damage and lost charges at return, only with a return photo." },
  refund_summary: null,
  ...overrides,
});

// aud-a11y-r3 F2: the box mounts with its first price (after a ticket or times are chosen), so it was never read;
// with `key={ticket}` no price was read at all. Each settled price now speaks once through the page announcer.
it("speaks the price for each ticket chosen, once each", async () => {
  vi.mocked(tenantPublicRequest).mockImplementation(async (_slug, _path, init) =>
    JSON.parse(String(init?.body)).items[0].product_id === 4 ? quote() : quote({ quote: { ...quote().quote, total: "60.00" },
      tax: { net: "60.00", tax: "0.00", gross: "60.00", inclusive: false, mode: "none" } }));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const page = (product: number) => <StrictMode><LiveAnnouncer><QueryClientProvider client={client}>
    <PricePreview key={product} makerspaceSlug="lab" request={{ domain: "loans", items: [{ product_id: product, quantity: 1 }] }} />
  </QueryClientProvider></LiveAnnouncer></StrictMode>;
  const view = render(page(4));
  const log = listenToAnnouncer();
  await waitFor(() => expect(log.said.filter(text => /Total \$135\.00/.test(text))).toHaveLength(1));
  view.rerender(page(5));
  await waitFor(() => expect(log.said.filter(text => /Total \$60\.00/.test(text))).toHaveLength(1));
  await new Promise(resolve => setTimeout(resolve, 600));
  expect(log.said.filter(text => /Total \$135\.00/.test(text))).toHaveLength(1);
  expect(log.said.filter(text => /Total \$60\.00/.test(text))).toHaveLength(1);
});
