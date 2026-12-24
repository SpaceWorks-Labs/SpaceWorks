/** line-web-04a-r4 F2 / decision 2306: the staff order list reads on the space's clock, and the event-merch picker on
 *  the event's own clock, else the space's, naming the zone when it is not the reader's. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { StaffListContext } from "../StaffListContext";
import { ShopEventOffers } from "./ShopEventOffers";
import { ShopOrders } from "./ShopOrders";
import { shopAccess } from "./shopAccess";

const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const zone = "Pacific/Chatham";
const wrap = (children: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter initialEntries={["/m/lab/admin/shop/orders"]}><StaffListContext.Provider value={{ ownerName: "", canShare: false,
    makerspace: { id: 4, timezone: zone } }}>{children}</StaffListContext.Provider></MemoryRouter></QueryClientProvider>);

beforeEach(() => { api.staffRequest.mockReset(); });

it("lists staff orders on the space's clock", async () => {
  api.staffRequest.mockResolvedValue({ count: 1, next: null, previous: null, status_counts: {}, results: [{ id: 7, status: "paid",
    channel: "online", buyer_name: "Asha", total: "10.00", currency: "INR", pickup_code: "AB12", created_at: "2026-12-19T12:30:00Z" }] });
  wrap(<ShopOrders makerspaceId={4} access={shopAccess(["manage_shop"], false, { enabled_modules: ["shop"], enabled_features: [] })} />);
  expect(await screen.findByText(/Dec 20, 2026, 2:15\sAM GMT\+13:45/)).toBeVisible();
});

it("names an event's start on the event's clock, else the space's", async () => {
  api.staffRequest.mockImplementation((path: string) => Promise.resolve(path.includes("event-offers")
    ? [{ id: 41, title: "Fair", starts_at: "2027-04-04T20:15:00Z", timezone_name: zone, status: "published", variant_ids: [] },
      { id: 42, title: "Swap", starts_at: "2026-12-19T12:30:00Z", status: "published", variant_ids: [] }]
    : { count: 0, next: null, previous: null, results: [] }));
  wrap(<ShopEventOffers makerspaceId={4} />);
  expect(await screen.findByRole("option", { name: /^Fair \(Apr 5, 2027, 9:00\sAM GMT\+12:45\)$/ })).toBeInTheDocument();
  expect(screen.getByRole("option", { name: /^Swap \(Dec 20, 2026, 2:15\sAM GMT\+13:45\)$/ })).toBeInTheDocument();
});
