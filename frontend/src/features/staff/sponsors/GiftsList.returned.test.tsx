import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { GiftsList } from "./GiftsList";

const mocks = vi.hoisted(() => ({ staff: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api"), staffRequest: mocks.staff }));
vi.mock("./GiftActions", () => ({ GiftActions: () => null }));

const gift = (row: object) => ({ id: 1, campaign: null, campaign_name: "", donor_name: "Asha", amount: "100.00",
  currency: "inr", source: "desk", status: "paid", is_guest: false, recognize_publicly: false, wants_tax_receipt: false,
  donor_pan_masked: "", awaiting_confirmation: false, created_at: "2026-12-02T09:00:00Z", paid_at: "2026-11-30T09:00:00Z",
  returned_amount: "0", ...row });

it("says what was given back, and only then", async () => {
  mocks.staff.mockResolvedValue([gift({ returned_amount: "100.00" }), gift({ id: 2, donor_name: "Ben" })]);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <GiftsList makerspaceId={4} campaigns={[]} canRecord={false} taxOn={false} /></QueryClientProvider>);
  expect(await screen.findAllByText(/Returned .*100/)).toHaveLength(1);
});
