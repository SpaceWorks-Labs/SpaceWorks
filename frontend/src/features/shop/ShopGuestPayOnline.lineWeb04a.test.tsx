/** line-web-04a P3-F9 (already fixed in the tree; this pins it): a server checkout URL that is not https is never followed. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { ShopBuyerOrder } from "./shopApi";
import { ShopGuestPayOnline } from "./ShopGuestPayOnline";

const restart = vi.hoisted(() => vi.fn());
vi.mock("./shopApi", async original => ({ ...(await original<typeof import("./shopApi")>()), restartGuestCheckout: restart }));

const assign = vi.fn();
const realLocation = window.location;
beforeEach(() => { assign.mockReset(); Object.defineProperty(window, "location", { value: { ...realLocation, assign }, writable: true }); });
afterEach(() => { Object.defineProperty(window, "location", { value: realLocation, writable: true }); });

it("refuses a javascript: checkout address and says so", async () => {
  restart.mockResolvedValue({ checkout_url: "javascript:alert(1)" });
  const order = { status: "awaiting_payment", amount_due: "50.00" } as unknown as ShopBuyerOrder;
  render(<QueryClientProvider client={new QueryClient()}><ShopGuestPayOnline slug="lab" token="tok" order={order} payOnline /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Pay online" }));
  expect(await screen.findByRole("alert")).toBeInTheDocument();
  expect(assign).not.toHaveBeenCalled();
});
