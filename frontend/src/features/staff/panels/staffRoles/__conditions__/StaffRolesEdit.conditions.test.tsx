import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { clearAccessToken, setAccessToken } from "../../../../../lib/api";
import { setRouteSessionContext } from "../../../../../lib/api/sessionContext";
import { StaffRolesPanel } from "../StaffRolesPanel";
import type { StaffRoleRow, StaffRolesPolicy } from "../staffRolesApi";

// UI-EDIT-B (decisions 1121, 1122): the staff & roles edit flows in every row state and for each actor the policy
// describes. The API is mocked at fetch; the panel, dialogs and copy are the real ones.
const policy: StaffRolesPolicy = {
  grantable_roles: [{ slug: "inventory_manager", name: "Inventory Manager", combinable: true },
    { slug: "machine_manager", name: "Machine Manager", combinable: true }, { slug: "handover", name: "Handover", combinable: true }],
  can_manage_space_managers: false, email_invites_available: true, machine_types: [{ id: 3, name: "Laser cutter" }],
};
const ALL = { change_roles: true, revoke: true, restore: false, reset_mfa: false };
const NONE = { change_roles: false, revoke: false, restore: false, reset_mfa: false };
const row = (over: Partial<StaffRoleRow> = {}): StaffRoleRow => ({
  id: 41, user_id: 900, username: "operator.forge", display_name: "Operator", email: "operator@example.com",
  roles: ["inventory_manager", "handover"], machine_type_ids: [], status: "active", mfa_enabled: true,
  granted_at: "2026-10-01T00:00:00Z", revoked_at: null, revocation_reason: "", can: ALL, ...over,
});

let rows: StaffRoleRow[];
let calls: { path: string; method: string; body?: Record<string, unknown> }[];
let refusal: { path: RegExp; status: number; body: Record<string, unknown> } | undefined;
let hold: Promise<void> | undefined;
const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status });

function mount(currentUserId?: number) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter>
    <StaffRolesPanel space={7} onAuthRefresh={() => {}} currentUserId={currentUserId} />
  </MemoryRouter></QueryClientProvider>);
}
const listReads = () => calls.filter(call => call.method === "GET" && call.path.includes("/staff-roles/?")).length;

beforeEach(() => {
  setRouteSessionContext("person"); setAccessToken("staff-token", "person");
  rows = [row()]; calls = []; refusal = undefined; hold = undefined;
  vi.stubGlobal("fetch", vi.fn(async (url: string, options?: RequestInit) => {
    const path = url.replace(/^.*\/api\/v1/, "");
    const method = options?.method ?? "GET";
    const body = options?.body ? JSON.parse(options.body as string) : undefined;
    calls.push({ path, method, body });
    if (method !== "GET" && hold) await hold;
    if (refusal && refusal.path.test(path) && method !== "GET") return json(refusal.body, refusal.status);
    if (path.endsWith("/revoke")) return json({ id: 8, email: "new@example.test", revoked_at: "2026-11-27T00:00:00Z" });
    if (path.includes("/staff-invitations")) return json({ count: 1, next: null, previous: null, results: [{ id: 8, email: "new@example.test",
      role_name: "Handover", roles: ["handover"], machine_type_ids: [], expires_at: "2099-01-01T00:00:00Z", accepted_at: null, revoked_at: null,
      created_at: "2026-10-01T00:00:00Z" }] });
    if (path.startsWith("/admin/memberships")) return json({ results: [{ id: 5, user: { id: 77, username: "maya", display_name: "Maya Rao" } }] });
    if (path.includes("unit-scope") || path.includes("grouping-scope")) return json({ detail: "off", code: "feature_disabled" }, 404);
    if (method === "GET") return json({ count: rows.length, next: null, previous: null, results: rows, policy });
    if (method === "PATCH") { rows = [{ ...rows[0], roles: body.roles }]; return json(rows[0]); }
    return json(rows[0]);
  }));
});
afterEach(() => { clearAccessToken("person"); setRouteSessionContext("person"); vi.unstubAllGlobals(); });

describe("staff role change (active row, Space Manager actor)", () => {
  it("says which roles a removal ends before saving, then saves and reloads the list", async () => {
    mount(); fireEvent.click(await screen.findByRole("button", { name: "Change roles" }));
    const dialog = within(screen.getByRole("dialog"));
    expect(dialog.queryByText(/loses/)).toBeNull();
    fireEvent.click(dialog.getByRole("checkbox", { name: "Handover" }));
    expect(dialog.getByText("Operator loses Handover as soon as you save. You can grant it again later.")).toBeInTheDocument();
    const before = listReads();
    fireEvent.click(dialog.getByRole("button", { name: "Save roles" }));
    expect(await screen.findByText("Roles updated for Operator.")).toBeInTheDocument();
    expect(calls).toContainEqual({ path: "/admin/makerspaces/7/staff-roles/41/", method: "PATCH", body: { roles: ["inventory_manager"], machine_type_ids: [], machine_ids: [] } });
    await waitFor(() => expect(listReads()).toBeGreaterThan(before));
  });

  it("puts a 400 on the role picker and keeps the chosen roles", async () => {
    refusal = { path: /\/41\/$/, status: 400, body: { roles: ["Choose built-in staff roles in this makerspace."] } };
    mount(); fireEvent.click(await screen.findByRole("button", { name: "Change roles" }));
    const dialog = within(screen.getByRole("dialog"));
    fireEvent.click(dialog.getByRole("checkbox", { name: "Handover" }));
    fireEvent.click(dialog.getByRole("button", { name: "Save roles" }));
    expect(await dialog.findByText("Choose built-in staff roles in this makerspace.")).toBeInTheDocument();
    expect(dialog.getByRole("checkbox", { name: "Handover" })).not.toBeChecked();
    expect(dialog.getByRole("checkbox", { name: "Inventory Manager" })).toBeChecked();
  });

  it("guards a double submit while the change is in flight", async () => {
    let release!: () => void; hold = new Promise(resolve => { release = resolve; });
    mount(); fireEvent.click(await screen.findByRole("button", { name: "Change roles" }));
    const dialog = within(screen.getByRole("dialog"));
    fireEvent.click(dialog.getByRole("checkbox", { name: "Handover" }));
    fireEvent.click(dialog.getByRole("button", { name: "Save roles" }));
    const pending = await dialog.findByRole("button", { name: /Saving/ });
    expect(pending).toBeDisabled();
    fireEvent.click(pending);
    release();
    await screen.findByText("Roles updated for Operator.");
    expect(calls.filter(call => call.method === "PATCH")).toHaveLength(1);
  });

  it("explains an escalation refusal (Space Manager is superadmin-only) in plain words", async () => {
    refusal = { path: /\/41\/$/, status: 403, body: { detail: "raw", code: "space_manager_superadmin_only" } };
    mount(); fireEvent.click(await screen.findByRole("button", { name: "Change roles" }));
    const dialog = within(screen.getByRole("dialog"));
    fireEvent.click(dialog.getByRole("checkbox", { name: "Handover" }));
    fireEvent.click(dialog.getByRole("button", { name: "Save roles" }));
    expect(await dialog.findByText("Only the platform administrator manages Space Managers.")).toBeInTheDocument();
    expect(dialog.queryByText("raw")).toBeNull();
  });

  it("asks for a recent sign-in when the server needs one, never a raw code", async () => {
    refusal = { path: /\/41\/$/, status: 403, body: { detail: "Recent authentication is required.", code: "recent_reauth_required" } };
    mount(); fireEvent.click(await screen.findByRole("button", { name: "Change roles" }));
    const dialog = within(screen.getByRole("dialog"));
    fireEvent.click(dialog.getByRole("checkbox", { name: "Handover" }));
    fireEvent.click(dialog.getByRole("button", { name: "Save roles" }));
    expect(await dialog.findByText("Confirm it's you, then try again. Changing staff access needs a recent sign-in.")).toBeInTheDocument();
  });
});

describe("staff row states", () => {
  it("revoked row: offers Restore only, and restores with a translated notice", async () => {
    rows = [row({ status: "revoked", revocation_reason: "Left", can: { ...NONE, restore: true } })];
    mount(); fireEvent.click(await screen.findByRole("button", { name: "Restore" }));
    expect(screen.queryByRole("button", { name: "Change roles" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Revoke" })).toBeNull();
    expect(await screen.findByText("Operator's staff roles were restored.")).toBeInTheDocument();
  });

  it("revoke blocked as the last Space Manager keeps the dialog and the typed reason", async () => {
    refusal = { path: /\/revoke\/$/, status: 409, body: { detail: "raw", code: "last_manager" } };
    mount(); fireEvent.click(await screen.findByRole("button", { name: "Revoke" }));
    const dialog = within(screen.getByRole("dialog"));
    fireEvent.change(dialog.getByLabelText("Reason (optional)"), { target: { value: "Moving away" } });
    fireEvent.click(dialog.getByRole("button", { name: "Revoke" }));
    expect(await dialog.findByText(/Make someone else Space Manager first/)).toBeInTheDocument();
    expect(dialog.getByLabelText("Reason (optional)")).toHaveValue("Moving away");
  });

  it("own row: no controls, and the row says why", async () => {
    rows = [row({ can: NONE })];
    mount(900);
    expect(await screen.findByText("This is you. Another Space Manager or the platform administrator changes your roles.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Change roles" })).toBeNull();
  });

  it("a Space Manager's row seen by a Space Manager: read-only, with the superadmin-only reason", async () => {
    rows = [row({ roles: ["space_manager"], can: NONE })];
    mount(1);
    expect(await screen.findByText("Only the platform administrator changes a Space Manager's roles.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Revoke" })).toBeNull();
  });

  it("a scoped role with no machines is flagged on the row", async () => {
    rows = [row({ roles: ["machine_manager"], machine_type_ids: [], machines: [], machine_types: [] })];
    mount();
    expect(await screen.findByText("No machines assigned")).toBeInTheDocument();
  });
});

describe("granting staff roles (FLOW-STAFF)", () => {
  it("a restricted member cannot be granted a role: the server's sentence shows in the dialog, with no raw list or code", async () => {
    refusal = { path: /\/staff-roles\/$/, status: 400, body: { detail: ["This account is disabled or restricted."], code: ["account_restricted"] } };
    mount(); fireEvent.click(await screen.findByRole("button", { name: "Add staff" }));
    const dialog = within(screen.getByRole("dialog"));
    fireEvent.change(dialog.getByLabelText("Find a member"), { target: { value: "maya" } });
    fireEvent.click(await dialog.findByRole("radio", { name: /Maya Rao/ }));
    fireEvent.click(dialog.getByRole("checkbox", { name: "Handover" }));
    fireEvent.click(dialog.getByRole("button", { name: "Grant roles" }));
    expect(await dialog.findByText("This account is disabled or restricted.")).toBeInTheDocument();
    expect(dialog.queryByText(/account_restricted/)).toBeNull();
    expect(dialog.getByRole("checkbox", { name: "Handover" })).toBeChecked();
  });
});

describe("staff invitation revoke", () => {
  it("confirms first, then revokes with a translated notice", async () => {
    mount(); fireEvent.click(await screen.findByRole("tab", { name: "Invitations" }));
    fireEvent.click(await screen.findByRole("button", { name: "Actions for new@example.test" }));
    fireEvent.click(await screen.findByRole("menuitem", { name: "Revoke" }));
    const dialog = within(await screen.findByRole("dialog"));
    expect(dialog.getByText(/stops working/)).toBeInTheDocument();
    expect(calls.some(call => call.path.endsWith("/8/revoke"))).toBe(false);
    fireEvent.click(dialog.getByRole("button", { name: "Revoke" }));
    expect(await screen.findByText("Invitation to new@example.test revoked.")).toBeInTheDocument();
  });
});
