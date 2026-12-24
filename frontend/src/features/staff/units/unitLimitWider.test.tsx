// unit-scope-wider-3 (decision 2296): what the server refuses a role limited to one unit is switched off or explained.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { newQuizSchema } from "../../forms/quizApi";
import { QuizDesk } from "../../forms/QuizDesk";
import type { Device } from "../devicesApi";
import { ReimbursementProgramme } from "../eventReimbursements/ReimbursementProgramme";
import { ReimbursementRequests } from "../eventReimbursements/ReimbursementRequests";
import { StaffClaimForm } from "../eventReimbursements/StaffClaimForm";
import { DeviceIdentitySection } from "../panels/DeviceIdentitySection";
import { AdapterBindings } from "../panels/machine/adapters/AdapterBindings";
import type { AdapterSummary, AdapterSwitches } from "../panels/machine/adapters/adaptersApi";
import { markBoughtError } from "../panels/MarkBoughtDialog";
import { ProcurementRow, type ToBuyItem } from "../panels/ProcurementPanelRows";

const { request } = vi.hoisted(() => ({ request: vi.fn<(path: string, init?: RequestInit) => Promise<unknown>>() }));
vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest: request }));

const WHY = "Your role is limited to one unit, so you can't change this.";
const refusal = new StructuredApiError(403, { code: "unit_scope_forbids", detail: "no" });
const scope = { actorId: 1, makerspaceId: 7, eventId: 5 };
const quiz = { id: 4, title: "Laser safety", description: "", revision: 1, archived_at: null, created_at: "2026-11-01T09:00:00Z",
  updated_at: "2026-11-01T09:00:00Z", question_count: 1, attempts: 2 };
const travel = (budget: object) => ({ id: 3, uuid: "u", version: 1, state: "requested", kind: "travel", member_id: 9, owner_label: "Asha",
  currency: "INR", estimated_total_minor: 5000, category_estimates: [], submitted_at: null, reason_code: "", budget, award: null,
  allowed_actions: ["decide"], tiers: [] });

function serve(scoped: boolean) {
  request.mockImplementation(async path => {
    if (path.includes("/member-units")) return { levels: [], templates: [], limit: null, used: 1, scoped, limited_staff: null, units: [] };
    if (path.endsWith("/versions")) return { current: 1, results: [] };
    if (path.includes("/quizzes/4")) return { ...quiz, schema: newQuizSchema() };
    if (path.includes("/quizzes")) return { count: 1, next: null, previous: null, results: [quiz] };
    if (path.includes("/reimbursements/requests/")) return { count: 1, next: null, previous: null, state_counts: { requested: 1 },
      results: [travel(scoped ? { pool_id: 1, pool_version: 2 } : { pool_id: 1, pool_version: 2, available_minor: 90000 })] };
    if (path.endsWith("/staff-claims/")) return { initialized: true, currency: "INR", allowed_categories: ["rail"] };
    if (path.includes("/reimbursements/programme/")) { if (scoped) throw refusal; return { initialized: false }; }
    return [];
  });
}
const wrap = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
const device = (over: Partial<Device>) => ({ id: "d", makerspace: 7, name: "Bridge", kind: "adapter", status: "active", key_fingerprint: "abc",
  key_version: 1, offline_threshold_seconds: 300, ...over } as Device);
const item = (over: Partial<ToBuyItem>): ToBuyItem => ({ id: 4, kind: "hardware", machine_type: null, machine_type_name: null, name: "Glue",
  quantity: 2, link: "", status: "requested", estimated_unit_cost: null, vendor_name: "", actual_unit_cost: null, purchaser_username: null,
  ordered_at: null, received_at: null, moved_to_inventory_at: null, resulting_product: null, resulting_pool: null, resulting_machine: null,
  source_pool: null, created_by_username: null, receipts: [], ...over });

beforeEach(() => { request.mockReset(); });

describe("a role limited to one unit", () => {
  beforeEach(() => serve(true));

  it("reads the space's tests, results and attempts, and changes none", async () => {
    wrap(<QuizDesk makerspaceId={7} />);
    expect(await screen.findByText(WHY)).toBeVisible();
    for (const name of [/New test/, /Archive Laser safety/, /Edit Laser safety/]) expect(screen.queryByRole("button", { name })).toBeNull();
    expect(screen.getByRole("button", { name: "Results of Laser safety" })).toBeEnabled();
    fireEvent.click(screen.getByRole("button", { name: "View Laser safety" }));
    expect(await screen.findByLabelText("Test title")).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Save changes" })).toBeNull();
    expect(screen.getByRole("button", { name: "Close" })).toBeEnabled();
  });

  it("cannot get a new key for an adapter in use, but can for another device", async () => {
    const { unmount } = wrap(<DeviceIdentitySection device={device({})} onGrant={vi.fn()} />);
    expect(await screen.findByText(WHY)).toBeVisible();
    expect(screen.getByRole("button", { name: "Rotate key" })).toBeDisabled();
    unmount();
    wrap(<DeviceIdentitySection device={device({ kind: "label_printer" })} onGrant={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Rotate key" })).toBeEnabled();
  });

  it("is told why the event's travel budget is closed", async () => {
    wrap(<ReimbursementProgramme scope={scope} />);
    expect(await screen.findByText(WHY)).toBeVisible();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("files a claim without being told what the budget has left", async () => {
    wrap(<StaffClaimForm scope={scope} onFiled={vi.fn()} />);
    fireEvent.change(await screen.findByLabelText("Category"), { target: { value: "rail" } });
    expect(screen.getByLabelText("Amount (INR)")).toBeEnabled();
    expect(screen.queryByText(/Available now/)).toBeNull();
  });

  it("may add a binding, but not remove one or revoke the adapter (2311)", async () => {
    const binding = { id: "b1", target_type: "machine", machine_id: 3, target_id: "", external_ref: "Prusa", capabilities: [], enabled: true, status: null };
    const adapter = { id: "d", name: "Bridge", status: "active", capabilities: [], bindings: [binding] } as unknown as AdapterSummary;
    wrap(<><AdapterBindings makerspaceId={7} adapter={adapter} disabled={false} switches={{} as AdapterSwitches} />
      <DeviceIdentitySection device={device({})} onGrant={vi.fn()} /></>);
    expect(await screen.findByText(/not change or remove a binding/)).toBeVisible();
    expect(screen.getByRole("button", { name: /^Unbind/ })).toBeDisabled();
    expect(screen.getByRole("form", { name: "Bind a target" })).toBeVisible();
    expect(screen.getByRole("button", { name: /^Revoke device/ })).toHaveAttribute("aria-disabled", "true");
    expect(screen.getByText(/only staff of the whole space can revoke it/)).toBeVisible();
  });

  it("reviews a request without the amount the event has left", async () => {
    wrap(<ReimbursementRequests scope={scope} />);
    fireEvent.click(await screen.findByRole("button", { name: "Review request" }));
    expect(await screen.findByText("An offer reserves budget; accepting it does not confirm event admission.")).toBeVisible();
    expect(screen.queryByText(/Available/)).toBeNull();
  });
});

describe("whole-space staff", () => {
  beforeEach(() => serve(false));

  it("change tests, keys and budgets as before", async () => {
    wrap(<><QuizDesk makerspaceId={7} /><DeviceIdentitySection device={device({})} onGrant={vi.fn()} /><ReimbursementRequests scope={scope} /></>);
    expect(await screen.findByRole("button", { name: "Edit Laser safety" })).toBeEnabled();
    expect(await screen.findByText(/Available in this pool/)).toBeVisible();
    await waitFor(() => expect(request.mock.calls.some(([path]) => path.includes("/member-units"))).toBe(true));
    expect(screen.getByRole("button", { name: "New test" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Rotate key" })).toBeEnabled();
    expect(screen.queryByText(WHY)).toBeNull();
  });
});

it.each([true, false])("an item another unit added cannot be marked bought (outside: %s)", outside => {
  const onMarkBought = vi.fn();
  wrap(<ProcurementRow item={item({ outside_own_unit: outside })} makerspaceSlug="forge" updatePending={false} deletePending={false}
    onSave={vi.fn()} onDelete={vi.fn()} onMove={vi.fn()} onReceiptsChanged={vi.fn()} onMarkBought={onMarkBought} />);
  fireEvent.click(screen.getByRole("button", { name: "Actions for Glue" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "Mark bought" }));
  expect(onMarkBought).toHaveBeenCalledTimes(outside ? 0 : 1);
  expect(screen.queryAllByText(/this item was not added by it/)).toHaveLength(outside ? 1 : 0);
  expect(markBoughtError(refusal)).toBe("Your role is limited to one unit, and this item was not added by it.");
});

it.each([true, false])("an item another unit added cannot be marked received (outside: %s)", outside => {
  wrap(<ProcurementRow item={item({ status: "ordered", outside_own_unit: outside })} makerspaceSlug="forge" updatePending={false} deletePending={false}
    onSave={vi.fn()} onDelete={vi.fn()} onMove={vi.fn()} onReceiptsChanged={vi.fn()} />);
  expect((screen.getByRole("button", { name: "Mark received" }) as HTMLButtonElement).disabled).toBe(outside);
});
