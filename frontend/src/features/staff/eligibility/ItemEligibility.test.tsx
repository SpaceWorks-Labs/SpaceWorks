import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest } from "../../../lib/api";
import { ItemEligibility } from "./ItemEligibility";

vi.mock("../../../lib/api", () => ({ staffRequest: vi.fn<typeof staffRequest>() }));

const choices = { plans: [], units: [], smart_groups: [], organisations: [], certifications: [] };
const data = { audiences: [], choices, areas: [{ area: "booking", legacy_audience: "members", default: { audience: "members" },
  item_prefix: "room", overrides: [{ item_key: "room:4", rule: { audience: "staff" } }] }] };

beforeEach(() => {
  vi.mocked(staffRequest).mockReset();
  vi.mocked(staffRequest).mockResolvedValue(data);
});

function mount(itemKey: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><ItemEligibility makerspaceId={7} area="booking" itemKey={itemKey} /></QueryClientProvider>);
}

it("shows the item's own override and saves a change for that item only", async () => {
  mount("room:4");
  const region = await screen.findByRole("region", { name: "Who can use this" });
  const select = within(region).getByRole<HTMLSelectElement>("combobox", { name: "Who can use this" });
  expect(select.value).toBe("staff");
  fireEvent.change(select, { target: { value: "signed_in" } });
  fireEvent.click(screen.getByRole("button", { name: "Save for this item" }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/7/eligibility/booking", {
    method: "PUT", body: JSON.stringify({ item_key: "room:4", rule: { audience: "signed_in" } }) }));
});

it("falls back to the space default when the item has no override, and clears with null", async () => {
  mount("room:9");
  const region = await screen.findByRole("region", { name: "Who can use this" });
  const select = within(region).getByRole<HTMLSelectElement>("combobox", { name: "Who can use this" });
  expect(select.value).toBe("");
  expect(select.options[0].textContent).toContain("Members of this space");
  fireEvent.click(screen.getByRole("button", { name: "Use the space default" }));
  fireEvent.click(within(screen.getByRole("dialog", { name: "Remove eligibility override?" })).getByRole("button", { name: "Remove override" }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/7/eligibility/booking", {
    method: "PUT", body: JSON.stringify({ item_key: "room:9", rule: null }) }));
});

it("renders nothing when the settings cannot be read (not a Space Manager)", async () => {
  vi.mocked(staffRequest).mockRejectedValue(Object.assign(new Error("forbidden"), { status: 403 }));
  mount("room:4");
  await waitFor(() => expect(staffRequest).toHaveBeenCalled());
  expect(screen.queryByRole("region", { name: "Who can use this" })).toBeNull();
});

it("shows an outage with a retry instead of hiding the section (screens-04 F15)", async () => {
  vi.mocked(staffRequest).mockRejectedValueOnce(Object.assign(new Error("Server error"), { status: 500 }));
  mount("room:4");
  fireEvent.click(await screen.findByRole("button", { name: "Retry" }));
  expect(await screen.findByRole("region", { name: "Who can use this" })).toBeInTheDocument();
});

it("keeps a rule that was changed again while the first save was still on its way", async () => {
  mount("room:4");
  const region = await screen.findByRole("region", { name: "Who can use this" });
  const select = within(region).getByRole<HTMLSelectElement>("combobox", { name: "Who can use this" });
  let answer!: (value: unknown) => void;
  vi.mocked(staffRequest).mockImplementation((_path, init) => init?.method === "PUT"
    ? new Promise(resolve => { answer = resolve; }) : Promise.resolve(data) as Promise<never>);
  fireEvent.change(select, { target: { value: "signed_in" } });
  fireEvent.click(screen.getByRole("button", { name: "Save for this item" }));
  await waitFor(() => expect(answer).toBeTypeOf("function"));
  fireEvent.change(select, { target: { value: "members" } });
  answer(data);
  await waitFor(() => expect(screen.getByRole("button", { name: "Save for this item" })).toBeEnabled());
  expect(select.value).toBe("members");
});
