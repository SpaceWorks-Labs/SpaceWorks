import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactElement } from "react";
import { expect, it, vi } from "vitest";

import { StaffNumbering } from "../staffCards/StaffNumbering";
import { JobSettingsEditor } from "./JobSettingsEditor";
import { MachineReminderPolicy } from "./MachineReminderPolicy";
import { SessionSettingsEditor } from "./sessions/SessionSettingsEditor";
import { StepBookings } from "./typeWizard/StepBookings";
import { StepDocuments } from "./typeWizard/StepDocuments";
import { context } from "./typeWizard/test/stepTestKit";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const job = { accepts_job_requests: true, quote_mode: "auto", quote_above_amount: null, payment_timing: "completion", member_fault_charge: "none", max_open_jobs: null, max_job_minutes: null, runs_unattended: null, file_groups: [] };
const setup = { booking_slot_minutes: 30, booking_buffer_before_minutes: 5, booking_buffer_after_minutes: 5, booking_approval_mode: "instant", training_notes: "Old note", notes_at_session_start: false, notes_at_job_request: false, updated_at: "2026-12-01T00:00:00Z" };
const later = "2026-12-02T00:00:00Z";
type Case = { name: string; ui: () => ReactElement; path: string; first: object; second: object; typed: [RegExp, string]; other?: [RegExp, string | number | true] };
// Prefix and pattern make one number together, so the pattern stays as it was seen while the prefix is typed (screens-04-r4 F1).
const cases: Case[] = [
  { name: "job settings", ui: () => <JobSettingsEditor makerspaceId={1} machineTypeId={7} />, path: "/job-settings", first: job, second: { ...job, max_job_minutes: 90 }, typed: [/Open jobs per member/, "3"], other: [/Longest job/, 90] },
  { name: "reminder policy", ui: () => <MachineReminderPolicy makerspaceId={1} machineTypeId={7} />, path: "/policy", first: { cert_reminder_days: null, reminder_lead_days: 7, grace_days: 0 }, second: { cert_reminder_days: null, reminder_lead_days: 14, grace_days: 0 }, typed: [/Overdue grace days/, "5"], other: [/Maintenance lead days/, 14] },
  { name: "session limit", ui: () => <SessionSettingsEditor makerspaceId={1} machineTypeId={7} />, path: "session", first: { session_max_minutes: 60 }, second: { session_max_minutes: 90 }, typed: [/Longest session/, "45"] },
  { name: "staff card numbers", ui: () => <StaffNumbering makerspaceId={1} />, path: "staff-card", first: { prefix: "STF", pattern: "{prefix}-{seq:4}", preview: ["STF-0001"], auto_issue: false }, second: { prefix: "NEW", pattern: "{prefix}-{seq:5}", preview: ["NEW-00001"], auto_issue: false }, typed: [/Prefix/, "LAB"], other: [/pattern/i, "{prefix}-{seq:4}"] },
  { name: "booking defaults", ui: () => <StepBookings ctx={context()} />, path: "/setup", first: setup, second: { ...setup, booking_buffer_before_minutes: 15, updated_at: later }, typed: [/Slot length/, "45"], other: [/Buffer before/, "15"] },
  { name: "training notes", ui: () => <StepDocuments ctx={context()} />, path: "/setup", first: setup, second: { ...setup, notes_at_session_start: true, updated_at: later }, typed: [/Training notes/, "Half a sentence"], other: [/when a member starts a session/, true] },
];

it.each(cases)("$name: a reload keeps what is being typed and brings the other fields (screens-02b-r2 F3)", async ({ ui, path, first, second, typed, other }) => {
  let current = first;
  staffRequest.mockReset().mockImplementation(async (url: string) => String(url).includes(path) ? current : String(url).endsWith("/documents") ? [] : {});
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}>{ui()}</QueryClientProvider>);
  fireEvent.change(await screen.findByLabelText(typed[0]), { target: { value: typed[1] } });
  current = second;
  await act(async () => { await client.invalidateQueries(); });
  await act(async () => { await new Promise(resolve => setTimeout(resolve, 20)); });
  if (other) await waitFor(() => {
    const field = screen.getByLabelText(other[0]);
    if (typeof other[1] === "boolean") expect(field).toBeChecked(); else expect(field).toHaveValue(other[1]);
  });
  expect(String((screen.getByLabelText(typed[0]) as HTMLInputElement).value)).toBe(typed[1]);
});
