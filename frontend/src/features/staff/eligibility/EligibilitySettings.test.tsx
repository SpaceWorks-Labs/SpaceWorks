import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest } from "../../../lib/api";
import { EligibilitySettings } from "./EligibilitySettings";

vi.mock("../../../lib/api", () => ({ staffRequest: vi.fn<typeof staffRequest>() }));

const area = (name: string, extra = {}) => ({ area: name, legacy_audience: "members", default: null,
  item_prefix: null, overrides: [], ...extra });
const choices = { plans: [{ id: 3, name: "Gold" }], units: [{ id: 8, name: "North" }], smart_groups: [{ id: 5, name: "Alumni" }],
  organisations: [{ id: 2, name: "Partner" }], certifications: [{ id: 6, name: "Laser induction" }] };
const data = { audiences: ["public", "members"], choices, areas: [
  area("booking", { item_prefix: "room", overrides: [{ item_key: "room:4", rule: { audience: "staff" } }] }),
  area("shop", { legacy_audience: "public" }) ] };

beforeEach(() => {
  vi.mocked(staffRequest).mockReset();
  vi.mocked(staffRequest).mockResolvedValue(data);
});

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><EligibilitySettings makerspaceId={7} /></QueryClientProvider>);
}

it("shows every area with its built-in behaviour and saves a rule", async () => {
  mount();
  const bookings = await screen.findByRole("region", { name: "Bookings" });
  expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/7/eligibility");
  expect(screen.getByRole("region", { name: "Shop" })).toBeInTheDocument();
  expect(bookings).toHaveTextContent("room:4: Staff only");
  const select = within(bookings).getByRole("combobox", { name: "Who can use this" });
  fireEvent.change(select, { target: { value: "members" } });
  fireEvent.click(bookings.querySelectorAll("input[type=checkbox]")[0]);
  fireEvent.click(screen.getAllByRole("button", { name: "Save" })[0]);
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/7/eligibility/booking", {
    method: "PUT", body: JSON.stringify({ item_key: "", rule: { audience: "members", good_standing: true } }) }));
});

it("removes one item override", async () => {
  mount();
  fireEvent.click(await screen.findByRole("button", { name: "Remove the override for room:4" }));
  fireEvent.click(within(screen.getByRole("dialog", { name: "Remove eligibility override?" })).getByRole("button", { name: "Remove override" }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/7/eligibility/booking", {
    method: "PUT", body: JSON.stringify({ item_key: "room:4", rule: null }) }));
});

it("will not save a plan rule until a plan is chosen", async () => {
  mount();
  const shop = await screen.findByRole("region", { name: "Shop" });
  fireEvent.change(within(shop).getByRole("combobox", { name: "Who can use this" }), { target: { value: "plans" } });
  expect(await screen.findByRole("button", { name: "Save" })).toBeDisabled();
});

it("offers a picker for every audience that needs one and sends the chosen id", async () => {
  mount();
  const shop = await screen.findByRole("region", { name: "Shop" });
  const audience = within(shop).getByRole("combobox", { name: "Who can use this" });
  const cases: [string, string, string, Record<string, unknown>][] = [
    ["plans", "Plan", "3", { plan_ids: [3] }], ["units", "Unit", "8", { unit_ids: [8] }],
    ["smart_group", "Smart group", "5", { smart_group_id: 5 }], ["organisation", "Organisation", "2", { organisation_ids: [2] }],
    ["certified_for", "Certification", "6", { certification_type_ids: [6] }] ];
  for (const [value, label, id, extra] of cases) {
    fireEvent.change(audience, { target: { value } });
    fireEvent.change(await screen.findByLabelText(label), { target: { value: id } });
    vi.mocked(staffRequest).mockClear();
    fireEvent.click(within(shop).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/7/eligibility/shop", {
      method: "PUT", body: JSON.stringify({ item_key: "", rule: { audience: value, ...extra } }) }));
  }
});
