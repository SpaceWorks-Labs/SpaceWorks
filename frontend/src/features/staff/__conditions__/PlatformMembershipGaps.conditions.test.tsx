import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import { useState, type ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { SmartGroupsPanel } from "../groupings/SmartGroupsPanel";
import { EventRecipients } from "../NotificationRecipientEvent";
import { useStaffCardActions } from "../panels/staffCards/StaffCardActions";
import type { StaffCardHolder } from "../panels/staffCards/types";
import { useMakerspaceSettingsSections } from "../makerspaceSettingsSections";
import type { Makerspace } from "../StaffPanels";

// UI-GAP-PLAT (membership): smart groups, notification recipients, staff card actions and the settings sections.
const api = vi.hoisted(() => ({ staffRequest: vi.fn(), staffRequestBlob: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), ...api }));
vi.mock("../NotificationDestinations", () => ({ ScopePicker: () => <p>Scope picker</p>, useScopeOptions: vi.fn(), NotificationDestinations: () => null }));
vi.mock("../../cards/deskPrint/DeskPrintDialog", () => ({ DeskPrintDialog: ({ target }: { target: unknown }) => target ? <p>Desk print open</p> : null }));
vi.mock("../../cards/deskPrint/useDeskPrintQueue", () => ({ useDeskPrintQueue: () => ({}) }));
vi.mock("../../hosting/hostingApi", async original => ({ ...(await original<object>()), useHostingAvailability: () => false }));
vi.mock("../NotificationMuteMatrix", () => ({ NotificationMuteMatrix: () => <p>Mute matrix stub</p> }));
vi.mock("../NotificationRecipientPicker", () => ({ NotificationRecipientPicker: () => <p>Recipient picker stub</p> }));
vi.mock("../SpaceChatTemplates", () => ({ SpaceChatTemplates: () => <p>Chat templates stub</p> }));
vi.mock("../MakerspaceBrandingSettings", () => ({ MakerspaceBrandingSettings: () => <p>Branding stub</p> }));
vi.mock("../MakerspaceCustomDomainSettings", () => ({ MakerspaceCustomDomainSettings: () => <p>Domain stub</p> }));
vi.mock("../MakerspaceWebhookSettings", () => ({ MakerspaceWebhookSettings: () => <p>Webhook stub</p>, DELIVERY_SETTINGS_KEY: (id: number) => ["delivery-settings", id] }));
vi.mock("../ApiClientsTelegramSettings", () => ({ ApiClientsTelegramSettings: () => <p>Telegram settings stub</p> }));

function wrap() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(qc, "invalidateQueries");
  const Wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={qc}><MemoryRouter>{children}</MemoryRouter></QueryClientProvider>;
  return { qc, invalidate, Wrapper };
}
const writes = () => api.staffRequest.mock.calls.filter(call => call[1]?.method && call[1].method !== "GET");
beforeEach(() => { api.staffRequest.mockReset(); api.staffRequestBlob.mockReset(); });

const dimension = { id: 3, name: "Region", slug: "region", kind: "list", ask_on_join: true, required_on_join: false, sort_order: 0, archived: false,
  values: [{ id: 10, dimension_id: 3, parent_id: null, name: "South", slug: "south", path: "south", sort_order: 0, archived: false }] };
const smartGroup = (over: object = {}) => ({ id: 5, name: "Locals", description: "", definition: { all: [] }, archived: false, created_at: "x", updated_at: "x", ...over });
function groups(list: unknown, write: (init: RequestInit, path: string) => unknown = () => smartGroup()) {
  api.staffRequest.mockImplementation((path: string, init?: RequestInit) => {
    if (init?.method && init.method !== "GET") { const out = write(init, path); return out instanceof Error ? Promise.reject(out) : Promise.resolve(out); }
    if (path.endsWith("/preview")) return Promise.resolve({ count: 4, membership_ids: [] });
    return list instanceof Error ? Promise.reject(list) : Promise.resolve(list);
  });
  const { invalidate, Wrapper } = wrap();
  render(<Wrapper><SmartGroupsPanel makerspaceId={7} dimensions={dimension ? [dimension as never] : []} /></Wrapper>);
  return invalidate;
}

describe("smart groups by list state", () => {
  it("no groups yet shows the empty explanation and the builder", async () => {
    groups([]);
    expect(await screen.findByText("No smart groups yet")).toBeVisible();
    expect(screen.getByRole("form", { name: "New smart group" })).toBeVisible();
  });
  it("a saved group offers Preview and Archive; Preview counts the matching members", async () => {
    groups([smartGroup()]);
    expect(await screen.findByText("Locals")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Preview" }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("4 matching members"));
  });
  it("archiving sends one POST and reloads the smart group list", async () => {
    const invalidate = groups([smartGroup()]);
    fireEvent.click(await screen.findByRole("button", { name: "Archive Locals" }));
    const confirmation = await screen.findByRole("dialog", { name: "Archive Locals?" });
    expect(writes()).toHaveLength(0);
    fireEvent.click(within(confirmation).getByRole("button", { name: "Archive" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0][0]).toBe("/admin/makerspaces/7/smart-groups/5/archive");
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["groupings", 7, "smart"] }));
  });
  it("a group a plan still renews by cannot be archived and the refusal says which step comes next", async () => {
    groups([smartGroup()], () => new StructuredApiError(409, { detail: "In use.", code: "smart_group_in_use", plan_ids: [1] }));
    fireEvent.click(await screen.findByRole("button", { name: "Archive Locals" }));
    const confirmation = await screen.findByRole("dialog", { name: "Archive Locals?" });
    expect(writes()).toHaveLength(0);
    fireEvent.click(within(confirmation).getByRole("button", { name: "Archive" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Clear the group on that plan under Membership plans, then archive it.");
  });
  it("a failed list load is an alert", async () => {
    groups(new StructuredApiError(404, { detail: "Groupings are off for this space.", code: "module_disabled" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Groupings are off for this space.");
  });
  it("Save stays disabled until the name and every condition are complete", async () => {
    groups([]);
    const save = await screen.findByRole("button", { name: "Save smart group" });
    expect(save).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Smart group name"), { target: { value: "North" } });
    expect(save).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Dimension"), { target: { value: "3" } });
    fireEvent.change(screen.getByLabelText("Value"), { target: { value: "10" } });
    expect(save).toBeEnabled();
  });
  it("a refused save shows the server's sentence in an alert and keeps the form", async () => {
    groups([], () => new StructuredApiError(400, { detail: "A smart group with this name already exists.", code: "duplicate" }));
    fireEvent.change(await screen.findByLabelText("Smart group name"), { target: { value: "Locals" } });
    fireEvent.change(screen.getByLabelText("Dimension"), { target: { value: "3" } });
    fireEvent.change(screen.getByLabelText("Value"), { target: { value: "10" } });
    fireEvent.click(screen.getByRole("button", { name: "Save smart group" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("A smart group with this name already exists.");
    expect(screen.getByLabelText("Smart group name")).toHaveValue("Locals");
  });
  it("a second click on Save while the first is in flight sends one request", async () => {
    let finish: (value: unknown) => void = () => undefined;
    groups([]);
    api.staffRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method === "POST" ? new Promise(resolve => { finish = resolve; }) : Promise.resolve([]));
    fireEvent.change(await screen.findByLabelText("Smart group name"), { target: { value: "North" } });
    fireEvent.change(screen.getByLabelText("Dimension"), { target: { value: "3" } });
    fireEvent.change(screen.getByLabelText("Value"), { target: { value: "10" } });
    const save = screen.getByRole("button", { name: "Save smart group" });
    fireEvent.click(save);
    await waitFor(() => expect(save).toBeDisabled());
    expect(writes()).toHaveLength(1);
    finish(smartGroup());
  });
});

const rules = (over: object = {}) => ({ delegated: false, features: [], roles: [{ id: 1, name: "Space Manager", slug: "space-manager" }],
  members: [{ id: 4, username: "ada", email: "ada@x.test" }], rules: [], managed_policy_markers: [],
  scope_options: { machine_types: [], machines: [], categories: [] }, ...over });
const rule = (over: object = {}) => ({ id: 1, feature: "printing", event: "completed", kind: "role", role_id: 1, user_id: null,
  scope: { machine_type_ids: [], machine_ids: [], category_ids: [] }, ...over });
function recipients(data: object, write: () => unknown = () => rules()) {
  api.staffRequest.mockImplementation(() => { const out = write(); return out instanceof Error ? Promise.reject(out) : Promise.resolve(out); });
  const { invalidate, Wrapper } = wrap();
  render(<Wrapper><EventRecipients data={data as never} delegated={(data as { delegated: boolean }).delegated} event="completed" feature="printing"
    makerspaceId={7} options={{} as never} path="/admin/makerspaces/7/notification-recipient-rules" /></Wrapper>);
  return invalidate;
}

describe("notification recipients by rule state and role", () => {
  it("no rule for a space-wide manager says everyone whose role covers the area is notified", () => {
    recipients(rules());
    expect(screen.getByText("Nobody selected — everyone whose role covers this area is notified.")).toBeVisible();
  });
  it("no rule for a delegated manager says nothing is selected in their partition", () => {
    recipients(rules({ delegated: true }));
    expect(screen.getByText("No recipient is selected in your scoped partition.")).toBeVisible();
  });
  it("another policy's hidden recipients are acknowledged without naming an author", () => {
    recipients(rules({ delegated: true, managed_policy_markers: [{ feature: "printing", event: "completed", count: 1 }] }));
    expect(screen.getByText(/Another policy also applies to this event/)).toBeVisible();
  });
  it("a printing rule offers staff kinds only, never All members or the person it is about", () => {
    recipients(rules({ rules: [rule()] }));
    const kind = screen.getByLabelText("Recipient 1 type");
    expect(within(kind).queryByRole("option", { name: "All members" })).toBeNull();
    expect(within(kind).getByRole("option", { name: "A named member" })).toBeInTheDocument();
  });
  it("a delegated rule with no machine scope is an alert and Save stays disabled", () => {
    recipients(rules({ delegated: true, rules: [rule()] }));
    fireEvent.click(screen.getByRole("button", { name: "Add recipient" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Each delegated rule needs at least one machine or machine type.");
    expect(screen.getByRole("button", { name: /Save/ })).toBeDisabled();
  });
  it("saving sends the whole rule set for this event once and reloads the rules", async () => {
    const invalidate = recipients(rules({ rules: [rule()] }));
    fireEvent.change(screen.getByLabelText("Recipient 1 type"), { target: { value: "user" } });
    fireEvent.change(screen.getByLabelText("Recipient 1 member"), { target: { value: "4" } });
    fireEvent.click(screen.getByRole("button", { name: /Save/ }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(JSON.parse(writes()[0][1].body).rules).toEqual([{ kind: "user", role_id: null, user_id: 4, scope: { machine_type_ids: [], machine_ids: [], category_ids: [] } }]);
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["notification-recipient-rules", 7] }));
  });
  it("a refused save is an alert with the server's sentence and keeps the edited rules", async () => {
    recipients(rules({ rules: [rule()] }), () => new StructuredApiError(403, { detail: "You can only choose recipients inside your machines.", code: "forbidden" }));
    fireEvent.change(screen.getByLabelText("Recipient 1 type"), { target: { value: "user" } });
    fireEvent.click(screen.getByRole("button", { name: /Save/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("You can only choose recipients inside your machines.");
    expect(screen.getByLabelText("Recipient 1 type")).toHaveValue("user");
  });
  it("a second click on Save while the first is in flight sends one request", async () => {
    let finish: (value: unknown) => void = () => undefined;
    recipients(rules({ rules: [rule()] }), () => new Promise(resolve => { finish = resolve; }));
    fireEvent.change(screen.getByLabelText("Recipient 1 type"), { target: { value: "user" } });
    fireEvent.click(screen.getByRole("button", { name: /Save/ }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Saving/ })).toBeDisabled());
    expect(writes()).toHaveLength(1);
    finish(rules());
  });
});

const holder = (card: object | null, over: object = {}): StaffCardHolder => ({ membership_id: 2, name: "Ada", roles: [], roles_text: "", machine_scope: "", eligible: true,
  card: card && { id: 8, number: "ST-1", status: "valid", issued_at: "x", revoked_at: null, revoked_reason: "", print_count: 0, check_url: "x", roles_changed_since_issue: false, ...card },
  ...over });
function Harness({ target, deskPrint = false }: { target: StaffCardHolder; deskPrint?: boolean }) {
  const { actions, dialogs } = useStaffCardActions(7, deskPrint);
  const [asking, setAsking] = useState<{ message: string; label: string; run: () => void } | null>(null);
  return <div>{actions(target).map(action => <button key={action.label}
    onClick={() => action.confirm ? setAsking({ message: action.confirm.message, label: action.confirm.confirmLabel ?? "OK", run: action.onClick }) : action.onClick()}>{action.label}</button>)}
    {asking ? <div role="alertdialog"><p>{asking.message}</p><button onClick={() => { asking.run(); setAsking(null); }}>{"Confirm " + asking.label}</button></div> : null}{dialogs}</div>;
}
function cardActions(target: StaffCardHolder, deskPrint = false) {
  const { invalidate, Wrapper } = wrap();
  render(<Wrapper><Harness target={target} deskPrint={deskPrint} /></Wrapper>);
  return invalidate;
}

describe("staff card actions by card state", () => {
  it("a valid card offers download, reissue and revoke; desk print only while the desk is on", () => {
    cardActions(holder({}));
    for (const name of ["Download PDF", "Download PNG", "Reissue", "Revoke"]) expect(screen.getByRole("button", { name })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Print at desk" })).toBeNull();
  });
  it("desk print is offered when the desk is on", () => {
    cardActions(holder({}), true);
    fireEvent.click(screen.getByRole("button", { name: "Print at desk" }));
    expect(screen.getByText("Desk print open")).toBeVisible();
  });
  it("a revoked card offers nothing", () => {
    cardActions(holder({ status: "revoked" }));
    expect(screen.queryByRole("button")).toBeNull();
  });
  it("a holder with no card offers nothing", () => {
    cardActions(holder(null));
    expect(screen.queryByRole("button")).toBeNull();
  });
  it("revoke asks for a reason first, says it stops at once, then sends that reason and reloads the cards", async () => {
    const invalidate = cardActions(holder({}));
    fireEvent.click(screen.getByRole("button", { name: "Revoke" }));
    const dialog = within(screen.getByRole("dialog"));
    expect(dialog.getByText(/stops working at once/)).toBeVisible();
    expect(writes()).toHaveLength(0);
    fireEvent.change(dialog.getByLabelText("Why is it revoked?"), { target: { value: "lost" } });
    fireEvent.click(dialog.getByRole("button", { name: "Revoke card" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0][0]).toBe("/admin/staff-cards/8/revoke");
    expect(JSON.parse(writes()[0][1].body)).toEqual({ reason: "lost" });
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["staff-cards", 7] }));
  });
  it("a refused revoke keeps the dialog open and shows the server's sentence in an alert", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(409, { detail: "This card is already revoked.", code: "card_revoked" }));
    cardActions(holder({}));
    fireEvent.click(screen.getByRole("button", { name: "Revoke" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Revoke card" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This card is already revoked.");
    expect(screen.getByRole("dialog")).toBeVisible();
  });
  it("a second click on Revoke card while the first is in flight sends one request", async () => {
    api.staffRequest.mockReturnValue(new Promise(() => undefined));
    cardActions(holder({}));
    fireEvent.click(screen.getByRole("button", { name: "Revoke" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Revoke card" }));
    await waitFor(() => expect(within(screen.getByRole("dialog")).getByRole("button", { name: /Revoking/ })).toBeDisabled());
    expect(writes()).toHaveLength(1);
  });
  it("reissue confirms first, says the old card stops working, then sends one POST", async () => {
    api.staffRequest.mockResolvedValue({});
    cardActions(holder({}));
    fireEvent.click(screen.getByRole("button", { name: "Reissue" }));
    expect(screen.getByText("Ada gets a new QR on the same number. The old card stops working.")).toBeVisible();
    expect(writes()).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Confirm Reissue" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0][0]).toBe("/admin/staff-cards/8/reissue");
  });
});

const space = (over: object = {}) => ({ id: 7, name: "Lab", slug: "lab", public_code: "lab", telegram_group_chat_id: "", frontend_domain: null,
  hidden_from_central_directory: false, enabled_modules: [], enabled_features: [], staff_notifications_enabled: true,
  public_print_status_lookup_policy: "email_unverified", ...over }) as Makerspace;
function sections(makerspace: Makerspace, flags: { isSuperadmin?: boolean; canManageMakerspace?: boolean } = {}) {
  const { Wrapper, invalidate } = wrap();
  const hook = renderHook(() => useMakerspaceSettingsSections({ makerspace, settings: makerspace, loading: false, isSuperadmin: false, canManageMakerspace: false, ...flags }), { wrapper: Wrapper });
  const ids = () => hook.result.current.map(section => section.id);
  const Section = ({ id }: { id: string }) => {
    const all = useMakerspaceSettingsSections({ makerspace, settings: makerspace, loading: false, isSuperadmin: false, canManageMakerspace: false, ...flags });
    return <>{all.find(section => section.id === id)!.rows}</>;
  };
  const show = (id: string) => render(<Wrapper><Section id={id} /></Wrapper>);
  return { ids, show, invalidate };
}

describe("settings sections by role and module", () => {
  it("a manager sees the manager-only sections; an area manager does not", () => {
    const manager = sections(space(), { canManageMakerspace: true }).ids();
    for (const id of ["public-page", "channels", "privacy"]) expect(manager).toContain(id);
    const other = sections(space()).ids();
    for (const id of ["public-page", "channels", "privacy"]) expect(other).not.toContain(id);
  });
  it("a module that is off has no section at all: email, bookings, events", () => {
    const off = sections(space(), { canManageMakerspace: true }).ids();
    for (const id of ["email", "bookings", "events", "membership"]) expect(off).not.toContain(id);
    const on = sections(space({ enabled_modules: ["email", "bookings", "events", "membership"] }), { canManageMakerspace: true }).ids();
    for (const id of ["email", "bookings", "events", "membership"]) expect(on).toContain(id);
  });
  it("the Telegram bot settings show to a superadmin on a space with Telegram on, and to nobody else", () => {
    sections(space({ enabled_modules: ["telegram"] }), { isSuperadmin: true }).show("integrations");
    expect(screen.getByText("Telegram settings stub")).toBeVisible();
  });
  it("without Telegram on, a superadmin sees no bot settings", () => {
    sections(space(), { isSuperadmin: true }).show("integrations");
    expect(screen.queryByText("Telegram settings stub")).toBeNull();
  });
  it("staff emails read On and switch off through one PATCH, then reload the settings", async () => {
    api.staffRequest.mockResolvedValue(space({ staff_notifications_enabled: false }));
    const { show, invalidate } = sections(space());
    show("notifications");
    expect(screen.getByText("On")).toBeVisible();
    fireEvent.click(screen.getByRole("checkbox", { name: "Send staff emails" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()[0][0]).toBe("/admin/makerspaces/7");
    expect(JSON.parse(writes()[0][1].body)).toEqual({ staff_notifications_enabled: false });
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["makerspace-settings", 7] }));
  });
  it("a refused staff email change is an alert with the server's sentence", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(403, { detail: "Only a Space Manager can change staff emails.", code: "forbidden" }));
    sections(space()).show("notifications");
    fireEvent.click(screen.getByRole("checkbox", { name: "Send staff emails" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Only a Space Manager can change staff emails.");
  });
  it("the staff email switch is disabled while its change is in flight, so one click sends one PATCH", async () => {
    api.staffRequest.mockReturnValue(new Promise(() => undefined));
    sections(space()).show("notifications");
    fireEvent.click(screen.getByRole("checkbox", { name: "Send staff emails" }));
    await waitFor(() => expect(screen.getByRole("checkbox", { name: "Send staff emails" })).toBeDisabled());
    expect(writes()).toHaveLength(1);
  });
  it("the print status recovery policy shows only with the machine service module and sends the chosen policy", async () => {
    expect(sections(space()).ids()).toContain("branding");
    api.staffRequest.mockResolvedValue(space());
    sections(space({ enabled_modules: ["machine_service"] })).show("branding");
    fireEvent.change(screen.getByLabelText("Public print status lookup policy"), { target: { value: "token_only" } });
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(JSON.parse(writes()[0][1].body)).toEqual({ public_print_status_lookup_policy: "token_only" });
  });
  it("without the machine service module the print recovery policy is absent", () => {
    sections(space()).show("branding");
    expect(screen.queryByLabelText("Public print status lookup policy")).toBeNull();
  });
});
