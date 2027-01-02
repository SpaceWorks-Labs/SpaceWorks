import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { memberRequest, StructuredApiError } from "../../../lib/api";
import { DayPassShop } from "./DayPassShop";

// UIUX-AUDIT-1.0.0 (UX-A): every click on "Buy" made a new operation id, so retrying after a timeout that had
// in fact succeeded bought (and charged) a second pass. A retry now repeats the same operation id.
vi.mock("../../../lib/api", async (original) => ({ ...(await original<typeof import("../../../lib/api")>()), memberRequest: vi.fn() }));

beforeEach(() => vi.mocked(memberRequest).mockReset());

it("retries a failed purchase with the same operation id", async () => {
  let attempts = 0;
  vi.mocked(memberRequest).mockImplementation(async (_path: string, options?: RequestInit) => {
    if (options?.method !== "POST") return [{ id: 2, name: "Day pass", amount: "15.00", currency: "EUR" }];
    attempts += 1;
    if (attempts === 1) throw new StructuredApiError(503, { detail: "Timed out." });
    return { pass_id: 30, status: "issued", payment_id: 9, payment_status: "pending", amount: "15.00", currency: "EUR" };
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <DayPassShop makerspaceId={3} paymentsHref="/p" /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Buy Day pass" }));
  expect(await screen.findByText(/Timed out\.|try again/i)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Buy Day pass" }));
  expect(await screen.findByText(/is due before it goes live/)).toBeVisible();
  const posts = vi.mocked(memberRequest).mock.calls.filter(([, options]) => options?.method === "POST");
  const ids = posts.map(([, options]) => JSON.parse(String(options!.body)).operation_id);
  expect(ids).toHaveLength(2);
  expect(ids[0]).toBe(ids[1]);
});
