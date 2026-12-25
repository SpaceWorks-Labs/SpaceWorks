/** screens-04 F9: a neighbouring setting refetches the rate card; typed prices stay. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { StructuredApiError } from "../../../lib/api/errors";
import { createQueryClient } from "../../../lib/queryClient";
import { pricingKeys } from "./pricingApi";
import { PricingDomainCard } from "./PricingDomainCard";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

it("keeps a typed price when the card is refetched in another currency", async () => {
  let currency = "usd";
  staffRequest.mockImplementation(async () => ({ domain: "bookings", label: "Bookings", enabled: true, currency, mode: "paid", stored: true, editable: true,
    via: "space_manager", locked: false, refusal: null, lending: null, lines: [{ component: "slot", label: "Slot", unit: "booking", has_cap: false, has_grace: false,
      has_increment: false, has_minimum: false, discountable: true, staff_set: false, prefill_only: false, read_only: false, amount: "2.00", cap: null }] }));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><PricingDomainCard makerspaceId={7} domain="bookings" /></QueryClientProvider>);
  fireEvent.change(await screen.findByLabelText("Slot amount (USD)"), { target: { value: "7.50" } });
  currency = "inr";
  await act(async () => { await client.invalidateQueries({ queryKey: pricingKeys.card(7, "bookings") }); });
  expect(await screen.findByLabelText("Slot amount (INR)")).toHaveValue("7.50");
  fireEvent.click(screen.getByRole("button", { name: /Discard/ }));
  expect(screen.getByLabelText("Slot amount (INR)")).toHaveValue("2.00");
});

// screens-02b-r3 F1: `lines` was one array, so one typed price put every other line back.
it("a colleague's change to another line shows after a reload and is not put back by the save", async () => {
  let night = "3.00"; let version = "v1";
  const line = (component: string, label: string, amount: string) => ({ component, label, unit: "booking", has_cap: false, has_grace: false, has_increment: false,
    has_minimum: false, discountable: true, staff_set: false, prefill_only: false, read_only: false, amount, cap: null });
  const card = () => ({ domain: "events", label: "Events", enabled: true, currency: "usd", mode: "paid", stored: true, editable: true, via: "space_manager",
    locked: false, refusal: null, lending: null, version, lines: [line("slot", "Slot", "2.00"), line("night", "Night", night)] });
  staffRequest.mockReset();
  staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (!init?.method) return card();
    if (JSON.parse(String(init.body)).expected_version !== version) throw new StructuredApiError(409, { code: "stale_version", detail: "Someone changed these prices." });
    return String(path).endsWith("/impact") ? { domain: "events", currency: "usd", items_checked: 0, changed: 0, truncated: false, changes: [] } : card();
  });
  render(<QueryClientProvider client={createQueryClient()}><PricingDomainCard makerspaceId={7} domain="events" /></QueryClientProvider>);
  fireEvent.change(await screen.findByLabelText("Slot amount (USD)"), { target: { value: "7.50" } });
  night = "8.00"; version = "v2";
  fireEvent.click(screen.getByRole("button", { name: /^Save/ }));
  await waitFor(() => expect(screen.getByLabelText("Night amount (USD)")).toHaveValue("8.00"));
  expect(screen.getByLabelText("Slot amount (USD)")).toHaveValue("7.50");
  expect(screen.getByRole("alert")).toHaveTextContent(/Someone changed this/);
  fireEvent.click(screen.getByRole("button", { name: /^Save/ }));
  await waitFor(() => expect(JSON.parse(String(staffRequest.mock.calls.filter(([, init]) => init?.method).at(-1)![1].body)))
    .toMatchObject({ expected_version: "v2", lines: [{ component: "slot", amount: "7.50" }, { component: "night", amount: "8.00" }] }));
});

// screens-02b-r4 F11: the window listed what the old prices would change, and a second press saved over the new ones.
it("a save refused by a colleague's save closes the window, and the next save shows a new preview", async () => {
  let version = "v1"; let changed = 1; const saves: unknown[] = [];
  const line = { component: "slot", label: "Slot", unit: "booking", has_cap: false, has_grace: false, has_increment: false, has_minimum: false, discountable: true,
    staff_set: false, prefill_only: false, read_only: false, amount: "2.00", cap: null };
  const card = () => ({ domain: "events", label: "Events", enabled: true, currency: "usd", mode: "paid", stored: true, editable: true, via: "space_manager",
    locked: false, refusal: null, lending: null, version, lines: [line] });
  staffRequest.mockReset();
  staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (!init?.method) return card();
    if (String(path).endsWith("/impact")) return { domain: "events", currency: "usd", items_checked: 3, changed, truncated: false, changes: [] };
    saves.push(JSON.parse(String(init.body)).expected_version);
    if (saves.at(-1) !== version) throw new StructuredApiError(409, { code: "stale_version", detail: "Someone changed these prices." });
    return card();
  });
  render(<QueryClientProvider client={createQueryClient()}><PricingDomainCard makerspaceId={7} domain="events" /></QueryClientProvider>);
  fireEvent.change(await screen.findByLabelText("Slot amount (USD)"), { target: { value: "7.50" } });
  fireEvent.click(screen.getByRole("button", { name: /^Save/ }));
  const dialog = await screen.findByRole("dialog");
  version = "v2"; changed = 2;
  fireEvent.click(within(dialog).getByRole("button", { name: "Save prices" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(await screen.findByText(/Someone changed this/)).toBeVisible();
  expect(screen.getByLabelText("Slot amount (USD)")).toHaveValue("7.50");
  const previews = () => staffRequest.mock.calls.filter(([path]) => String(path).endsWith("/impact")).length;
  expect([previews(), saves]).toEqual([1, ["v1"]]);
  await waitFor(() => expect(screen.getByRole("button", { name: /^Save/ })).toBeEnabled());
  fireEvent.click(screen.getByRole("button", { name: /^Save/ }));
  await screen.findByRole("dialog");
  expect([previews(), saves]).toEqual([2, ["v1"]]);
});
