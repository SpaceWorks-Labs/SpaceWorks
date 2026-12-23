import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { staffRequest, StructuredApiError } from "../../../lib/api";
import { ChangePasswordGate } from "../ChangePasswordGate";
import { HoldRequestDialog } from "../HoldRequestDialog";
import { LoanReservationPolicySettings, type ReservationPolicy } from "../LoanReservationPolicySettings";
import { MakerspaceBookingRulesSettings } from "../MakerspaceBookingRulesSettings";
import { MakerspaceBookingSettings } from "../MakerspaceBookingSettings";
import { MakerspaceFilamentSettings } from "../MakerspaceFilamentSettings";
import { MakerspaceGeofenceSettings } from "../MakerspaceGeofenceSettings";
import { MakerspaceLoanPolicySettings, type LoanPolicy } from "../MakerspaceLoanPolicySettings";
import { MakerspaceLoanSettings, type LoanSettings } from "../MakerspaceLoanSettings";
import type { Makerspace } from "../panels/shared";

vi.mock("../../../lib/api", async original => ({ ...await original<typeof import("../../../lib/api")>(),
  staffRequest: vi.fn<typeof staffRequest>(),
}));

const request = vi.mocked(staffRequest);
const space: Makerspace = { id: 7, name: "Lab", slug: "lab", public_code: "LAB", telegram_group_chat_id: "",
  frontend_domain: null, hidden_from_central_directory: false };
const spacePath = "/admin/makerspaces/7";
const permission = new StructuredApiError(403, { code: "permission_denied", detail: "You do not have permission to perform this action." });
const outage = new StructuredApiError(503, { code: "service_unavailable", detail: "Settings are temporarily unavailable." });

function mount(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return { client, invalidate };
}

const change = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const button = (name: string) => screen.getByRole("button", { name });
const writes = () => request.mock.calls.filter(([, init]) => init?.method);
beforeEach(() => { request.mockReset(); });

it("keeps the password gate closed on mismatch or field refusal and advances after one valid write", async () => {
  const changed = vi.fn<() => void>();
  const refusal = new StructuredApiError(400, { current_password: ["Current password is incorrect."] });
  request.mockRejectedValueOnce(refusal).mockResolvedValueOnce({ detail: "Password updated." });
  const { client } = mount(<ChangePasswordGate username="member" onChanged={changed} onSignOut={vi.fn<() => void>()} />);
  change("Current password", "temporary");
  change("New password", "new-password-value");
  change("Confirm new password", "different");
  expect(screen.getByLabelText("Confirm new password")).toHaveAccessibleDescription("Passwords do not match.");
  // Blocked with its reason: focusable (aria-disabled), and a click sends no password.
  expect(button("Update password")).toHaveAttribute("aria-disabled", "true");
  fireEvent.click(button("Update password"));
  expect(request).not.toHaveBeenCalled();
  change("Confirm new password", "new-password-value");
  fireEvent.click(button("Update password"));
  expect(await screen.findByText("Current password is incorrect.")).toBeVisible();
  expect(screen.getByLabelText("Current password")).toHaveAccessibleDescription("Current password is incorrect.");
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 400, code: undefined });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(changed).not.toHaveBeenCalled();
  change("Current password", "correct-temporary");
  fireEvent.click(button("Update password"));
  await waitFor(() => expect(changed).toHaveBeenCalledOnce());
  expect(request.mock.calls).toEqual(["temporary", "correct-temporary"].map(current_password => ["/auth/change-password", {
    method: "POST", body: JSON.stringify({ current_password, new_password: "new-password-value" }),
  }]));
});

it("confirms the hold consequence, cancels without writing, and submits the trimmed note once", async () => {
  const close = vi.fn<() => void>();
  const done = vi.fn<() => void>();
  let complete = () => {};
  request.mockImplementation(() => new Promise(resolve => { complete = () => resolve({}); }));
  mount(<HoldRequestDialog makerspaceId={7} requestId={11} applicant="Ada" onClose={close} onDone={done} />);
  expect(screen.getByRole("dialog", { name: "Put Ada on hold" })).toBeVisible();
  expect(screen.getByText("A held application does not expire. You can resume it at any time, or it resumes by itself on the date you choose.")).toBeVisible();
  expect(button("Put on hold")).toBeDisabled();
  fireEvent.click(button("Cancel"));
  expect(request).not.toHaveBeenCalled();
  expect(close).toHaveBeenCalledOnce();
  change("Why is it on hold?", "  Awaiting induction  ");
  fireEvent.click(button("Put on hold"));
  const pending = await screen.findByRole("button", { name: "Saving…" });
  expect(pending).toBeDisabled();
  fireEvent.click(pending);
  expect(request).toHaveBeenCalledExactlyOnceWith("/admin/makerspaces/7/join-requests/11/hold", {
    method: "POST", body: '{"note":"Awaiting induction","until":null}',
  });
  complete();
  await waitFor(() => expect(done).toHaveBeenCalledOnce());
  expect(close).toHaveBeenCalledTimes(2);
});

it.each([
  [400, "membership_hold_not_allowed", "Only a pending application can be put on hold."],
  [403, "permission_denied", "You do not have permission to perform this action."],
  [404, "feature_disabled", "membership.hold_requests is turned off for this makerspace."],
  [404, "not_found", "This item doesn't exist or you can't access it."],
] as const)("keeps the hold draft and shows the %s %s refusal without Retry", async (status, code, copy) => {
  request.mockRejectedValue(new StructuredApiError(status, { code, detail: code === "not_found" ? "Not found." : copy }));
  const { client } = mount(<HoldRequestDialog makerspaceId={7} requestId={11} applicant="Ada" onClose={vi.fn<() => void>()} onDone={vi.fn<() => void>()} />);
  change("Why is it on hold?", "Awaiting induction");
  fireEvent.click(button("Put on hold"));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(screen.getByLabelText("Why is it on hold?")).toHaveValue("Awaiting induction");
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status, code });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("puts a refused hold deadline on its date field and keeps the note", async () => {
  request.mockRejectedValue(new StructuredApiError(400, { until: ["Choose a time within the next year."] }));
  const { client } = mount(<HoldRequestDialog makerspaceId={7} requestId={11} applicant="Ada" onClose={vi.fn<() => void>()} onDone={vi.fn<() => void>()} />);
  change("Why is it on hold?", "Awaiting induction");
  change("Resume on (optional)", "2028-12-08");
  fireEvent.click(button("Put on hold"));
  expect(await screen.findByText("Choose a time within the next year.")).toBeVisible();
  expect(screen.getByLabelText("Resume on (optional)")).toHaveAccessibleDescription("Choose a time within the next year.");
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 400, code: undefined });
});

it("patches only the requester-email switch and refreshes settings and bookings", async () => {
  let complete = () => {};
  request.mockImplementation(() => new Promise(resolve => { complete = () => resolve(space); }));
  const { invalidate } = mount(<MakerspaceBookingSettings makerspace={space} loading={false} />);
  const checkbox = screen.getByRole("checkbox", { name: "Email booking requesters" });
  fireEvent.click(checkbox);
  await waitFor(() => expect(checkbox).toBeDisabled());
  fireEvent.click(checkbox);
  expect(request).toHaveBeenCalledExactlyOnceWith(spacePath, { method: "PATCH", body: '{"booking_requester_notifications_enabled":true}' });
  complete();
  await waitFor(() => expect(invalidate.mock.calls).toEqual([
    [{ queryKey: ["makerspace-settings", 7] }], [{ queryKey: ["staff", "makerspaces"] }], [{ queryKey: ["bookings", 7] }],
  ]));
});

it.each([
  ["requester emails", <MakerspaceBookingSettings makerspace={space} loading={false} />, () => fireEvent.click(screen.getByRole("checkbox", { name: "Email booking requesters" }))],
  ["filament threshold", <MakerspaceFilamentSettings makerspace={space} loading={false} />, () => { change("Threshold (g)", "150.50"); fireEvent.click(button("Save changes")); }],
  ["presence geofence", <MakerspaceGeofenceSettings makerspace={space} loading={false} />, () => { change("Latitude", "12.9"); fireEvent.click(button("Save changes")); }],
] as const)("offers Retry for an outage but no Retry after the 403 on %s", async (_screen, ui, submit) => {
  request.mockRejectedValueOnce(outage).mockRejectedValueOnce(permission);
  const { client, invalidate } = mount(ui);
  submit();
  expect(await screen.findByText("Settings are temporarily unavailable.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(button("Retry"));
  expect(await screen.findByText("You do not have permission to perform this action.")).toBeVisible();
  expect(client.getMutationCache().getAll()[1].state.error).toMatchObject({ status: 403, code: "permission_denied" });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(request.mock.calls).toHaveLength(2);
  expect(request.mock.calls[1]).toEqual(request.mock.calls[0]);
  expect(invalidate).not.toHaveBeenCalled();
});

it.each([
  ["filament threshold", <MakerspaceFilamentSettings makerspace={space} loading={false} />, "Threshold (g)", "150.50",
    '{"filament_low_stock_threshold_grams":"150.50"}', "filament_low_stock_threshold_grams"],
  ["presence geofence", <MakerspaceGeofenceSettings makerspace={space} loading={false} />, "Latitude", "12.9",
    '{"geofence_enabled":false,"geofence_latitude":"12.9","geofence_longitude":null,"geofence_radius_m":25}', "geofence_latitude"],
] as const)("sends the exact PATCH and puts a refused value on its field for %s", async (_name, ui, field, value, body, key) => {
  const detail = "Enter a value within the allowed range.";
  request.mockRejectedValueOnce(new StructuredApiError(400, { [key]: [detail] })).mockResolvedValueOnce(space);
  const { client, invalidate } = mount(ui);
  change(field, value);
  fireEvent.click(button("Save changes"));
  expect(await screen.findByText(detail)).toBeVisible();
  expect(screen.getByLabelText(field)).toHaveAccessibleDescription(detail);
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 400, code: undefined });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  fireEvent.click(button("Save changes"));
  await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["makerspace-settings", 7] }));
  expect(request.mock.calls).toEqual(Array.from({ length: 2 }, () => [spacePath, { method: "PATCH", body }]));
});

const activeRules = { id: 5, name: "Studio", is_active: true, approval_mode: "instant", min_booking_duration_minutes: 30,
  max_booking_duration_minutes: 120, booking_lead_time_minutes: 0, max_booking_advance_days: 14,
  buffer_before_minutes: 0, buffer_after_minutes: 0, cancellation_cutoff_hours: 0 };

it("writes the booking rule envelope, locates field errors, and refreshes the booking lists after save", async () => {
  const detail = "Maximum duration must be at least the minimum duration.";
  let attempted = false;
  request.mockImplementation(async (_path, init) => {
    if (init?.method !== "PATCH") return { count: 1, next: null, previous: null, results: [activeRules] };
    if (attempted) return { ...activeRules, max_booking_duration_minutes: 150 };
    attempted = true;
    throw new StructuredApiError(400, { max_booking_duration_minutes: [detail] });
  });
  const { client, invalidate } = mount(<MakerspaceBookingRulesSettings makerspace={space} />);
  const input = await screen.findByRole("spinbutton", { name: "Maximum booking duration (minutes) for Studio" });
  fireEvent.change(input, { target: { value: "20" } });
  fireEvent.click(button("Save changes"));
  const label = input.closest("label");
  if (!label) throw new Error("Expected the rule to have a label");
  expect(await within(label).findByText(detail)).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 400, code: undefined });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  fireEvent.change(input, { target: { value: "150" } });
  fireEvent.click(button("Save changes"));
  await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["booking-rule-spaces", 7] }));
  expect(writes()).toEqual([20, 150].map(max_booking_duration_minutes => ["/admin/spaces/5/booking-rules/", {
    method: "PATCH", body: JSON.stringify({ min_booking_duration_minutes: 30, max_booking_duration_minutes,
      booking_lead_time_minutes: 0, max_booking_advance_days: 14, buffer_before_minutes: 0, buffer_after_minutes: 0,
      cancellation_cutoff_hours: 0, approval_mode: "instant" }),
  }]));
});

it.each([
  [403, "permission_denied", "You do not have permission to perform this action."],
  [404, "module_disabled", "bookings is turned off for this makerspace."],
  [404, "not_found", "This item doesn't exist or you can't access it."],
] as const)("shows booking rules refusal %s %s without retry or save", async (status, code, copy) => {
  request.mockRejectedValue(new StructuredApiError(status, { code, detail: code === "not_found" ? "Not found." : copy }));
  const { client } = mount(<MakerspaceBookingRulesSettings makerspace={space} />);
  expect(await screen.findByText(copy)).toBeVisible();
  expect(client.getQueryState(["booking-rule-spaces", 7, 1])?.error).toMatchObject({ status, code });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Save changes" })).toBeNull();
  expect(writes()).toEqual([]);
});

const reservations: ReservationPolicy = { pickup_window_hours: 48, reservation_max_days_ahead: 14, waitlist_offer_hours: 24 };
const loanPolicy: LoanPolicy = { id: 7, default_loan_days: 7, loan_renewal_mode: "off", loan_max_renewals: 1,
  loan_renewal_days: 7, loan_max_active: 0, loan_max_items: 0, loan_reminder_offsets_hours: [0], loan_escalate_overdue_days: 0 };
const loanSettings: LoanSettings = { loan_deposit_mode: "fixed", loan_deposit_amount: "40.00", loan_late_fee_per_day: "3.00",
  loan_late_fee_cap: "0.00", loan_grace_days: 1, loan_deposit_blocks_issue: false };

it.each([
  ["pickup timing", <LoanReservationPolicySettings makerspaceId={7} />, "How far ahead members may book a collection (days)",
    "reservation_max_days_ahead", reservations, "/admin/makerspace/7/loan-reservation-policy", "PUT"],
  ["loan policy", <MakerspaceLoanPolicySettings makerspaceId={7} enabledFeatures={[]} />, "Loan period in days",
    "default_loan_days", loanPolicy, "/admin/makerspace/7/return-policy", "PATCH"],
  ["legacy payment settings", <MakerspaceLoanSettings makerspaceId={7} />, "Grace days",
    "loan_grace_days", loanSettings, "/admin/makerspace/7/payment-settings", "PATCH"],
] as const)("places a server field error and distinguishes an outage from a refusal for %s", async (_name, ui, field, fieldKey, data, path, method) => {
  const detail = "Choose a value within the allowed range.";
  const failures = [new StructuredApiError(400, { [fieldKey]: [detail] }), outage, permission];
  request.mockImplementation(async (_path, init) => {
    if (init?.method) throw failures.shift();
    return data;
  });
  const { client, invalidate } = mount(ui);
  const input = await screen.findByLabelText(field);
  fireEvent.change(input, { target: { value: "30" } });
  fireEvent.click(button("Save changes"));
  expect(await screen.findByText(detail)).toBeVisible();
  expect(input).toHaveAccessibleDescription(expect.stringContaining(detail));
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 400, code: undefined });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  fireEvent.click(button("Save changes"));
  expect(await screen.findByText("Settings are temporarily unavailable.")).toBeVisible();
  expect(client.getMutationCache().getAll()[1].state.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(button("Retry"));
  expect(await screen.findByText("You do not have permission to perform this action.")).toBeVisible();
  expect(client.getMutationCache().getAll()[2].state.error).toMatchObject({ status: 403, code: "permission_denied" });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(writes()).toEqual(Array.from({ length: 3 }, () => [path, { method, body: JSON.stringify({ ...data, [fieldKey]: 30 }) }]));
  expect(invalidate).not.toHaveBeenCalled();
});

it("shows a typed return-policy module refusal without a save or Retry", async () => {
  const detail = "request_workflow is turned off for this makerspace.";
  request.mockRejectedValue(new StructuredApiError(404, { code: "module_disabled", detail }));
  const { client } = mount(<MakerspaceLoanPolicySettings makerspaceId={7} enabledFeatures={[]} />);
  expect(await screen.findByText(detail)).toBeVisible();
  expect(client.getQueryState(["staff", "loan-policy", 7])?.error).toMatchObject({ status: 404, code: "module_disabled" });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Save changes" })).toBeNull();
  expect(writes()).toEqual([]);
});
