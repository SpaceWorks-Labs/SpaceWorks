import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest, StructuredApiError } from "../../../../lib/api";
import { communityKeys, type CommunityPolicy } from "../../../community/api";
import { CommunityPolicySettings } from "../../../community/settings/CommunityPolicySettings";
import { GuestWaiverSettings } from "../../../community/settings/GuestWaiverSettings";
import { guestKeys, type DayPassProduct, type GuestPassPolicy } from "../../api";
import { DayPassProductsSettings } from "../DayPassProductsSettings";
import { GuestPassPolicySettings } from "../GuestPassPolicySettings";

vi.mock("../../../../lib/api", async (original) => ({
  ...(await original<typeof import("../../../../lib/api")>()), staffRequest: vi.fn(),
}));

const base = "/admin/makerspaces/3";
const guestPath = base + "/guest-pass-policy";
const communityPath = base + "/community-policy";
const productsPath = base + "/day-pass-products";
const guest: GuestPassPolicy = {
  guest_borrowing_mode: "none", guest_machine_mode: "none", sponsored_liability: "guest",
  walk_in_registration_creates: "guest_pass", waiver_required_on_site: true, waiver_gate_without_passes: false,
  sponsor_min_tenure_days: 0, max_concurrent_guests_per_sponsor: 2, sponsor_must_be_present: false,
  visits_before_join_prompt: 3, hard_visit_cap: null, day_pass_daily_cap: null,
};
const community: CommunityPolicy = {
  minors_admitted: false, minors_minimum_age: 13, adult_age: 18, guardian_must_be_present: true, minors_may_borrow: false,
  minors_may_use_machines: false, consent_valid_days: 365, volunteer_minutes_per_credit: 0, volunteer_credit_kind: "discount",
  volunteer_credit_amount: "0.00", volunteer_credit_days: 0, join_followup_enabled: false, join_followup_delay_hours: 24,
};
const product: DayPassProduct = {
  id: 4, name: "Weekend pass", amount: "0.00", currency: "", entitlements: {}, daily_cap: null,
  is_public: true, is_active: true, archived_at: null,
};

beforeEach(() => { vi.mocked(staffRequest).mockReset(); });
function mount(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return { client, invalidate };
}
function communitySettings() {
  return <CommunityPolicySettings makerspaceId={3} flags={{ minors: true, volunteer: false, joinFunnel: false }} />;
}
const writes = () => vi.mocked(staffRequest).mock.calls.filter(([, options]) => options?.method);

it.each([
  ["community policy", communityPath, communitySettings],
  ["waiver policy", guestPath, () => <GuestWaiverSettings makerspaceId={3} passesOn={false} />],
  ["guest policy", guestPath, () => <GuestPassPolicySettings makerspaceId={3} />],
  ["day-pass products", productsPath, () => <DayPassProductsSettings makerspaceId={3} />],
] as const)("shows a 403 for %s without editable controls or Retry", async (_screen, path, node) => {
  const detail = "You do not have permission to perform this action.";
  const error = new StructuredApiError(403, { code: "permission_denied", detail });
  vi.mocked(staffRequest).mockRejectedValue(error);
  mount(node());
  expect(await screen.findByText(detail)).toBeVisible();
  expect(error).toMatchObject({ status: 403, code: "permission_denied" });
  expect(staffRequest).toHaveBeenCalledExactlyOnceWith(path);
  expect(screen.queryByRole("button", { name: /Save changes|Add a day pass|Retry|Try again/ })).not.toBeInTheDocument();
  expect(screen.queryByRole("switch")).not.toBeInTheDocument();
});

it("patches the community change once while pending and stores the response in cache", async () => {
  const saved = { ...community, minors_admitted: true };
  let resolve: () => void = () => { throw new Error("Save has not started"); };
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === communityPath && !options) return community;
    if (path === communityPath && options?.method === "PATCH") return new Promise((done) => { resolve = () => done(saved); });
    throw new Error("Unexpected request: " + path);
  });
  const { client } = mount(communitySettings());
  fireEvent.click(await screen.findByRole("switch", { name: "Admit people under the adult age" }));
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  const pending = await screen.findByRole("button", { name: "Saving…" });
  expect(pending).toBeDisabled();
  fireEvent.submit(pending.closest("form")!);
  expect(writes()).toEqual([[communityPath, { method: "PATCH", body: JSON.stringify({ minors_admitted: true }) }]]);
  resolve();
  await waitFor(() => expect(client.getQueryData(communityKeys.policy(3))).toEqual(saved));
});

it("puts invalid community age on its field and keeps the draft", async () => {
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === communityPath && !options) return community;
    if (path === communityPath && options?.method === "PATCH") {
      throw new StructuredApiError(400, { adult_age: ["Ensure this value is greater than or equal to 16."] });
    }
    throw new Error("Unexpected request: " + path);
  });
  const { client } = mount(communitySettings());
  const age = await screen.findByRole("spinbutton", { name: "Adult age" });
  fireEvent.change(age, { target: { value: "15" } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  expect(await screen.findByText("Ensure this value is greater than or equal to 16.")).toBeVisible();
  expect(age).toHaveAttribute("aria-invalid", "true");
  expect(age).toHaveValue(15);
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(client.getQueryData(communityKeys.policy(3))).toEqual(community);
});

it("keeps a visitor waiver edit during an outage and updates the shared policy cache after Retry", async () => {
  let attempts = 0;
  const saved = { ...guest, waiver_gate_without_passes: true };
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === guestPath && !options) return guest;
    if (path === guestPath && options?.method === "PATCH") {
      if (++attempts === 1) throw new StructuredApiError(503, { code: "service_unavailable", detail: "Service unavailable." });
      return saved;
    }
    throw new Error("Unexpected request: " + path);
  });
  const { client } = mount(<GuestWaiverSettings makerspaceId={3} passesOn={false} />);
  const gate = await screen.findByRole("switch", { name: "Ask for the waiver while guest passes are off" });
  fireEvent.click(gate);
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  expect(await screen.findByText("Service unavailable.")).toBeVisible();
  expect(gate).toBeChecked();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(client.getQueryData(guestKeys.policy(3))).toEqual(saved));
  const request = [guestPath, { method: "PATCH", body: JSON.stringify({ waiver_required_on_site: true, waiver_gate_without_passes: true }) }];
  expect(writes()).toEqual([request, request]);
});

it("keeps the guest rule draft when only waiver settings remain writable", async () => {
  const detail = "Only the waiver gate can change while guest passes are off.";
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === guestPath && !options) return guest;
    if (path === guestPath && options?.method === "PATCH") throw new StructuredApiError(400, { hard_visit_cap: [detail] });
    throw new Error("Unexpected request: " + path);
  });
  const { client } = mount(<GuestPassPolicySettings makerspaceId={3} />);
  const cap = await screen.findByRole("spinbutton", { name: "Visit limit" });
  fireEvent.change(cap, { target: { value: "6" } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  expect(await screen.findByText(detail)).toBeVisible();
  expect(cap).toHaveValue(6);
  expect(cap).toHaveAttribute("aria-invalid", "true");
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(client.getQueryData(guestKeys.policy(3))).toEqual(guest);
});

it("patches the selected day-pass product and refreshes guest-pass queries", async () => {
  const edited = { ...product, name: "Studio day" };
  let saved = false;
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === productsPath && !options) return [saved ? edited : product];
    if (path === productsPath + "/4" && options?.method === "PATCH") { saved = true; return edited; }
    if (path === "/admin/makerspace/3/profile") return { default_currency: "usd" }; // a blank currency is the space's (line-web-04b r5 F4)
    throw new Error("Unexpected request: " + path);
  });
  const { invalidate } = mount(<DayPassProductsSettings makerspaceId={3} />);
  const edit = await screen.findByRole("button", { name: "Edit" });
  await waitFor(() => expect(edit).toBeEnabled()); // a blank currency waits for the space's (line-web-04b r5 F4)
  fireEvent.click(edit);
  const dialog = within(screen.getByRole("dialog", { name: "Edit day pass" }));
  fireEvent.change(dialog.getByLabelText("Name"), { target: { value: "Studio day" } });
  fireEvent.click(dialog.getByRole("button", { name: "Save day pass" }));
  expect(await screen.findByText("Studio day")).toBeVisible();
  expect(writes()).toEqual([[productsPath + "/4", { method: "PATCH", body: JSON.stringify({
    name: "Studio day", amount: "0.00", currency: "", daily_cap: null, is_public: true, is_active: true, entitlements: {},
  }) }]]);
  expect(invalidate).toHaveBeenCalledExactlyOnceWith({ queryKey: guestKeys.all(3) });
});

it("puts a refused daily cap on the day-pass product field", async () => {
  const detail = "Ensure this value is less than or equal to 1000.";
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === productsPath && !options) return [product];
    if (path === productsPath + "/4" && options?.method === "PATCH") throw new StructuredApiError(400, { daily_cap: [detail] });
    if (path === "/admin/makerspace/3/profile") return { default_currency: "usd" }; // a blank currency is the space's (line-web-04b r5 F4)
    throw new Error("Unexpected request: " + path);
  });
  const { invalidate } = mount(<DayPassProductsSettings makerspaceId={3} />);
  const edit = await screen.findByRole("button", { name: "Edit" });
  await waitFor(() => expect(edit).toBeEnabled()); // a blank currency waits for the space's (line-web-04b r5 F4)
  fireEvent.click(edit);
  const dialog = within(screen.getByRole("dialog", { name: "Edit day pass" }));
  const cap = dialog.getByLabelText("Passes per day");
  // The editor is a real form now: a cap below its minimum is stopped in the browser and nothing is sent.
  fireEvent.change(cap, { target: { value: "0" } });
  fireEvent.click(dialog.getByRole("button", { name: "Save day pass" }));
  expect(cap).toBeInvalid();
  expect(writes()).toEqual([]);
  // A cap the browser accepts but the server refuses lands on the same field.
  fireEvent.change(cap, { target: { value: "5000" } });
  fireEvent.click(dialog.getByRole("button", { name: "Save day pass" }));
  expect(await dialog.findByText(detail)).toBeVisible();
  expect(cap).toHaveAttribute("aria-invalid", "true");
  expect(cap).toHaveValue("5000"); // line-web-04b r4 F1: a text box read by lib/typedNumber.ts
  expect(writes()).toHaveLength(1);
  expect(dialog.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
});

it("confirms archiving after showing the effect on new and existing passes", async () => {
  let archived = false;
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === productsPath && !options) return [archived ? { ...product, archived_at: "2026-12-03" } : product];
    if (path === productsPath + "/4/archive" && options?.method === "POST") { archived = true; return {}; }
    throw new Error("Unexpected request: " + path);
  });
  const { invalidate } = mount(<DayPassProductsSettings makerspaceId={3} />);
  const archive = await screen.findByRole("button", { name: "Archive" });
  fireEvent.click(archive);
  const dialog = within(screen.getByRole("dialog"));
  expect(dialog.getByText("The day pass will go off sale. Existing passes stay on record, and you cannot put this product back on sale.")).toBeVisible();
  fireEvent.click(dialog.getByRole("button", { name: "Cancel" }));
  expect(writes()).toEqual([]);
  fireEvent.click(archive);
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Archive" }));
  expect(await screen.findByText("Archived")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
  expect(writes()).toEqual([[productsPath + "/4/archive", { method: "POST", body: "{}" }]]);
  expect(invalidate).toHaveBeenCalledExactlyOnceWith({ queryKey: guestKeys.all(3) });
});

it("creates a free day-pass product with the selected entitlements and refreshes the list", async () => {
  let created = false;
  const newProduct = { ...product, name: "Open day", entitlements: { machines: "supervised" } };
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === productsPath && !options) return created ? [newProduct] : [];
    if (path === productsPath && options?.method === "POST") { created = true; return newProduct; }
    throw new Error("Unexpected request: " + path);
  });
  const { invalidate } = mount(<DayPassProductsSettings makerspaceId={3} />);
  fireEvent.click(await screen.findByRole("button", { name: "Add a day pass" }));
  const dialog = within(screen.getByRole("dialog", { name: "Add a day pass" }));
  fireEvent.change(dialog.getByLabelText("Name"), { target: { value: "Open day" } });
  fireEvent.change(dialog.getByLabelText("Machine use on this pass"), { target: { value: "supervised" } });
  fireEvent.click(dialog.getByRole("button", { name: "Save day pass" }));
  expect(await screen.findByText("Open day")).toBeVisible();
  expect(writes()).toEqual([[productsPath, { method: "POST", body: JSON.stringify({
    name: "Open day", amount: "0", currency: "", daily_cap: null, is_public: true, is_active: true,
    entitlements: { machines: "supervised" },
  }) }]]);
  expect(invalidate).toHaveBeenCalledExactlyOnceWith({ queryKey: guestKeys.all(3) });
});

it("preserves the community draft when the minor settings capability switches off before save", async () => {
  const detail = "Turn on membership.minors to change these settings.";
  const error = new StructuredApiError(403, { code: "feature_disabled", detail });
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === communityPath && !options) return community;
    if (path === communityPath && options?.method === "PATCH") throw error;
    throw new Error("Unexpected request: " + path);
  });
  const { client } = mount(communitySettings());
  const admits = await screen.findByRole("switch", { name: "Admit people under the adult age" });
  fireEvent.click(admits);
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  expect(await screen.findByText(detail)).toBeVisible();
  expect(error).toMatchObject({ status: 403, code: "feature_disabled" });
  expect(admits).toBeChecked();
  expect(writes()).toEqual([[communityPath, { method: "PATCH", body: JSON.stringify({ minors_admitted: true }) }]]);
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(client.getQueryData(communityKeys.policy(3))).toEqual(community);
});
