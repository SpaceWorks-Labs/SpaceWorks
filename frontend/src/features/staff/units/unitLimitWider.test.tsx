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
import { AdapterDetail } from "../panels/machine/adapters/AdapterDetail";
import { AdapterTypeProfiles } from "../panels/machine/adapters/AdapterTypeProfiles";
import type { AdapterSummary, AdapterSwitches } from "../panels/machine/adapters/adaptersApi";
import { PrinterBindingsSection } from "../panels/machine/integrations/PrinterBindingsSection";
import { TypeIntegrationSection } from "../panels/machine/integrations/TypeIntegrationSection";
import type { Machine, MachineType } from "../machinesApi";
import { markBoughtError } from "../panels/MarkBoughtDialog";
import { ProcurementRow, type ToBuyItem } from "../panels/ProcurementPanelRows";
import { MachineRequiredQuiz } from "../../machine-access/MachineRequiredQuiz";
import { OpenToAllToggle } from "../../machine-access/OpenToAllToggle";
import { PublicPrinterQueueSetup } from "../panels/machine/PublicPrinterQueueSetup";
import { MachineTypesPanel } from "../panels/MachineTypesPanel";
import { PoolColourSelector } from "../panels/machine/PoolColourSelector";
import { ShelfPointer } from "../panels/machine/adapters/ShelfPointer";
import { SessionSettingsEditor } from "../panels/machine/sessions/SessionSettingsEditor";

const { request } = vi.hoisted(() => ({ request: vi.fn<(path: string, init?: RequestInit) => Promise<unknown>>() }));
vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest: request }));

const WHY = "Your role is limited to one unit, so you can't change this.";
const refusal = new StructuredApiError(403, { code: "unit_scope_forbids", detail: "no" });
const scope = { actorId: 1, makerspaceId: 7, eventId: 5 };
const quiz = { id: 4, title: "Laser safety", description: "", revision: 1, archived_at: null, created_at: "2026-11-01T09:00:00Z",
  updated_at: "2026-11-01T09:00:00Z", question_count: 1, attempts: 2 };
const page = (results: object[]) => ({ count: results.length, next: null, previous: null, results });
const bridge = { id: "d", name: "Bridge", status: "active", online: true, offline_since: null, last_seen_at: null, adapter_kind: null,
  vendor: "", software_version: "", capabilities: [], config_version: 1, hello_at: null };
const travel = (budget: object) => ({ id: 3, uuid: "u", version: 1, state: "requested", kind: "travel", member_id: 9, owner_label: "Asha",
  currency: "INR", estimated_total_minor: 5000, category_estimates: [], submitted_at: null, reason_code: "", budget, award: null,
  allowed_actions: ["decide"], tiers: [] });

const CNC = { id: 9, slug: "cnc", name: "CNC", icon: "", is_builtin: false, makerspace: 7, capability_config: { metering_unit: "count", requires_booking: false } } as MachineType;
const pointer = { id: "d", name: "Bridge", status: "active", capabilities: [], bindings: [{ id: "b1", target_type: "space", machine_id: null, target_id: "", external_ref: "wall",
  capabilities: ["locate.calibrate"], enabled: true, status: null }] } as unknown as AdapterSummary;

function serve(scoped: boolean) {
  request.mockImplementation(async path => {
    if (path.includes("/member-units")) return { levels: [], templates: [], limit: null, used: 1, scoped, limited_staff: null, units: [] };
    if (path.endsWith("/adapters/d")) return { ...bridge, bindings: [] };
    if (path.endsWith("/webhook")) return { url: "https://hooks.example.com/a", enabled: true, include_data: false, secret_version: 1 };
    if (path.endsWith("/webhook/deliveries")) return { results: [] };
    if (path.endsWith("/machine-types")) return [{ id: 8, name: "Laser" }, CNC];
    if (path.includes("pricing")) return page([]);
    if (path.endsWith("/public-printer-queue")) return { id: 1, enabled: true };
    if (path.includes("/required-quiz")) return { ...page([{ id: 4, title: "Laser safety" }]), required_quiz: { id: 4, title: "Laser safety" }, quizzes_enabled: true };
    if (path.endsWith("/session-settings")) return { session_max_minutes: 240 };
    if (path.endsWith("/auth/me")) return { makerspaces: [{ id: 7, can_configure_machine_types: true }] };
    if (path.endsWith("/poses")) return [{ id: "s1", target_type: "storage_location", target_id: "Shelf A", pose: { pan: 1 }, note: "", updated_at: "2026-11-01T09:00:00Z" }];
    if (path.endsWith("/adapter-profile")) return { machine_type_id: 8, config: {}, updated_at: null };
    if (path.endsWith("/integrations")) return [{ id: "i1", kind: "printer_agent", enabled: false }];
    if (path.includes("/device-printer-bindings")) return page([{ id: "p1", device: "d2", machine: 21, enabled: true, auto_apply_terminal: false }]);
    if (path.includes("/makerspace/7/devices")) return page([{ id: "d2", name: "Bench printer", kind: "printer", status: "active" }]);
    if (path.includes("/printer-jobs")) return page([]);
    if (path.includes("/machine-service/board")) return { lanes: [] };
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
const detail = (view: string) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter initialEntries={[`/?adapter_view=${view}`]}><AdapterDetail makerspaceId={7} adapterId="d" switches={{} as AdapterSwitches} onBack={vi.fn()} /></MemoryRouter>
</QueryClientProvider>);
const connection = () => wrap(<><PrinterBindingsSection makerspaceId={7} machineTypeId={8} machines={[{ id: 21, name: "Prusa" }] as Machine[]} />
  <TypeIntegrationSection makerspaceId={7} machineTypeId={8} /></>);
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

  it.each([true, false])("treats a printer that is bound to a machine like an adapter in use (2325, bound: %s)", async bound => {
    wrap(<DeviceIdentitySection device={device({ kind: "printer", whole_space_only: bound })} onGrant={vi.fn()} />);
    if (bound) expect(await screen.findByText(WHY)).toBeVisible();
    expect((screen.getByRole("button", { name: "Rotate key" }) as HTMLButtonElement).disabled).toBe(bound);
  });

  it("cannot revoke a working adapter or change its webhook and config (F8)", async () => {
    const { unmount } = detail("webhook");
    expect(await screen.findByText(WHY)).toBeVisible();
    expect(await screen.findByRole("button", { name: "Save webhook" })).toBeDisabled();
    for (const name of ["Rotate secret", "Turn off"]) expect(screen.getByRole("button", { name })).toBeDisabled();
    expect(screen.getByRole("button", { name: /^Revoke adapter/ })).toHaveAttribute("aria-disabled", "true");
    expect(screen.getByText(/only staff of the whole space can revoke it/)).toBeVisible();
    unmount();
    detail("offline");
    expect(await screen.findByLabelText(/New config/)).toBeDisabled();
    expect(await screen.findByText(WHY)).toBeVisible();
  });

  it("reads the safety defaults and the printer connection of a type, and changes neither (F8)", async () => {
    const { unmount } = wrap(<AdapterTypeProfiles makerspaceId={7} />);
    expect(await screen.findByText(WHY)).toBeVisible();
    expect(await screen.findByRole("button", { name: "Save defaults", hidden: true })).toBeDisabled();
    unmount();
    connection();
    expect(await screen.findByText(WHY)).toBeVisible();
    expect(await screen.findByText(/not change or disconnect a connected printer/)).toBeVisible();
    expect(await screen.findByRole("button", { name: "Disconnect" })).toBeDisabled();
    expect(await screen.findByRole("button", { name: "Remove" })).toBeDisabled();
    expect(screen.getByRole("checkbox", { name: "Switched on" })).toBeDisabled();
    expect(screen.getByRole("checkbox", { name: "Connected" })).toBeDisabled();
    expect(screen.getByLabelText("Printer device")).toBeEnabled();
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

  it("change the adapter, the type's defaults and its connection as before", async () => {
    const { unmount } = detail("webhook");
    expect(await screen.findByRole("button", { name: "Save webhook" })).toBeEnabled();
    expect(screen.getByRole("button", { name: /^Revoke adapter/ })).not.toHaveAttribute("aria-disabled", "true");
    unmount();
    wrap(<AdapterTypeProfiles makerspaceId={7} />);
    connection();
    expect(await screen.findByRole("button", { name: "Save defaults", hidden: true })).toBeEnabled();
    for (const name of ["Disconnect", "Remove"]) expect(await screen.findByRole("button", { name })).toBeEnabled();
    expect(screen.queryByText(WHY)).toBeNull();
  });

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

describe.each([true, false])("what every unit's machines and shelves share (round 3, limited: %s)", limited => {
  beforeEach(() => serve(limited));
  const why = () => limited ? screen.findAllByText(WHY) : waitFor(() => expect(request.mock.calls.some(([path]) => path.includes("/member-units"))).toBe(true));

  it("the longest session of a type", async () => {
    wrap(<SessionSettingsEditor makerspaceId={7} machineTypeId={8} />);
    const minutes = await screen.findByLabelText("Longest session (minutes)");
    await why();
    expect((minutes as HTMLInputElement).value).toBe("240");
    expect((minutes as HTMLInputElement).disabled).toBe(limited);
    expect(screen.queryByRole("button", { name: "Save" }) === null).toBe(limited);
  });

  it("adding and changing a machine type", async () => {
    wrap(<MachineTypesPanel makerspaceId={7} canConfigureMachineTypes />);
    const name = await screen.findByDisplayValue("CNC");
    await why();
    expect((name as HTMLInputElement).disabled).toBe(limited);
    for (const button of ["Create type", "Save type"]) expect(screen.queryAllByRole("button", { name: button, hidden: true }).length === 0).toBe(limited);
  });

  it("a new colour of a machine type", async () => {
    wrap(<PoolColourSelector makerspaceId={7} machineType={CNC} existingPools={[]} value="" valueHex="" onSelect={vi.fn()} />);
    if (!limited) expect(await screen.findByRole("button", { name: "Add a custom colour" })).toBeEnabled();
    await why();
    expect(screen.queryByRole("button", { name: "Add a custom colour" }) === null).toBe(limited);
  });

  it("the saved positions and laser limits of a shelf pointer", async () => {
    wrap(<ShelfPointer makerspaceId={7} adapter={pointer} />);
    expect(await screen.findByText(/pan 1/)).toBeVisible();
    await why();
    for (const name of ["Save position", "Re-calibrate", /^Clear /]) expect(screen.queryByRole("button", { name }) === null).toBe(limited);
    expect(screen.getByRole("button", { name: "Jog up" })).toBeEnabled();
    fireEvent.click(screen.getByRole("button", { name: "Laser limits" }));
    expect((screen.getByRole("button", { name: "Save laser limits" }) as HTMLButtonElement).matches(":disabled")).toBe(limited);
  });

  it("the public print queue (unit-scope-wider-6 F1)", async () => {
    wrap(<PublicPrinterQueueSetup makerspaceId={7} />);
    const toggle = await screen.findByRole("switch", { name: "Accept public print requests" });
    await why();
    expect((toggle as HTMLInputElement).disabled).toBe(limited);
  });

  it("open access and the required test of a machine another unit uses (2343)", async () => {
    wrap(<><OpenToAllToggle machineId={3} makerspaceId={7} value={false} canEdit unitLocked={limited} /><MachineRequiredQuiz machineId={3} unitLocked={limited} /></>);
    expect(await screen.findByText(/Members must pass Laser safety/)).toBeVisible();
    expect(screen.queryAllByText(WHY)).toHaveLength(limited ? 2 : 0);
    expect((screen.getByRole("checkbox", { name: "Open to all members" }) as HTMLInputElement).disabled).toBe(limited);
    for (const name of ["Require test", "Remove test requirement"]) expect(screen.queryByRole("button", { name }) === null).toBe(limited);
  });
});
