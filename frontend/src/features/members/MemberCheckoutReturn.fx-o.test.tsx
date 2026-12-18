import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { CHECKOUT_POLL_MS } from "./MemberCheckoutReturn";
import { RestrictedPayments } from "./RestrictedPayments";

vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), memberRequest: vi.fn().mockResolvedValue([]) }));
afterEach(() => vi.useRealTimers());

it("polls restricted charges, member activity and usage after checkout", () => {
  vi.useFakeTimers();
  const client = new QueryClient();
  const keys = [["member", "lab", "activity"], ["member", "my-usage", 7]];
  for (const key of keys) client.setQueryData(key, []);
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/member/payments?checkout=success"]}>
    <RestrictedPayments makerspaceId={7} name="Lab" />
  </MemoryRouter></QueryClientProvider>);
  expect(screen.getByText(/payment is being confirmed/)).toBeVisible();
  act(() => vi.advanceTimersByTime(CHECKOUT_POLL_MS));
  expect(keys.every(key => client.getQueryState(key)?.isInvalidated)).toBe(true);
  const filter = invalidate.mock.calls.find(([options]) => Boolean(options?.predicate))?.[0];
  const restricted = client.getQueryCache().find({ queryKey: ["member", "restricted-payments", 7, 7, 1] });
  expect(restricted && filter?.predicate?.(restricted)).toBe(true);
});
