import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { CertificationGrants } from "./CertificationGrants";
import { ErrorsTab } from "./ErrorsTab";
import { MachineReminderPolicy } from "./MachineReminderPolicy";
import { MaterialCataloguePanel } from "./MaterialCataloguePanel";
import { PublicMachineDisclosure } from "./PublicMachineDisclosure";
import { UsageTab } from "./UsageTab";
import { MachinePublicSettings } from "../MachinePublicSettings";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>{node}</QueryClientProvider>);
const respond = (overrides: Record<string, unknown> = {}, fallback: unknown = { results: [], count: 0, next: null, previous: null }) =>
  staffRequest.mockImplementation(async (path: string, init?: { method?: string }) => {
    const key = `${init?.method ?? "GET"} ${path.split("?")[0]}`;
    if (key in overrides) { const value = overrides[key]; if (value instanceof Error) throw value; return value; }
    return fallback;
  });
const sent = (method: string, path: string) => staffRequest.mock.calls.filter(([url, init]) => url === path && (init?.method ?? "GET") === method);
const refusal = (detail: string) => new StructuredApiError(409, { detail });
const machine = (over: Record<string, unknown> = {}) => ({ id: 4, name: "Laser", is_public: false, ...over }) as never;

describe("MachinePublicSettings states", () => {
  beforeEach(() => { staffRequest.mockReset(); });

  it("shows what the public sees and publishes the machine when the box is ticked", async () => {
    respond({ "GET /admin/machines/4/publicity": { name: "Laser", status: "idle", extra: null }, "PATCH /admin/machines/4/publicity": { name: "Laser", status: "idle" } });
    wrap(<MachinePublicSettings machine={machine()} makerspaceId={1} />);
    expect(await screen.findByText("Laser")).toBeVisible();
    expect(screen.getByText("Not set")).toBeVisible();
    fireEvent.click(screen.getByLabelText(/Show publicly/));
    await waitFor(() => expect(sent("PATCH", "/admin/machines/4/publicity")).toHaveLength(1));
    expect(JSON.parse(sent("PATCH", "/admin/machines/4/publicity")[0][1].body)).toEqual({ is_public: true });
  });

  it("shows a refused publish and a failed preview as messages", async () => {
    respond({ "GET /admin/machines/4/publicity": refusal("Preview unavailable."), "PATCH /admin/machines/4/publicity": refusal("A retired machine cannot be public.") });
    wrap(<MachinePublicSettings machine={machine()} makerspaceId={1} />);
    expect(await screen.findByText("Preview unavailable.")).toBeVisible();
    fireEvent.click(screen.getByLabelText(/Show publicly/));
    expect(await screen.findByText("A retired machine cannot be public.")).toBeVisible();
  });
});

describe("ErrorsTab states", () => {
  beforeEach(() => { staffRequest.mockReset(); });

  it("lists logged errors with who logged them, and says none are logged when empty", async () => {
    respond({ "GET /admin/machines/4/error-logs": { results: [{ id: 1, severity: "warning", message: "Belt slipping", logged_by_username: "sam", created_at: new Date().toISOString() }] } });
    const { unmount } = wrap(<ErrorsTab machineId={4} canOperate />);
    expect(await screen.findByText("Belt slipping")).toBeVisible();
    expect(screen.getByText(/Logged by sam/)).toBeVisible();
    unmount();
    respond();
    wrap(<ErrorsTab machineId={4} canOperate />);
    expect(await screen.findByText("No errors logged. Add a log when something needs attention.")).toBeVisible();
  });

  it("adds a log with the chosen severity, and hides the form from a viewer who cannot operate", async () => {
    respond({ "POST /admin/machines/4/error-logs": { id: 2 } });
    const { unmount } = wrap(<ErrorsTab machineId={4} canOperate />);
    fireEvent.change(screen.getByLabelText("Severity"), { target: { value: "warning" } });
    expect(screen.getByRole("button", { name: "Add error log" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Message"), { target: { value: "  Door jammed " } });
    fireEvent.click(screen.getByRole("button", { name: "Add error log" }));
    await waitFor(() => expect(sent("POST", "/admin/machines/4/error-logs")).toHaveLength(1));
    expect(JSON.parse(sent("POST", "/admin/machines/4/error-logs")[0][1].body)).toEqual({ severity: "warning", message: "Door jammed" });
    unmount();
    wrap(<ErrorsTab machineId={4} canOperate={false} />);
    expect(screen.queryByRole("button", { name: "Add error log" })).toBeNull();
  });

  it("shows a refused log under the form", async () => {
    respond({ "POST /admin/machines/4/error-logs": refusal("Machine is retired.") });
    wrap(<ErrorsTab machineId={4} canOperate />);
    fireEvent.change(screen.getByLabelText("Message"), { target: { value: "x" } });
    fireEvent.click(screen.getByRole("button", { name: "Add error log" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Machine is retired.");
  });
});

/** A two-page log (decision 2096): page 1 has `first`, page 2 has `second`, 30 rows in all. */
const twoPages = (first: object, second: object) => staffRequest.mockImplementation(async (path: string, init?: { method?: string }) =>
  (init?.method ?? "GET") !== "GET" ? {} : path.endsWith("page=2")
    ? { count: 30, next: null, previous: "p1", results: [second] } : { count: 30, next: "p2", previous: null, results: [first] });

describe("machine logs are paged (decision 2096)", () => {
  beforeEach(() => { staffRequest.mockReset(); });
  const row = (id: number, message: string) => ({ id, severity: "error", message, hours: "1", note: message, source: "manual",
    logged_by_username: null, created_at: new Date().toISOString() });

  it("reaches the second page of the error log", async () => {
    twoPages(row(1, "Newest fault"), row(2, "Older fault"));
    wrap(<ErrorsTab machineId={4} canOperate={false} />);
    expect(await screen.findByText("Newest fault")).toBeVisible();
    expect(sent("GET", "/admin/machines/4/error-logs?page=1")).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("Older fault")).toBeVisible();
    expect(sent("GET", "/admin/machines/4/error-logs?page=2")).toHaveLength(1);
  });

  it("reaches the second page of the usage log", async () => {
    twoPages(row(1, "Newest run"), row(2, "Older run"));
    wrap(<UsageTab machineId={4} makerspaceId={1} canOperate={false} />);
    expect(await screen.findByText("Newest run")).toBeVisible();
    expect(screen.getByRole("navigation", { name: "Pagination" })).toHaveTextContent("Page 1 of 2");
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("Older run")).toBeVisible();
    expect(sent("GET", "/admin/machines/4/usage?page=2")).toHaveLength(1);
  });
});

describe("UsageTab states", () => {
  beforeEach(() => { staffRequest.mockReset(); });

  it("keeps Add usage disabled until hours are entered and sends the trimmed note", async () => {
    respond({ "POST /admin/machines/4/usage": { id: 1 } });
    wrap(<UsageTab machineId={4} makerspaceId={1} canOperate />);
    expect(screen.getByRole("button", { name: "Add usage" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Hours"), { target: { value: "1.5" } });
    fireEvent.change(screen.getByLabelText("Note"), { target: { value: " Cut acrylic " } });
    fireEvent.click(screen.getByRole("button", { name: "Add usage" }));
    await waitFor(() => expect(sent("POST", "/admin/machines/4/usage")).toHaveLength(1));
    expect(JSON.parse(sent("POST", "/admin/machines/4/usage")[0][1].body)).toMatchObject({ hours: "1.5", note: "Cut acrylic" });
    await waitFor(() => expect(screen.getByLabelText("Hours")).toHaveValue(null));
  });

  it("says no usage is logged yet, hides the form from a viewer and shows a refused entry", async () => {
    respond({ "POST /admin/machines/4/usage": refusal("Machine is retired.") });
    const { unmount } = wrap(<UsageTab machineId={4} makerspaceId={1} canOperate />);
    expect(await screen.findByText("No usage logged yet. Add the first entry.")).toBeVisible();
    fireEvent.change(screen.getByLabelText("Hours"), { target: { value: "2" } });
    fireEvent.click(screen.getByRole("button", { name: "Add usage" }));
    expect(await screen.findByText("Machine is retired.")).toBeVisible();
    unmount();
    wrap(<UsageTab machineId={4} makerspaceId={1} canOperate={false} />);
    expect(screen.queryByLabelText("Hours")).toBeNull();
  });
});

describe("MachineReminderPolicy states", () => {
  beforeEach(() => { staffRequest.mockReset(); });

  it("sends a blank field as null so the default applies, and zero as zero", async () => {
    respond({ "GET /admin/makerspace/1/machine-types/3/policy": { cert_reminder_days: null, reminder_lead_days: 3, grace_days: null }, "PUT /admin/makerspace/1/machine-types/3/policy": {} });
    wrap(<MachineReminderPolicy makerspaceId={1} machineTypeId={3} />);
    expect(await screen.findByLabelText(/Maintenance lead days/)).toHaveValue(3);
    fireEvent.change(screen.getByLabelText(/Maintenance lead days/), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText(/Overdue grace days/), { target: { value: "0" } });
    fireEvent.click(screen.getByRole("button", { name: "Save policy" }));
    await waitFor(() => expect(sent("PUT", "/admin/makerspace/1/machine-types/3/policy")).toHaveLength(1));
    expect(JSON.parse(sent("PUT", "/admin/makerspace/1/machine-types/3/policy")[0][1].body)).toEqual({ cert_reminder_days: null, reminder_lead_days: null, grace_days: 0 });
    expect(await screen.findByText("Policy saved.")).toBeVisible();
  });

  it("renders nothing while hidden and shows a refused save", async () => {
    respond({ "GET /admin/makerspace/1/machine-types/3/policy": { cert_reminder_days: null, reminder_lead_days: null, grace_days: null }, "PUT /admin/makerspace/1/machine-types/3/policy": refusal("Not allowed.") });
    const { container, unmount } = wrap(<MachineReminderPolicy makerspaceId={1} machineTypeId={3} visible={false} />);
    expect(container).toBeEmptyDOMElement();
    unmount();
    wrap(<MachineReminderPolicy makerspaceId={1} machineTypeId={3} />);
    fireEvent.click(await screen.findByRole("button", { name: "Save policy" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Not allowed.");
  });
});

describe("PublicMachineDisclosure states", () => {
  beforeEach(() => { staffRequest.mockReset(); respond({ "PATCH /admin/machines/4": {} }); });

  it("adds a field to the public list when ticked and removes it when cleared", async () => {
    wrap(<PublicMachineDisclosure id={4} makerspaceId={1} fields={["training"]} />);
    expect(screen.getByLabelText("Show training requirement")).toBeChecked();
    fireEvent.click(screen.getByLabelText("Show queue length and estimate"));
    await waitFor(() => expect(sent("PATCH", "/admin/machines/4")).toHaveLength(1));
    expect(JSON.parse(sent("PATCH", "/admin/machines/4")[0][1].body)).toEqual({ public_fields: ["training", "queue_eta"] });
    fireEvent.click(screen.getByLabelText("Show training requirement"));
    await waitFor(() => expect(sent("PATCH", "/admin/machines/4")).toHaveLength(2));
    expect(JSON.parse(sent("PATCH", "/admin/machines/4")[1][1].body)).toEqual({ public_fields: [] });
  });

  it("shows a refused change", async () => {
    respond({ "PATCH /admin/machines/4": refusal("Public machine details are off.") });
    wrap(<PublicMachineDisclosure id={4} makerspaceId={1} fields={[]} />);
    fireEvent.click(screen.getByLabelText("Show training requirement"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Public machine details are off.");
  });
});

describe("MaterialCataloguePanel states", () => {
  beforeEach(() => { staffRequest.mockReset(); });
  const page = { count: 1, next: null, previous: null, results: [{ id: 1, name: "PLA", colours: ["red", "blue"], is_active: true }] };
  const panel = (props: { custom?: boolean; materialsEnabled?: boolean; intakeEnabled?: boolean } = {}) =>
    wrap(<MaterialCataloguePanel makerspaceId={1} typeId={3} custom={props.custom ?? true} materialsEnabled={props.materialsEnabled ?? true} intakeEnabled={props.intakeEnabled ?? true} />);

  it("adds a material with its split colours and toggles an existing one off", async () => {
    respond({ "GET /admin/makerspaces/1/machine-materials": page, "POST /admin/makerspaces/1/machine-materials": {}, "PATCH /admin/makerspaces/1/machine-materials/1": {} });
    panel();
    expect(await screen.findByText(/PLA: red, blue/)).toBeVisible();
    fireEvent.change(screen.getByLabelText("Material name"), { target: { value: "PETG" } });
    fireEvent.change(screen.getByLabelText("Colours, separated by commas"), { target: { value: "green, ,black" } });
    fireEvent.click(screen.getByRole("button", { name: "Add material" }));
    await waitFor(() => expect(sent("POST", "/admin/makerspaces/1/machine-materials")).toHaveLength(1));
    expect(JSON.parse(sent("POST", "/admin/makerspaces/1/machine-materials")[0][1].body)).toEqual({ machine_type: 3, name: "PETG", colours: ["green", "black"] });
    fireEvent.click(screen.getByRole("button", { name: "Disable" }));
    await waitFor(() => expect(JSON.parse(sent("PATCH", "/admin/makerspaces/1/machine-materials/1")[0][1].body)).toEqual({ is_active: false }));
  });

  it("offers no add form and reads no materials while the materials switch is off", async () => {
    respond();
    panel({ materialsEnabled: false });
    expect(screen.queryByLabelText("Material name")).toBeNull();
    expect(sent("GET", "/admin/makerspaces/1/machine-materials")).toHaveLength(0);
  });

  it("refuses invalid intake JSON before sending, and offers the schema only for a custom type with intake on", async () => {
    respond({ "GET /admin/makerspaces/1/machine-types/3/intake": { intake_schema: {} } });
    const { unmount } = panel();
    await waitFor(() => expect(screen.getByLabelText("Intake schema")).toBeEnabled());
    fireEvent.change(screen.getByLabelText("Intake schema"), { target: { value: "{nope" } });
    fireEvent.click(screen.getByRole("button", { name: "Save intake schema" }));
    expect(await screen.findByText("Enter valid JSON.")).toBeVisible();
    expect(sent("PUT", "/admin/makerspaces/1/machine-types/3/intake")).toHaveLength(0);
    unmount();
    panel({ custom: false });
    expect(screen.queryByLabelText("Intake schema")).toBeNull();
  });

  it("shows a refused material", async () => {
    respond({ "GET /admin/makerspaces/1/machine-materials": page, "POST /admin/makerspaces/1/machine-materials": refusal("That material exists.") });
    panel();
    fireEvent.change(await screen.findByLabelText("Material name"), { target: { value: "PLA" } });
    fireEvent.change(screen.getByLabelText("Colours, separated by commas"), { target: { value: "red" } });
    fireEvent.click(screen.getByRole("button", { name: "Add material" }));
    expect(await screen.findByText("That material exists.")).toBeVisible();
  });
});

describe("CertificationGrants states", () => {
  beforeEach(() => { staffRequest.mockReset(); });
  const grant = (over: Record<string, unknown>) => ({ id: 1, member_name: "Asha", granted_at: "2026-10-01T00:00:00Z", revoked_at: null, is_live: true, expires_at: null, notes: "", ...over });
  const grants = (rows: unknown[]) => ({ count: rows.length, next: null, previous: null, results: rows });
  const paths = { grants: "GET /admin/certification-types/3/grants", members: "GET /admin/certification-types/3/members" };

  it("says no grants yet, and tells valid, expired and revoked grants apart", async () => {
    respond({ [paths.grants]: grants([]) });
    const { unmount } = wrap(<CertificationGrants typeId={3} active />);
    expect(await screen.findByText("No grants yet.")).toBeVisible();
    unmount();
    respond({ [paths.grants]: grants([grant({}), grant({ id: 2, member_name: "Bo", is_live: false }), grant({ id: 3, member_name: "Cy", revoked_at: "2026-10-02T00:00:00Z", is_live: false })]) });
    wrap(<CertificationGrants typeId={3} active />);
    expect(await screen.findByText(/Valid/)).toBeVisible();
    expect(screen.getByText(/Expired/)).toBeVisible();
    expect(screen.getAllByText(/Revoked/).length).toBeGreaterThan(0);
    expect(screen.getAllByRole("button", { name: "Revoke" })).toHaveLength(2);
  });

  it("revokes only after a confirmation that warns the member loses it now, sending the notes", async () => {
    respond({ [paths.grants]: grants([grant({})]), "POST /admin/certification-grants/1/revoke": {} });
    wrap(<CertificationGrants typeId={3} active />);
    fireEvent.change(await screen.findByLabelText("Training notes / revocation reason"), { target: { value: "Failed reassessment" } });
    fireEvent.click(screen.getByRole("button", { name: "Revoke" }));
    expect(screen.getByText("The member will lose this grant immediately. The training record stays in history.")).toBeVisible();
    expect(sent("POST", "/admin/certification-grants/1/revoke")).toHaveLength(0);
    fireEvent.click(screen.getAllByRole("button", { name: "Revoke" }).at(-1)!);
    await waitFor(() => expect(JSON.parse(sent("POST", "/admin/certification-grants/1/revoke")[0][1].body)).toEqual({ notes: "Failed reassessment" }));
  });

  it("grants to a chosen member, and offers no grant or renew controls on an inactive type", async () => {
    respond({ [paths.grants]: grants([grant({})]), [paths.members]: { count: 1, next: null, previous: null, results: [{ id: 8, name: "Dee" }] }, "POST /admin/certification-types/3/grants": {} });
    const { unmount } = wrap(<CertificationGrants typeId={3} active />);
    await screen.findByText("Asha");
    expect(screen.getByRole("button", { name: "Grant certification" })).toBeDisabled();
    fireEvent.change(await screen.findByLabelText("Member"), { target: { value: "8" } });
    fireEvent.click(screen.getByRole("button", { name: "Grant certification" }));
    await waitFor(() => expect(JSON.parse(sent("POST", "/admin/certification-types/3/grants")[0][1].body)).toEqual({ membership_id: 8, notes: "" }));
    unmount();
    wrap(<CertificationGrants typeId={3} active={false} />);
    await screen.findByText("Asha");
    expect(screen.queryByRole("button", { name: "Renew" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Grant certification" })).toBeNull();
  });
});
