import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { TicketedFiltersBar } from "../eventRoster/RegistrationFilters";
import { EventAddonsEditor } from "./EventAddonsEditor";
import { SeriesPassTypes } from "./SeriesPassTypes";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest: request }));
vi.mock("../useStaffChargesOn", () => ({ useStaffChargesOn: () => true }));
const show = (ui: ReactElement) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>);
const writes = () => request.mock.calls.filter(([, init]) => init?.method && init.method !== "GET").map(([path, init]) => ({ path: String(path), method: init.method, body: JSON.parse(init.body) }));
const shirt = { id: 5, name: "T-shrit", description: "", kind: "merch", amount: "50.00", currency: "INR", stock: 0, per_order_limit: 0, is_active: true, remaining: null, sold: 0,
  variants: [{ id: 1, label: "S", stock: 4, is_active: true }, { id: 2, label: "M", stock: 0, is_active: true }] };
const pass = { id: 7, name: "Season", amount: "900.00", currency: "INR", capacity: 0, occurrence_refund_amount: "0.00", sales_end_at: null, is_active: true, sold: 2 };
beforeEach(() => { request.mockReset(); });
const serve = (row: object) => request.mockImplementation(async (_path: string, init?: RequestInit) => init?.method ? row : { count: 1, next: null, previous: null, results: [row] });

describe("a ticket extra can be corrected after it was made (screens-03 F22)", () => {
  it("edits the name, price and the stock of each size", async () => {
    serve(shirt);
    show(<EventAddonsEditor eventId={9} currency="INR" />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit T-shrit" }));
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "T-shirt" } });
    fireEvent.change(screen.getByLabelText("Price (INR)"), { target: { value: "500" } });
    fireEvent.change(screen.getByLabelText("Stock of M (0 = unlimited)"), { target: { value: "12" } });
    fireEvent.click(screen.getByRole("button", { name: "Save add-on" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0]).toEqual({ path: "/admin/event-addons/5/", method: "PATCH",
      body: { name: "T-shirt", amount: "500", kind: "merch", stock: 0, variants: [{ label: "S", stock: 4 }, { label: "M", stock: 12 }] } });
    expect(await screen.findByRole("button", { name: "Add add-on" })).toBeInTheDocument();
  });

  it("keeps the price of an add-on people bought", async () => {
    serve({ ...shirt, sold: 1 });
    show(<EventAddonsEditor eventId={9} currency="INR" />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit T-shrit" }));
    expect(screen.getByLabelText("Price (INR)")).toBeDisabled();
  });

  it("renames a pass that was sold without touching its price", async () => {
    serve(pass);
    show(<SeriesPassTypes seriesId={4} />);
    fireEvent.click(await screen.findByRole("button", { name: "Edit Season" }));
    expect(screen.getByLabelText("Price")).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Season pass" } });
    fireEvent.click(screen.getByRole("button", { name: "Save pass" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0]).toMatchObject({ path: "/admin/event-pass-types/7/", method: "PATCH", body: { name: "Season pass", amount: "900.00" } });
  });
});

it("offers ticket types beyond the first page in the roster filter (screens-03 F25)", async () => {
  request.mockImplementation(async (path: string) => path.includes("page=2")
    ? { count: 2, next: null, previous: null, results: [{ id: 2, name: "Late bird" }] }
    : { count: 2, next: "more", previous: null, results: [{ id: 1, name: "Early bird" }] });
  show(<TicketedFiltersBar eventId={9} value={{}} onChange={() => {}} />);
  expect(await screen.findByRole("option", { name: "Late bird" })).toBeInTheDocument();
});
