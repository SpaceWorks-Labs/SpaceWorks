/** aud-a11y-r4 F2: the worked example is spoken after a typed change, not when the card opens. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { StrictMode } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { LiveAnnouncer } from "../../../components/ui/EmptyState";
import { listenToAnnouncer } from "../../../test/announcer";
import { PricingDomainCard } from "./PricingDomainCard";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));
afterEach(() => { vi.useRealTimers(); });

it("says nothing when the card opens and speaks the example once after a price changes", async () => {
  staffRequest.mockResolvedValue({ domain: "bookings", label: "Bookings", enabled: true, currency: "usd", mode: "paid", stored: true, editable: true,
    via: "space_manager", locked: false, refusal: null, lending: null, lines: [{ component: "per_booking", label: "Booking", unit: "booking", has_cap: false, has_grace: false,
      has_increment: false, has_minimum: false, discountable: true, staff_set: false, prefill_only: false, read_only: false, amount: "2.00", cap: null }] });
  render(<StrictMode><LiveAnnouncer><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <PricingDomainCard makerspaceId={7} domain="bookings" /></QueryClientProvider></LiveAnnouncer></StrictMode>);
  const field = await screen.findByLabelText("Booking amount (USD)");
  const log = listenToAnnouncer();
  vi.useFakeTimers({ shouldAdvanceTime: true });
  await act(async () => { await vi.advanceTimersByTimeAsync(1000); });
  await act(async () => { await vi.advanceTimersByTimeAsync(50); });
  expect(log.said).toEqual([]);
  fireEvent.change(field, { target: { value: "7.50" } });
  // The pause timer, then the announcer's frame (as in SpokenAfterPause.test.tsx).
  await act(async () => { await vi.advanceTimersByTimeAsync(1000); });
  await act(async () => { await vi.advanceTimersByTimeAsync(50); });
  expect(log.said).toHaveLength(1);
  expect(log.said[0]).toMatch(/7\.50/);
});
