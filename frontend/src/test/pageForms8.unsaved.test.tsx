import { fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { AdapterConfig } from "../features/staff/panels/machine/adapters/AdapterConfig";
import { AdapterCredentials } from "../features/staff/panels/machine/adapters/AdapterCredentials";
import { AdapterTypeProfiles } from "../features/staff/panels/machine/adapters/AdapterTypeProfiles";
import { ShelfCalibrate } from "../features/staff/panels/machine/adapters/ShelfCalibrate";
import { ShelfPointerLimits } from "../features/staff/panels/machine/adapters/ShelfPointerLimits";
import { ConsumablePoolCreateForm } from "../features/staff/panels/machine/ConsumablePoolCreateForm";
import { DowntimePanel } from "../features/staff/panels/machine/DowntimePanel";
import { MaintenanceSchedules } from "../features/staff/panels/machine/MaintenanceSchedules";
import { SharedConsumablesSection } from "../features/staff/panels/machine/SharedConsumablesSection";
import { IntakeFieldsEditor } from "../features/staff/panels/machine/typeWizard/IntakeFieldsEditor";
import { hasUnsavedWork } from "../lib/unsavedWork";
import { mountForm, provesUnsaved, type UnsavedCase } from "./unsavedCases";

// leave-guard-r3 F3, eighth group: machines, their adapters, and the wizard's forms when they are drawn outside the wizard.
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../lib/api", async original => ({ ...await original<typeof import("../lib/api")>(), staffRequest: request }));

const list = (results: unknown[]) => ({ count: results.length, next: null, previous: null, results });
const binding = { id: "b1", target_type: "storage_location", machine_id: null, target_id: "Shelf B2", external_ref: "", capabilities: ["locate.indicate", "locate.calibrate"], enabled: true, status: null,
  config: { max_session_minutes: 30 }, effective_config: { max_session_minutes: { value: 30, source: "binding" } } } as never;
const pool = { id: 6, material: "PLA", color: "Red", color_hex: "", brand: "", remaining_grams: "500", low_threshold_grams: null, unit: "grams", is_public: true, machine_type: null } as never;
const schedule = { id: 1, machine_id: 4, description: "Clean the optics", interval_days: 30, trigger: "calendar", usage_hours: null, job_count: null, anchor: "completion",
  next_due: "2026-12-01", is_active: true, overdue: false, blocks_use: false } as never;
const period = { id: 2, reason: "Broken belt", kind: "maintenance", started_at: "2026-12-01T10:00:00Z", ended_at: null, expected_back_at: null };
const schedules = <MaintenanceSchedules makerspaceId={7} machineId={4} schedules={[schedule]} canEdit retired={false} onComplete={vi.fn()} />;
const shared = <SharedConsumablesSection makerspaceId={7} pools={[pool]} existingPools={[]} poolError={null} open onToggle={vi.fn()} />;

beforeEach(() => {
  request.mockReset().mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method) return { ...period };
    if (path.endsWith("/position")) return { pose: null };
    if (path.endsWith("/poses")) return [];
    if (path.includes("/intake")) return { intake_schema: { fields: [{ key: "size", label: "Size", type: "text" }] } };
    if (path.includes("downtime")) return { summary: { days: 30, uptime_percent: 99, mean_hours_to_repair: null }, periods: [period] };
    if (path.includes("profile")) return { config: { max_session_minutes: 60 }, updated_at: null };
    if (path.includes("machine-types")) return [{ id: 3, name: "Laser", slug: "laser", is_active: true }];
    return list([]);
  });
});

const cases: UnsavedCase[] = [
  ["a machine's own limits", <AdapterConfig makerspaceId={7} binding={binding} name="Laser" disabled={false} />, "Longest session (minutes)", { typed: "45" }],
  ["a credential", <AdapterCredentials makerspaceId={7} />, "Label (optional)"],
  ["a type's safety defaults", <AdapterTypeProfiles makerspaceId={7} />, "Longest session (minutes)", { typed: "45" }],
  ["a shelf position's note", <ShelfCalibrate makerspaceId={7} adapterId="a1" binding={binding} />, "Note (optional)"],
  ["laser limits", <ShelfPointerLimits makerspaceId={7} binding={binding} />, /^Strongest laser power/, { typed: "20" }],
  ["a new material", <ConsumablePoolCreateForm makerspaceId={7} existingPools={[]} />, /^Brand/],
  ["a new shared material", shared, /^Brand/],
  ["an open downtime", <DowntimePanel machineId={4} canEdit />, "Reason"],
  ["a new schedule", schedules, "New schedule description"],
  ["an edited schedule", schedules, "Edit schedule description", { open: ["Edit"] }],
  ["intake questions outside the wizard", <IntakeFieldsEditor makerspaceId={7} typeId={3} />, "Label"],
];
it.each(cases.slice(0, -1))("%s: untouched holds nothing, typed text does, put back it does not", async (...one) => { await provesUnsaved(one); });

it("intake questions are told to the page when no wizard is there to ask", async () => {
  mountForm(cases[cases.length - 1][1]);
  const label = await screen.findByLabelText("Label");
  expect(hasUnsavedWork()).toBe(false);
  fireEvent.change(label, { target: { value: "Width" } });
  expect(hasUnsavedWork()).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Save intake fields" }));
  await waitFor(() => expect(hasUnsavedWork()).toBe(false));
});

it("a stock correction that was put away holds nothing", async () => {
  mountForm(shared);
  fireEvent.click(await screen.findByRole("button", { name: "Adjust stock" }));
  fireEvent.change(screen.getByLabelText(/^Adjustment/), { target: { value: "-5" } });
  expect(hasUnsavedWork()).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(hasUnsavedWork()).toBe(false));
});
