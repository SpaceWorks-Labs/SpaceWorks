import type { ComponentProps, ReactNode } from "react";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../../lib/api/errors";
import { IntakeFieldsEditor, intakeProblem, toRow } from "./IntakeFieldsEditor";
import { StepAccess } from "./StepAccess";
import { StepBasics } from "./StepBasics";
import { StepBookings } from "./StepBookings";
import { StepDocuments } from "./StepDocuments";
import { UnsavedStepProvider } from "./unsavedStep";
import { StepMaintenance } from "./StepMaintenance";
import { StepPricing } from "./StepPricing";
import { StepSafety } from "./StepSafety";
import { TypeDocuments } from "./TypeDocuments";
import { baseSpec, context, renderWithQuery, type as machineType } from "./test/stepTestKit";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));
vi.mock("../../../../machine-access/MachineAccessPanel", () => ({ MachineAccessPanel: () => <p>Access panel</p> }));

const refusal = (detail: string) => new StructuredApiError(409, { detail });
const serve = (overrides: Record<string, unknown> = {}, fallback: unknown = {}) => staffRequest.mockImplementation(async (path: string, init?: { method?: string }) => {
  const key = `${init?.method ?? "GET"} ${String(path).split("?")[0]}`;
  const hit = Object.entries(overrides).find(([pattern]) => key === pattern || key.endsWith(pattern));
  if (hit) { if (hit[1] instanceof Error) throw hit[1]; return hit[1]; }
  return fallback;
});
const calls = (method: string, suffix: string) => staffRequest.mock.calls.filter(([path, init]) => (init?.method ?? "GET") === method && String(path).split("?")[0].endsWith(suffix));
const machines = { results: [{ id: 1, name: "Epilog", is_active: true, machine_type: { id: 9 } }, { id: 2, name: "Other", is_active: true, machine_type: { id: 4 } }] };

describe("IntakeFieldsEditor states", () => {
  beforeEach(() => { staffRequest.mockReset(); });
  const intake = "/admin/makerspaces/1/machine-types/9/intake";

  it("explains an invalid field list in words and disables saving, for a duplicate key and a choice with no choices", () => {
    expect(intakeProblem([toRow({ key: "a", label: "A", type: "text" }), toRow({ key: "a", label: "B", type: "text" })])).toBe("Two fields use the key a.");
    expect(intakeProblem([toRow({ key: "c", label: "Colour", type: "choice" })])).toBe("The choice field Colour needs at least one choice.");
    expect(intakeProblem([toRow({ key: "Bad key", label: "X", type: "text" })])).toMatch(/lowercase letters/);
  });

  it("loads the saved fields, saves an empty object once they are all removed, and confirms", async () => {
    serve({ [`GET ${intake}`]: { intake_schema: { fields: [{ key: "size", label: "Size", type: "text" }] } }, [`PUT ${intake}`]: {} });
    renderWithQuery(<IntakeFieldsEditor makerspaceId={1} typeId={9} />);
    expect(await screen.findByDisplayValue("Size")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Remove field" }));
    fireEvent.click(screen.getByRole("button", { name: "Save intake fields" }));
    // Taking every question away asks first, wherever the editor is shown.
    const confirm = await screen.findByRole("dialog", { name: "Remove every question?" });
    expect(calls("PUT", intake)).toHaveLength(0);
    fireEvent.click(within(confirm).getByRole("button", { name: "Remove questions" }));
    await waitFor(() => expect(calls("PUT", intake)).toHaveLength(1));
    expect(JSON.parse(calls("PUT", intake)[0][1].body)).toEqual({ intake_schema: {} });
    expect(await screen.findByText("Intake fields saved.")).toBeVisible();
  });

  it("blocks saving a new unnamed field and shows a refused save", async () => {
    serve({ [`GET ${intake}`]: { intake_schema: null }, [`PUT ${intake}`]: refusal("Intake is switched off.") });
    renderWithQuery(<IntakeFieldsEditor makerspaceId={1} typeId={9} />);
    await waitFor(() => expect(calls("GET", intake)).toHaveLength(1));
    await new Promise(resolve => setTimeout(resolve, 50));
    fireEvent.click(await screen.findByRole("button", { name: "Add a field" }));
    expect(screen.getByRole("button", { name: "Save intake fields" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Label"), { target: { value: "Sheet size" } });
    expect(screen.getByLabelText("Key")).toHaveValue("sheet_size");
    fireEvent.click(screen.getByRole("button", { name: "Save intake fields" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Intake is switched off.");
  });
});

describe("a step whose saved values did not load offers no Save (decision 2194, screens-02b F1)", () => {
  beforeEach(() => { staffRequest.mockReset(); });
  const down = new StructuredApiError(503, { detail: "Down for a moment." });
  const adapter = context({ printerAdapter: true, spec: { ...baseSpec, safety: { idle_auto_off_minutes: 15 } } as never });
  const steps = [
    ["safety", () => <StepSafety ctx={adapter} />, "Save safety defaults", { machine_type_id: 9, config: { require_area_clear: true }, updated_at: "2026-12-01T00:00:00Z" }],
    ["intake", () => <IntakeFieldsEditor makerspaceId={1} typeId={9} />, "Save intake fields", { intake_schema: null }],
    ["pricing", () => <StepPricing ctx={context()} />, "Save pricing", { currency: "USD", results: [] }],
  ] as const;

  it.each(steps)("%s: a failed load shows the error and Retry, then the form", async (_name, ui, save, loaded) => {
    staffRequest.mockRejectedValueOnce(down).mockResolvedValue(loaded);
    renderWithQuery(ui());
    expect(await screen.findByRole("alert")).toBeVisible();
    expect(screen.queryByRole("button", { name: save })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("button", { name: save })).toBeEnabled();
  });

  it.each(steps)("%s: nothing can be saved while it loads", async (_name, ui, save) => {
    staffRequest.mockImplementation(() => new Promise(() => undefined));
    renderWithQuery(ui());
    await waitFor(() => expect(staffRequest).toHaveBeenCalled());
    expect(screen.queryByRole("button", { name: save })).toBeNull();
  });

  it("keeps the stored limits the safety form does not show", async () => {
    const profile = "/admin/makerspace/1/machine-types/9/adapter-profile";
    serve({ [`GET ${profile}`]: { machine_type_id: 9, config: { laser_max_power_pct: 60, require_area_clear: true }, updated_at: "2026-12-01T00:00:00Z" }, [`PUT ${profile}`]: {} });
    renderWithQuery(<StepSafety ctx={adapter} />);
    fireEvent.change(await screen.findByLabelText("Longest session (minutes)"), { target: { value: "60" } });
    fireEvent.click(screen.getByRole("button", { name: "Save safety defaults" }));
    await waitFor(() => expect(calls("PUT", profile)).toHaveLength(1));
    expect(JSON.parse(calls("PUT", profile)[0][1].body)).toEqual({ laser_max_power_pct: 60, max_session_minutes: 60, require_area_clear: true, require_filter_ok: false, expected_updated_at: "2026-12-01T00:00:00Z" });
  });

  it("drops the saved notice when a price is edited again (F28)", async () => {
    serve({ "PUT /admin/makerspace/1/machine-type-pricing/9": {}, "/machine-type-pricing": { currency: "USD", results: [] } });
    renderWithQuery(<StepPricing ctx={context()} />);
    fireEvent.change(await screen.findByLabelText(/Rate per unit/), { target: { value: "2" } });
    fireEvent.click(screen.getByRole("button", { name: "Save pricing" }));
    expect(await screen.findByText("Pricing saved.")).toBeVisible();
    fireEvent.change(screen.getByLabelText(/Rate per unit/), { target: { value: "3" } });
    expect(screen.queryByText("Pricing saved.")).toBeNull();
  });
});

describe("StepBasics states", () => {
  beforeEach(() => { staffRequest.mockReset(); serve(); });
  const props = (patch: Record<string, unknown> = {}) => ({ makerspaceId: 1, machineType: null, template: null, machineServiceEnabled: false, publicMachines: false, onPublicChange: vi.fn(), onSaved: vi.fn(), ...patch }) as unknown as ComponentProps<typeof StepBasics>;

  it("creates a blank type from the name, deriving its slug until the slug is edited", async () => {
    serve({ "POST /admin/makerspace/1/machine-types": { ...machineType, id: 12 } });
    const onSaved = vi.fn();
    renderWithQuery(<StepBasics {...props({ onSaved })} />);
    expect(screen.getByRole("button", { name: "Create type and continue" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Vinyl Cutter" } });
    expect(screen.getByLabelText("Slug")).toHaveValue("vinyl-cutter");
    fireEvent.change(screen.getByLabelText("Slug"), { target: { value: "vinyl" } });
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Vinyl Cutter 2" } });
    expect(screen.getByLabelText("Slug")).toHaveValue("vinyl");
    fireEvent.click(screen.getByRole("button", { name: "Create type and continue" }));
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(JSON.parse(calls("POST", "/machine-types")[0][1].body)).toMatchObject({ slug: "vinyl", name: "Vinyl Cutter 2" });
  });

  it("fixes the slug of an existing type and saves an edit as a patch of the capability config", async () => {
    serve({ "PATCH /admin/makerspace/1/machine-types/9": machineType });
    const onSaved = vi.fn();
    renderWithQuery(<StepBasics {...props({ machineType, onSaved })} />);
    expect(screen.getByLabelText(/^Slug/)).toBeDisabled();
    expect(screen.getByText("The slug is fixed once the type exists.")).toBeVisible();
    fireEvent.change(screen.getByLabelText("Metering unit"), { target: { value: "weight" } });
    fireEvent.click(screen.getByRole("button", { name: "Save basics" }));
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(JSON.parse(calls("PATCH", "/machine-types/9")[0][1].body).capability_config).toMatchObject({ metering_unit: "weight" });
  });

  it("locks a built-in type and explains why", () => {
    renderWithQuery(<StepBasics {...props({ machineType: { ...machineType, is_builtin: true } })} />);
    expect(screen.getByText(/built-in type/)).toBeVisible();
    expect(screen.getByLabelText("Name")).toBeDisabled();
    expect(screen.getByRole("button", { name: "Save basics" })).toBeDisabled();
  });

  it("shows a refused create without calling onSaved", async () => {
    serve({ "POST /admin/makerspace/1/machine-types": refusal("That slug is taken.") });
    const onSaved = vi.fn();
    renderWithQuery(<StepBasics {...props({ onSaved })} />);
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Laser" } });
    fireEvent.click(screen.getByRole("button", { name: "Create type and continue" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That slug is taken.");
    expect(onSaved).not.toHaveBeenCalled();
  });
});

describe("StepAccess, StepMaintenance, StepPricing and StepSafety states", () => {
  beforeEach(() => { staffRequest.mockReset(); });

  it("opens every machine of the type to all members, ignoring other types, and says when there are none", async () => {
    serve({ "/admin/machines/1/open-to-all": {}, "/machines": machines });
    const { unmount } = renderWithQuery(<StepAccess ctx={context()} />);
    const open = await screen.findByRole("button", { name: "Open every machine of this type" });
    await waitFor(() => expect(open).toBeEnabled());
    fireEvent.click(open);
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Open machines" }));
    await waitFor(() => expect(screen.getByText("Access updated.")).toBeVisible());
    expect(staffRequest.mock.calls.filter(([path]) => String(path).includes("open")).length).toBeGreaterThan(0);
    unmount();
    serve({ "/machines": { results: [] } });
    renderWithQuery(<StepAccess ctx={context()} />);
    expect(await screen.findByText(/No machines of this type yet/)).toBeVisible();
    expect(screen.getByRole("button", { name: "Open every machine of this type" })).toBeDisabled();
  });

  it("creates a checklist item on every machine of the type once, then marks it created", async () => {
    serve({ "/machines": machines, "GET /admin/makerspaces/1/machines/1/maintenance/schedules/": { results: [], next: null },
      "POST /admin/makerspaces/1/machines/1/maintenance/schedules/": {} });
    renderWithQuery(<StepMaintenance ctx={context()} />);
    const button = await screen.findByRole("button", { name: "Create on every machine" });
    await waitFor(() => expect(button).toBeEnabled());
    fireEvent.click(button);
    expect(await screen.findByText("Created")).toBeVisible();
    expect(calls("POST", "/admin/makerspaces/1/machines/1/maintenance/schedules/")).toHaveLength(1);
    expect(calls("POST", "/admin/makerspaces/1/machines/2/maintenance/schedules/")).toHaveLength(0);
  });

  it("says a template with no checklist adds nothing and shows a refused schedule", async () => {
    serve({ "/machines": machines });
    const { unmount } = renderWithQuery(<StepMaintenance ctx={context({ spec: { ...baseSpec, maintenance: [] } as never })} />);
    expect(await screen.findByText(/no maintenance checklist/)).toBeVisible();
    unmount();
    serve({ "/machines": machines, "GET /admin/makerspaces/1/machines/1/maintenance/schedules/": { results: [], next: null },
      "POST /admin/makerspaces/1/machines/1/maintenance/schedules/": refusal("Machine is retired.") });
    renderWithQuery(<StepMaintenance ctx={context()} />);
    const button = await screen.findByRole("button", { name: "Create on every machine" });
    await waitFor(() => expect(button).toBeEnabled());
    fireEvent.click(button);
    expect(await screen.findByRole("alert")).toHaveTextContent("Machine is retired.");
  });

  it("saves pricing from the typed values and confirms, with the template's charge-by as a hint", async () => {
    serve({ "/machine-type-pricing": { currency: "USD", results: [{ machine_type_id: 9, rate_per_unit: "1.00", flat_fee: "0.00", payment_enabled: true }] }, "PUT /admin/makerspace/1/machine-type-pricing/9": {} });
    renderWithQuery(<StepPricing ctx={context()} />);
    expect(await screen.findByText("The template suggests charging by machine time.")).toBeVisible();
    await waitFor(() => expect(screen.getByLabelText(/Rate per unit/)).toHaveValue(1));
    fireEvent.change(screen.getByLabelText(/Rate per unit/), { target: { value: "2.50" } });
    fireEvent.click(screen.getByRole("button", { name: "Save pricing" }));
    expect(await screen.findByText("Pricing saved.")).toBeVisible();
    expect(JSON.parse(calls("PUT", "/machine-type-pricing/9")[0][1].body)).toEqual({ rate_per_unit: "2.50", flat_fee: "0.00", payment_enabled: true });
  });

  it("shows a refused pricing save", async () => {
    serve({ "/machine-type-pricing": { currency: "USD", results: [] }, "PUT /admin/makerspace/1/machine-type-pricing/9": refusal("Rates are locked.") });
    renderWithQuery(<StepPricing ctx={context()} />);
    fireEvent.click(await screen.findByRole("button", { name: "Save pricing" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Rates are locked.");
  });

  it("shows the template safety values as notes when device adapters are unavailable", () => {
    renderWithQuery(<StepSafety ctx={context({ spec: { ...baseSpec, safety: { idle_auto_off_minutes: 15 } } as never })} />);
    expect(screen.getByText(/Device adapters are not available here/)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Save safety defaults" })).toBeNull();
  });

  it("starts the safety form from the template when nothing is saved, refuses a bad number and shows a refused save", async () => {
    serve({ "GET /admin/makerspace/1/machine-types/9/adapter-profile": { machine_type_id: 9, config: {}, updated_at: null }, "PUT /admin/makerspace/1/machine-types/9/adapter-profile": new StructuredApiError(409, { detail: "x", code: "adapter_revoked" }) });
    renderWithQuery(<StepSafety ctx={context({ printerAdapter: true, spec: { ...baseSpec, safety: { max_session_minutes: 90 } } as never })} />);
    const longest = await screen.findByLabelText("Longest session (minutes)");
    expect(longest).toHaveValue("90");
    fireEvent.change(longest, { target: { value: "0" } });
    expect(screen.getByText("Use a whole number from 1 to 1440.")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Save safety defaults" }));
    expect(calls("PUT", "/adapter-profile")).toHaveLength(0);
    fireEvent.change(longest, { target: { value: "60" } });
    fireEvent.click(screen.getByRole("button", { name: "Save safety defaults" }));
    expect(await screen.findByText("This adapter has been revoked and can no longer be used.")).toBeVisible();
  });
});

describe("TypeDocuments states", () => {
  beforeEach(() => { staffRequest.mockReset(); });

  it("says no documents yet and keeps Upload disabled until a file is chosen", async () => {
    serve({ "/documents": [] });
    renderWithQuery(<TypeDocuments makerspaceId={1} typeId={9} />);
    expect(await screen.findByText("No documents yet. Upload a manual or training sheet below.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Upload" })).toBeDisabled();
  });

  it("shows a refused open of a document", async () => {
    serve({ "/documents": [{ id: 3, title: "Manual", original_filename: "m.pdf", content_type: "application/pdf", size_bytes: 2048, member_visible: false, created_at: "2026-11-01T00:00:00Z" }],
      "/documents/3": refusal("That file is no longer in storage.") });
    renderWithQuery(<TypeDocuments makerspaceId={1} typeId={9} />);
    expect(await screen.findByText(/Staff only/)).toBeVisible();
    const close = vi.fn();
    const open = vi.spyOn(window, "open").mockReturnValue({
      close, document: document.implementation.createHTMLDocument(),
    } as unknown as Window);
    try {
      fireEvent.click(screen.getByRole("button", { name: "Open Manual" }));
      expect(open).toHaveBeenCalledExactlyOnceWith("", "_blank");
      expect(await screen.findByRole("alert")).toHaveTextContent("That file is no longer in storage.");
      expect(close).toHaveBeenCalledOnce();
    } finally { open.mockRestore(); }
  });
});

describe("a failed machine list (screens-02b F19)", () => {
  beforeEach(() => { staffRequest.mockReset(); staffRequest.mockRejectedValue(new StructuredApiError(503, { detail: "Try later." })); });
  it.each([["access", StepAccess], ["maintenance", StepMaintenance]])("the %s step says so and offers another try", async (_name, Step) => {
    renderWithQuery(<Step ctx={context()} />);
    expect(await screen.findByText("The machine list could not be loaded.")).toBeVisible();
    expect(screen.queryByText(/No machines of this type yet/)).toBeNull();
    expect(screen.getByRole("button", { name: /Try again|Retry/ })).toBeVisible();
  });
});

describe("template suggestions are not stored values (screens-02b-r2 F4)", () => {
  beforeEach(() => { staffRequest.mockReset(); });
  const report = vi.fn();
  const inWizard = (step: ReactNode) => renderWithQuery(<UnsavedStepProvider report={(_id, dirty) => report(dirty)}>{step}</UnsavedStepProvider>);
  const setup = { booking_slot_minutes: null, booking_buffer_before_minutes: null, booking_buffer_after_minutes: null, booking_approval_mode: "", training_notes: "", notes_at_session_start: false, notes_at_job_request: false, updated_at: null };
  const spec = { ...baseSpec, safety: { area_clear_required: true }, bookings: { bookable: true, slot_minutes: 60 } } as never;

  it.each([
    ["safety", () => <StepSafety ctx={context({ printerAdapter: true, spec })} />, /These are the template's suggestions. Save to keep them./, { machine_type_id: 9, config: {}, updated_at: null }],
    ["bookings", () => <StepBookings ctx={context({ spec })} />, /These are the template's suggestions. Save to keep them./, setup],
    ["documents", () => <StepDocuments ctx={context({ spec })} />, /This is the template's training note. Save to keep it./, setup],
  ] as const)("%s says so and counts as unsaved", async (_name, ui, sentence, loaded) => {
    report.mockReset();
    staffRequest.mockImplementation(async (path: string) => path.endsWith("/documents") ? [] : loaded);
    inWizard(ui());
    expect(await screen.findByText(sentence)).toBeVisible();
    await waitFor(() => expect(report).toHaveBeenLastCalledWith(true));
  });

  it("safety: once saved, the sentence goes and nothing is unsaved", async () => {
    report.mockReset();
    staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => ({ machine_type_id: 9, config: init?.method === "PUT" ? JSON.parse(String(init.body)) : {}, updated_at: init?.method === "PUT" ? "y" : null }));
    inWizard(<StepSafety ctx={context({ printerAdapter: true, spec })} />);
    expect(await screen.findByLabelText(/Work area must/)).toBeChecked();
    staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => init?.method === "PUT" ? { machine_type_id: 9, config: JSON.parse(String(init.body)), updated_at: "y" } : new Promise(() => undefined));
    fireEvent.click(screen.getByRole("button", { name: "Save safety defaults" }));
    expect(await screen.findByText("Saved.")).toBeVisible();
    expect(screen.queryByText(/Save to keep them/)).toBeNull();
    expect(screen.getByLabelText(/Work area must/)).toBeChecked();
    await waitFor(() => expect(report).toHaveBeenLastCalledWith(false));
  });
});

it("pricing: the saved price stays on screen when the reload never answers (screens-02b-r2 F2)", async () => {
  staffRequest.mockReset();
  const row = { machine_type_id: 9, rate_per_unit: "1.00", flat_fee: "0.00", payment_enabled: false };
  let gets = 0;
  staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method === "PUT") return { ...row, ...JSON.parse(String(init.body)) };
    if (String(path).endsWith("/machine-type-pricing")) return ++gets > 1 ? new Promise(() => undefined) : { currency: "USD", results: [row] };
    return {};
  });
  renderWithQuery(<StepPricing ctx={context()} />);
  fireEvent.change(await screen.findByLabelText(/Rate per unit/), { target: { value: "4" } });
  fireEvent.click(screen.getByRole("button", { name: "Save pricing" }));
  expect(await screen.findByText("Pricing saved.")).toBeVisible();
  expect(screen.getByLabelText(/Rate per unit/)).toHaveValue(4);
});
