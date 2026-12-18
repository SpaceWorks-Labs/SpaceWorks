import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { staffRequest, StructuredApiError } from "../../../../lib/api";
import { guestKeys } from "../../api";
import { GuestPassIssueDialog } from "../GuestPassIssueDialog";

vi.mock("../../../../lib/api", async (original) => ({
  ...(await original<typeof import("../../../../lib/api")>()), staffRequest: vi.fn(),
}));

const issue = "/admin/makerspaces/3/guest-passes";
const products = "/admin/makerspaces/3/day-pass-products";
const sale = issue + "/sell";
const operationId = "00000000-0000-4000-8000-000000000007";
const product = { id: 4, name: "Open day", amount: "0.00", currency: "EUR", entitlements: {},
  daily_cap: null, is_public: true, is_active: true, archived_at: null };

beforeEach(() => {
  vi.mocked(staffRequest).mockReset();
  vi.spyOn(globalThis.crypto, "randomUUID").mockReturnValue(operationId);
});

afterEach(() => { vi.restoreAllMocks(); });

function open(mode: "issue" | "sell" = "issue") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const close = vi.fn();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}>
    <GuestPassIssueDialog makerspaceId={3} mode={mode} onClose={close} />
  </QueryClientProvider>);
  const dialog = within(screen.getByRole("dialog"));
  const guest = dialog.getByLabelText("Guest's e-mail or account number");
  fireEvent.change(guest, { target: { value: "42" } });
  return { close, dialog, guest, invalidate };
}

it("issues once while pending and refreshes the guest-pass queries", async () => {
  let resolve: (value: object) => void = () => { throw new Error("Issue has not started"); };
  vi.mocked(staffRequest).mockImplementation((path, options) => {
    expect(path).toBe(issue);
    expect(options).toEqual({ method: "POST", body: JSON.stringify({
      holder_id: 42, day: "2026-12-20", operation_id: operationId, sponsor_id: 17,
    }) });
    return new Promise((done) => { resolve = done; });
  });
  const { close, dialog, invalidate } = open();
  fireEvent.change(dialog.getByLabelText("Sponsoring member's account number (optional)"), { target: { value: "17" } });
  fireEvent.change(dialog.getByLabelText("Day"), { target: { value: "2026-12-20" } });
  fireEvent.click(dialog.getByRole("button", { name: "Issue pass" }));
  const pending = await dialog.findByRole("button", { name: "Saving…" });
  expect(pending).toBeDisabled();
  fireEvent.click(pending);
  expect(staffRequest).toHaveBeenCalledTimes(1);
  resolve({});
  await waitFor(() => expect(close).toHaveBeenCalledTimes(1));
  expect(invalidate).toHaveBeenCalledWith({ queryKey: guestKeys.all(3) });
});

it("cancels issuance without sending a request", () => {
  const { close, dialog } = open();
  fireEvent.click(dialog.getByRole("button", { name: "Cancel" }));
  expect(close).toHaveBeenCalledTimes(1);
  expect(staffRequest).not.toHaveBeenCalled();
});

it.each([
  [400, "limit_reached", "You've reached the free guest and day passes issued per day limit for this space — ask the operator to raise it or self-host.", "You've reached the free guest and day passes issued per day limit for this space — ask the operator to raise it or self-host."],
  [400, "visit_cap_reached", "This guest has reached the space's visit limit. Join as a member to keep coming.", undefined],
  [400, "guest_not_eligible", "This person can't get a guest pass here. Ask space staff.", undefined],
  [400, "already_member", "You're already a member here, so you don't need a pass.", undefined],
  [400, "pass_exists_today", "There is already a pass for that day.", undefined],
  [400, "pass_day_in_past", "A pass can't start on a day that has already passed. Pick today or a later day.", undefined],
  [400, "sponsor_not_member", "Only active members can bring a guest.", undefined],
  [403, "minor_not_admitted", "This space doesn't admit people under the age of majority.", undefined],
  [403, "minor_below_minimum_age", "This person is below the space's minimum age.", undefined],
  [403, "guardian_consent_required", "A parent or guardian must sign the consent form first.", undefined],
  [403, "guardian_consent_expired", "The guardian consent has expired. A parent or guardian must sign it again.", undefined],
  [409, "guardian_terms_missing", "The space hasn't published its guardian consent text yet. A Space Manager must publish it first.", undefined],
  [409, "operation_id_reused", "This submission belongs to a different guest pass. Review your guest list before trying again.", "That operation id belongs to a different record."],
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
  [404, "feature_disabled", "membership.guest_passes is turned off for this makerspace.", "membership.guest_passes is turned off for this makerspace."],
  [404, "module_disabled", "membership is turned off for this makerspace.", "membership is turned off for this makerspace."],
  [404, "not_found", "This item doesn't exist or you can't access it.", undefined],
] as const)("shows the %s %s issue refusal without Retry", async (status, code, copy, detail) => {
  const error = new StructuredApiError(status, { code, detail: detail ?? "Internal detail" });
  vi.mocked(staffRequest).mockRejectedValue(error);
  const { dialog, guest, invalidate } = open();
  fireEvent.click(dialog.getByRole("button", { name: "Issue pass" }));
  expect(await dialog.findByText(copy)).toBeVisible();
  expect(dialog.queryByText("Internal detail")).not.toBeInTheDocument();
  if (detail && detail !== copy) expect(dialog.queryByText(detail)).not.toBeInTheDocument();
  expect(error).toMatchObject({ status, code });
  expect(staffRequest).toHaveBeenCalledExactlyOnceWith(issue, { method: "POST",
    body: JSON.stringify({ holder_id: 42, operation_id: operationId }) });
  expect(dialog.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(guest).toHaveValue("42");
  expect(invalidate).not.toHaveBeenCalled();
});

it("keeps the submitted date and puts its validation error on the field", async () => {
  const error = new StructuredApiError(400, { day: ["Date has wrong format. Use one of these formats instead: YYYY-MM-DD."] });
  vi.mocked(staffRequest).mockRejectedValue(error);
  const { dialog } = open();
  const day = dialog.getByLabelText("Day");
  fireEvent.change(day, { target: { value: "2026-12-20" } });
  fireEvent.click(dialog.getByRole("button", { name: "Issue pass" }));
  await waitFor(() => expect(day).toHaveAccessibleDescription(
    "Leave blank for today. Date has wrong format. Use one of these formats instead: YYYY-MM-DD.",
  ));
  expect(day).toHaveValue("2026-12-20");
  expect(day).toHaveAttribute("aria-invalid", "true");
  expect(dialog.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
});

it("retries a service outage with exactly the original operation ID and body", async () => {
  vi.mocked(staffRequest).mockRejectedValueOnce(new StructuredApiError(503, {
    code: "service_unavailable", detail: "Service unavailable.",
  })).mockResolvedValueOnce({});
  const { close, dialog } = open();
  fireEvent.click(dialog.getByRole("button", { name: "Issue pass" }));
  expect(await dialog.findByText("Service unavailable.")).toBeVisible();
  fireEvent.click(dialog.getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(close).toHaveBeenCalledTimes(1));
  const request = [issue, { method: "POST", body: JSON.stringify({ holder_id: 42, operation_id: operationId }) }];
  expect(vi.mocked(staffRequest).mock.calls).toEqual([request, request]);
});

it.each([
  [400, "day_pass_sold_out", "Day passes are sold out for that day. Try another day."],
  [400, "charges_off", "This space isn't charging for passes right now. Ask staff for a free pass, or turn on membership charges before pricing one."],
  [404, "product_unavailable", "That day pass isn't on sale any more."],
] as const)("shows the %s %s desk-sale refusal without Retry", async (status, code, copy) => {
  const error = new StructuredApiError(status, { code });
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === products && !options) return [product];
    if (path === sale && options?.method === "POST") throw error;
    throw new Error("Unexpected request: " + path);
  });
  const { dialog, invalidate } = open("sell");
  await dialog.findByRole("option", { name: /Open day/ });
  fireEvent.click(dialog.getByRole("button", { name: "Record sale" }));
  expect(await dialog.findByText(copy)).toBeVisible();
  expect(error).toMatchObject({ status, code });
  expect(staffRequest).toHaveBeenCalledWith(sale, { method: "POST",
    body: JSON.stringify({ holder_id: 42, operation_id: operationId, product_id: 4 }) });
  expect(dialog.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
});

it("shows a free desk sale and invalidates the guest-pass and payments queries", async () => {
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === products && !options) return [product];
    if (path === sale && options?.method === "POST") return {
      pass_id: 12, status: "active", payment_id: null, payment_status: null, amount: "0.00", currency: "EUR",
    };
    throw new Error("Unexpected request: " + path);
  });
  const { dialog, invalidate } = open("sell");
  await dialog.findByRole("option", { name: /Open day/ });
  fireEvent.click(dialog.getByRole("button", { name: "Record sale" }));
  expect(await dialog.findByText("This pass is free and live for the day.")).toBeVisible();
  expect(staffRequest).toHaveBeenCalledWith(sale, { method: "POST",
    body: JSON.stringify({ holder_id: 42, operation_id: operationId, product_id: 4 }) });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: guestKeys.all(3) });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["payments", 3] });
});
