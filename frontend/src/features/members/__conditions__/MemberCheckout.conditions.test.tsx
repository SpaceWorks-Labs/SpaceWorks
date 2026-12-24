import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError, memberRequest, staffRequest } from "../../../lib/api";
import { ArchivedPayments } from "../ArchivedPayments";
import { RestrictedPayments } from "../RestrictedPayments";

vi.mock("../../../lib/api", async (original) => ({
  ...await original<typeof import("../../../lib/api")>(), memberRequest: vi.fn(), staffRequest: vi.fn(),
}));

const checkout = "/member/makerspaces/7/payments/41/checkout";
const payments = "/member/makerspaces/7/payments?page=1";
const archive = "/member/archived-payments";
const post = { method: "POST" };
const pending = { id: 41, status: "pending", subject_type: "booking", subject_label: "Laser booking", amount: "20.00", currency: "usd",
  checkout_url: "", online_payment_available: true, refunds: [] };
const archiveRow = { makerspace: { id: 7, slug: "closed", name: "Closed Lab" }, pending_count: 1, total_count: 1 };

const screens = [
  { label: "archived", request: vi.mocked(staffRequest), cache: ["member", "archived-payments", 7, "payments"] },
  { label: "restricted", request: vi.mocked(memberRequest), cache: ["member", "restricted-payments", 7] },
] as const;
type Surface = typeof screens[number];

function show(surface: Surface, submit: () => Promise<unknown>, payment = pending) {
  surface.request.mockImplementation((path, options) => {
    if (path === checkout && options?.method === "POST") return submit() as never;
    if (path === archive) return Promise.resolve([archiveRow]) as never;
    if (path === payments) return Promise.resolve({ count: 1, next: null, previous: null, results: [payment] }) as never;
    throw new Error("Unexpected payment request " + path);
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter>
    {surface.label === "archived" ? <ArchivedPayments /> : <RestrictedPayments makerspaceId={7} name="Lab" />}
  </MemoryRouter></QueryClientProvider>);
  return client;
}

beforeEach(() => { vi.mocked(staffRequest).mockReset(); vi.mocked(memberRequest).mockReset(); });
afterEach(() => { window.history.replaceState(null, "", window.location.pathname + window.location.search); });

it.each(screens)("$label checkout sends one pending write, refreshes the payer cache and follows the checkout URL", async surface => {
  let finish: (value: unknown) => void = () => undefined;
  const client = show(surface, () => new Promise(resolve => { finish = resolve; }));
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const action = await screen.findByRole("button", { name: "Generate payment link" });
  fireEvent.click(action);
  await waitFor(() => expect(action).toBeDisabled());
  fireEvent.click(action);
  expect(surface.request.mock.calls.filter(([path]) => path === checkout)).toEqual([[checkout, post]]);
  const assign = vi.fn();
  vi.stubGlobal("location", { ...window.location, assign });
  finish({ checkout_url: "https://checkout.example.test/approved" });
  await waitFor(() => expect(assign).toHaveBeenCalledWith("https://checkout.example.test/approved"));
  vi.unstubAllGlobals();
  expect(invalidate).toHaveBeenCalledWith({ queryKey: surface.cache });
});

const refusals = [
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
  [404, "module_disabled", "payments is turned off for this makerspace.", "payments is turned off for this makerspace."],
  [409, "payment_rail_conflict", "The payment already uses a different online payment rail.", "This charge is already being paid in the app. Finish paying there, or pay at the space."],
  [409, "payment_settlement_pending", "This payment has a settlement awaiting confirmation.", "You told the space you paid this charge. Wait for them to confirm it before paying again."],
] as const;

it.each(screens.flatMap(surface => refusals.map(([status, code, detail, copy]) => ({
  ...surface, status, code, detail, copy,
}))))("$label checkout explains $status $code without Retry", async surface => {
  const { status, code, detail, copy } = surface;
  const client = show(surface, () => Promise.reject(new StructuredApiError(status, { code, detail })));
  const invalidate = vi.spyOn(client, "invalidateQueries");
  fireEvent.click(await screen.findByRole("button", { name: "Generate payment link" }));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status, code });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(surface.request.mock.calls.filter(([path]) => path === checkout)).toEqual([[checkout, post]]);
  expect(invalidate).toHaveBeenCalledWith({ queryKey: surface.cache });
});

it.each(screens)("$label checkout offers Retry for a payment provider outage", async surface => {
  const submit = vi.fn().mockRejectedValueOnce(new StructuredApiError(503, {
    code: "payments_unavailable", detail: "Payments are temporarily unavailable.",
  })).mockResolvedValueOnce({ checkout_url: "https://checkout.example.test/retried" });
  const client = show(surface, submit);
  fireEvent.click(await screen.findByRole("button", { name: "Generate payment link" }));
  const retry = await screen.findByRole("button", { name: "Retry" });
  expect(screen.getByText("Online payment isn't available for this charge right now. Pay at the space, or try again later.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 503, code: "payments_unavailable" });
  const assign = vi.fn();
  vi.stubGlobal("location", { ...window.location, assign });
  fireEvent.click(retry);
  await waitFor(() => expect(assign).toHaveBeenCalledWith("https://checkout.example.test/retried"));
  vi.unstubAllGlobals();
  expect(surface.request.mock.calls.filter(([path]) => path === checkout)).toEqual([[checkout, post], [checkout, post]]);
});

it.each(screens)("$label checkout stays absent when payment at the space is the only option", async surface => {
  const submit = vi.fn();
  show(surface, submit, { ...pending, online_payment_available: false });
  expect(await screen.findByText("Pay at the space")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Generate payment link" })).toBeNull();
  expect(submit).not.toHaveBeenCalled();
});

it.each(screens)("$label payment read conceals an out-of-scope list without offering Retry", async surface => {
  surface.request.mockImplementation(async path => {
    if (path === archive) return [archiveRow] as never;
    if (path === payments) throw new StructuredApiError(404, { code: "not_found", detail: "Not found." });
    throw new Error("Unexpected payment request " + path);
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(surface.cache, [pending]);
  render(<QueryClientProvider client={client}><MemoryRouter>
    {surface.label === "archived" ? <ArchivedPayments /> : <RestrictedPayments makerspaceId={7} name="Lab" />}
  </MemoryRouter></QueryClientProvider>);
  expect(await screen.findByText("This item doesn't exist or you can't access it.")).toBeVisible();
  expect(client.getQueryState([...surface.cache, 7, 1])?.error).toMatchObject({ status: 404, code: "not_found" });
  expect(screen.queryByText("Laser booking")).toBeNull();
  expect(screen.queryByRole("button", { name: "Generate payment link" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});
