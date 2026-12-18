import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError, memberRequest } from "../../../../lib/api";
import { shopKeys } from "../../../shop/shopApi";
import { MemberShopOrderDetail } from "../MemberShopOrderDetail";

vi.mock("../../../../lib/api", async (original) => ({
  ...await original<typeof import("../../../../lib/api")>(), memberRequest: vi.fn(),
}));
const request = vi.mocked(memberRequest);
const path = "/member/shop/orders/11/";
const cancelPath = path + "cancel/";
const post = { method: "POST", body: "{}", headers: { "Content-Type": "application/json" } };
const canonical = "This item doesn't exist or you can't access it.";
const order = { id: 11, status: "held", space_name: "Forge", created_at: "2026-11-01T00:00:00Z",
  lines: [], total: "10.00", currency: "INR", pickup_code: "PRIVATE-PICKUP" };
const list = shopKeys.memberOrders(7, 1);

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  client.setQueryData(list, {});
  render(<QueryClientProvider client={client}><MemoryRouter>
    <MemberShopOrderDetail orderId={11} backHref="/m/forge/member/shop-orders" />
  </MemoryRouter></QueryClientProvider>);
  return client;
}

beforeEach(() => { request.mockReset(); });

async function dialog() {
  fireEvent.click(await screen.findByRole("button", { name: /^Cancel order/ }));
  return within(screen.getByRole("dialog", { name: "Cancel this order?" }));
}

it.each(["held", "awaiting_payment"])("confirms one unpaid cancellation for %s, updates detail and invalidates history", async status => {
  let finish: (value: unknown) => void = () => undefined;
  request.mockImplementation((route, init) => {
    if (route === cancelPath && init?.method === "POST") return new Promise(resolve => { finish = resolve; });
    expect(route).toBe(path);
    return Promise.resolve({ ...order, status }) as never;
  });
  const client = show();
  const first = await dialog();
  expect(first.getByText("The items go back on sale. You have not paid anything for this order.")).toBeVisible();
  fireEvent.click(first.getByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(request).toHaveBeenCalledExactlyOnceWith(path);
  fireEvent.click((await dialog()).getByRole("button", { name: "Cancel order" }));
  const busy = await screen.findByRole("button", { name: "Cancelling…" });
  expect(busy).toBeDisabled();
  fireEvent.click(busy);
  expect(request.mock.calls.filter(([, init]) => init?.method)).toEqual([[cancelPath, post]]);
  const closed = { ...order, status: "cancelled" };
  finish(closed);
  await waitFor(() => expect(client.getQueryData(shopKeys.memberOrder(11))).toEqual(closed));
  expect(client.getQueryState(list)?.isInvalidated).toBe(true);
  expect(screen.queryByRole("button", { name: /Cancel order/ })).toBeNull();
});

it("hides cancellation for a paid order", async () => {
  request.mockResolvedValue({ ...order, status: "paid" });
  show();
  expect(await screen.findByText("PRIVATE-PICKUP")).toBeVisible();
  expect(screen.queryByRole("button", { name: /Cancel order/ })).toBeNull();
  expect(request).toHaveBeenCalledExactlyOnceWith(path);
});

it("conceals an out-of-scope order without showing a pickup code or Retry", async () => {
  request.mockRejectedValue(new StructuredApiError(404, { code: "not_found", detail: "Order not found." }));
  const client = show();
  expect(await screen.findByText(canonical)).toBeVisible();
  expect(client.getQueryState(shopKeys.memberOrder(11))?.error).toMatchObject({ status: 404, code: "not_found" });
  expect(screen.queryByRole("button", { name: /Cancel order|Retry/ })).toBeNull();
  expect(screen.queryByText("PRIVATE-PICKUP")).toBeNull();
});

it.each([
  [404, "not_found", "Order not found.", canonical],
  [409, "order_not_cancellable", "Only an unpaid order can be cancelled here.", "Only an unpaid order can be cancelled here."],
] as const)("explains shop cancellation refusal %s %s without Retry", async (status, code, detail, copy) => {
  request.mockImplementation(async (_path, init) => {
    if (init?.method === "POST") throw new StructuredApiError(status, { code, detail });
    return order as never;
  });
  const client = show();
  fireEvent.click((await dialog()).getByRole("button", { name: "Cancel order" }));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status, code });
  expect(request.mock.calls.filter(([, init]) => init?.method)).toEqual([[cancelPath, post]]);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(client.getQueryState(list)?.isInvalidated).toBe(false);
  if (code === "not_found") expect(screen.queryByText("PRIVATE-PICKUP")).toBeNull();
});

it("offers Retry for a shop cancellation outage", async () => {
  const write = vi.fn().mockRejectedValueOnce(new StructuredApiError(503, { code: "tenant_migration_gate_unavailable", detail: "Service unavailable." }))
    .mockResolvedValueOnce({ ...order, status: "cancelled" });
  request.mockImplementation((_path, init) => init?.method === "POST" ? write() : Promise.resolve(order) as never);
  const client = show();
  fireEvent.click((await dialog()).getByRole("button", { name: "Cancel order" }));
  const retry = await screen.findByRole("button", { name: "Retry" });
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 503, code: "tenant_migration_gate_unavailable" });
  fireEvent.click(retry);
  await waitFor(() => expect(client.getQueryState(list)?.isInvalidated).toBe(true));
  expect(request.mock.calls.filter(([, init]) => init?.method)).toEqual([[cancelPath, post], [cancelPath, post]]);
});
